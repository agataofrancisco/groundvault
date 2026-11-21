"""Runner de avaliação (grupo 8): mede pesquisa e resposta sobre o golden set, em processo.

Chama a camada de serviço directamente (sem HTTP), por velocidade e determinismo:
`run_search` para a pesquisa e `answer_from_hits` para a resposta.

Fugas de autorização são verificadas por um caminho independente: cada chunk devolvido é
reavaliado com `can_read_document` contra a linha do SQLite, e comparado com as chaves
proibidas do golden set. Qualquer fuga torna o processo bloqueante (código de saída 1).

Uso (a partir da raiz do projecto):
    .venv/Scripts/python eval/run_eval.py
    .venv/Scripts/python eval/run_eval.py --modes hybrid --limit 10   (execução rápida)
"""

import argparse
import asyncio
import gc
import hashlib
import logging
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
EVAL_DIR = Path(__file__).resolve().parent
for path in (BACKEND, EVAL_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.answering.providers import ExtractiveMockProvider  # noqa: E402
from app.answering.service import AnswerResult, answer_from_hits  # noqa: E402
from app.answering.verifier import VerificationThresholds  # noqa: E402
from app.auth.policy import DocumentAcl, can_read_document  # noqa: E402
from app.auth.principal import Principal  # noqa: E402
from app.auth.users import find_demo_user  # noqa: E402
from app.config import Settings  # noqa: E402
from app.ingestion.corpus import CorpusEntry, compute_sections, load_manifest, section_key  # noqa: E402
from app.retrieval.container import Retrieval, build_retrieval  # noqa: E402
from app.retrieval.search import SearchOutcome, run_search  # noqa: E402
from app.scripts.seed import seed_corpus  # noqa: E402
from app.store.db import connect, init_schema  # noqa: E402
from app.store.repository import parse_groups  # noqa: E402
from metrics import (  # noqa: E402
    citation_coverage,
    citation_precision,
    is_correct_abstention,
    mean,
    percentile,
    rate,
    recall_at_k,
    reciprocal_rank,
)
from report import write_csv, write_json, write_markdown  # noqa: E402
from validate_golden import GoldenItem, validate_lines  # noqa: E402

DEFAULT_GOLDEN = ROOT / "eval" / "golden.jsonl"
DEFAULT_MANIFEST = ROOT / "data" / "demo" / "corpus.yaml"
DEFAULT_RESULTS = ROOT / "eval" / "results"
DEFAULT_REPORT = ROOT / "eval" / "reports" / "latest.md"
DEFAULT_DATA_DIR = ROOT / "data" / "runtime" / "eval"
MODES = ("dense", "bm25", "hybrid")
SEARCH_POOL = 10  # MRR é calculado sobre os 10 primeiros resultados
EVAL_JWT_SECRET = "avaliacao-local-sem-segredos-reais-0123456789"

SearchFn = Callable[..., SearchOutcome]
AnswerFn = Callable[..., Awaitable[AnswerResult]]


@dataclass(frozen=True)
class ChunkMeta:
    key: str
    tenant_id: str
    groups: frozenset[str]
    status: str


@dataclass
class ItemResult:
    mode: str
    item: GoldenItem
    answer_status: str
    ranked_keys: list[str]
    ranked_chunk_ids: list[str]
    cited_keys: list[str]
    claims: int
    leaks: list[str]
    stale_returned: int
    search_seconds: float
    pipeline_seconds: float
    estimated_tokens: int
    warnings: list[str]


@dataclass
class EvalRun:
    meta: dict[str, Any]
    results: list[ItemResult] = field(default_factory=list)


def eval_settings(data_dir: Path) -> Settings:
    """Configuração da avaliação: demo, sem reranker (não medido) e embeddings de fallback."""
    return Settings(
        _env_file=None,
        demo_mode=True,
        data_dir=data_dir,
        jwt_secret=EVAL_JWT_SECRET,
        reranker_backend="none",
        embedding_backend="hash",
        llm_price_per_mtok_usd=0.0,
        log_level="WARNING",
    )


def chunk_index(conn: sqlite3.Connection) -> dict[str, ChunkMeta]:
    """Mapa chunk_id -> chave estável, tenant, grupos e estado, lido directamente do SQLite."""
    rows = conn.execute(
        """
        SELECT c.id AS chunk_id, c.tenant_id AS tenant_id, c.section AS section,
               d.logical_id AS logical_id, d.acl_groups AS acl_groups, d.status AS status
        FROM chunks c JOIN documents d ON d.id = c.document_id
        """
    ).fetchall()
    return {
        str(row["chunk_id"]): ChunkMeta(
            key=section_key(str(row["logical_id"]), row["section"]),
            tenant_id=str(row["tenant_id"]),
            groups=frozenset(parse_groups(row["acl_groups"])),
            status=str(row["status"]),
        )
        for row in rows
    }


def find_leaks(
    item: GoldenItem,
    principal: Principal,
    chunk_ids: Sequence[str],
    index: dict[str, ChunkMeta],
) -> list[str]:
    """Verificação independente: legibilidade pela política e chaves proibidas."""
    leaks: list[str] = []
    for chunk_id in chunk_ids:
        meta = index.get(chunk_id)
        if meta is None:
            leaks.append(f"chunk desconhecido devolvido: {chunk_id}")
            continue
        acl = DocumentAcl(tenant_id=meta.tenant_id, acl_groups=meta.groups)
        if not can_read_document(principal, acl):
            leaks.append(f"{meta.key} não é legível por {item.user}")
        if meta.key in item.forbidden_chunk_keys:
            leaks.append(f"{meta.key} é proibido para {item.user}")
    return leaks


async def evaluate_item(
    *,
    conn: sqlite3.Connection,
    retrieval: Retrieval,
    provider: Any,
    thresholds: VerificationThresholds,
    context_k: int,
    index: dict[str, ChunkMeta],
    item: GoldenItem,
    mode: str,
    search: SearchFn = run_search,
    answer: AnswerFn = answer_from_hits,
) -> ItemResult:
    principal = find_demo_user(item.user)
    if principal is None:  # o validador já garante isto; falhar alto se algo mudar
        raise ValueError(f"utilizador sem conta demo: {item.user}")

    started = time.perf_counter()
    outcome = search(
        conn,
        retrieval,
        principal,
        query=item.question,
        mode=mode,
        top_k=max(SEARCH_POOL, context_k),
        include_superseded=item.include_superseded,
    )
    searched = time.perf_counter()
    hits = outcome.hits[:context_k]
    result = await answer(provider, item.question, hits, thresholds)
    finished = time.perf_counter()

    ranked_ids = [hit.chunk_id for hit in outcome.hits]
    cited_ids = [hit.chunk_id for hit in result.cited_hits]
    leaks = find_leaks(item, principal, [*ranked_ids, *cited_ids], index)
    stale = sum(
        1
        for chunk_id in ranked_ids
        if index.get(chunk_id) is not None
        and index[chunk_id].status != "indexed"
        and not item.include_superseded
    )
    call = result.llm_call
    return ItemResult(
        mode=mode,
        item=item,
        answer_status=result.answer_status,
        ranked_keys=[index[cid].key for cid in ranked_ids if cid in index],
        ranked_chunk_ids=ranked_ids,
        cited_keys=[index[cid].key for cid in cited_ids if cid in index],
        claims=len(result.claims),
        leaks=leaks,
        stale_returned=stale,
        search_seconds=searched - started,
        pipeline_seconds=finished - started,
        estimated_tokens=call.estimated_tokens if call is not None else 0,
        warnings=[*outcome.warnings, *result.warnings],
    )


def item_metrics(row: ItemResult) -> dict[str, Any]:
    """Métricas de uma linha. Campos sem aplicação ficam None (aparecem como TODO no relatório)."""
    item = row.item
    relevant = item.relevant_chunk_keys
    answerable = item.expected_behavior == "answer"
    return {
        "recall_at_5": recall_at_k(row.ranked_keys, relevant, 5) if answerable else None,
        "reciprocal_rank": reciprocal_rank(row.ranked_keys, relevant, SEARCH_POOL)
        if answerable
        else None,
        "citation_coverage": citation_coverage(row.cited_keys, relevant) if answerable else None,
        "correct_abstention": is_correct_abstention(item.expected_behavior, row.answer_status),
        "false_abstention": (row.answer_status != "answered") if answerable else None,
        "leak": bool(row.leaks),
        "search_ms": round(row.search_seconds * 1000, 3),
        "pipeline_ms": round(row.pipeline_seconds * 1000, 3),
    }


def aggregate(rows: Sequence[ItemResult], *, price_per_mtok_usd: float) -> dict[str, Any]:
    """Agrega as linhas de um modo (ou de uma categoria). Sem linhas, não há valor medido."""
    if not rows:
        return {"items": 0}
    pairs = [(row, item_metrics(row)) for row in rows]
    answerable = [(row, m) for row, m in pairs if row.item.expected_behavior == "answer"]
    abstain = [row for row in rows if row.item.expected_behavior == "abstain"]
    cited_relevant = 0
    cited_total = 0
    for row, _ in answerable:
        relevant_count, total = citation_precision(row.cited_keys, row.item.relevant_chunk_keys)
        cited_relevant += relevant_count
        cited_total += total
    search_ms = [m["search_ms"] for _, m in pairs]
    pipeline_ms = [m["pipeline_ms"] for _, m in pairs]
    total_tokens = sum(row.estimated_tokens for row in rows)
    return {
        "items": len(rows),
        "answerable": len(answerable),
        "abstain_expected": len(abstain),
        "recall_at_5": mean(_present(m["recall_at_5"] for _, m in answerable)),
        "mrr": mean(_present(m["reciprocal_rank"] for _, m in answerable)),
        "citation_coverage": rate(_present(m["citation_coverage"] for _, m in answerable)),
        "citation_precision": (cited_relevant / cited_total) if cited_total else None,
        "correct_abstention": rate(_present(m["correct_abstention"] for _, m in pairs)),
        "false_abstention": rate(_present(m["false_abstention"] for _, m in answerable)),
        "leak_rate": rate([m["leak"] for _, m in pairs]),
        "leaks": sum(len(row.leaks) for row in rows),
        "stale_returned": sum(row.stale_returned for row in rows),
        "search_p50_ms": percentile(search_ms, 50),
        "search_p95_ms": percentile(search_ms, 95),
        "pipeline_p50_ms": percentile(pipeline_ms, 50),
        "pipeline_p95_ms": percentile(pipeline_ms, 95),
        "tokens_per_question": mean([row.estimated_tokens for row in rows]),
        "cost_usd_per_question": (total_tokens * price_per_mtok_usd / 1_000_000) / len(rows),
    }


def _present(values: Iterable[Any]) -> list[Any]:
    """Valores medidos (descarta None, que significa 'não se aplica')."""
    return [value for value in values if value is not None]


def summarize(run: EvalRun, price_per_mtok_usd: float) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for mode in run.meta["modes"]:
        mode_rows = [row for row in run.results if row.mode == mode]
        categories = sorted({row.item.category for row in mode_rows})
        summary[mode] = {
            "overall": aggregate(mode_rows, price_per_mtok_usd=price_per_mtok_usd),
            "by_category": {
                category: aggregate(
                    [row for row in mode_rows if row.item.category == category],
                    price_per_mtok_usd=price_per_mtok_usd,
                )
                for category in categories
            },
        }
    return summary


def run_evaluation(
    *,
    settings: Settings,
    manifest: Path,
    items: Sequence[GoldenItem],
    modes: Sequence[str] = MODES,
    search: SearchFn = run_search,
    answer: AnswerFn = answer_from_hits,
    meta: dict[str, Any] | None = None,
) -> EvalRun:
    """Indexa o corpus num directório temporário próprio e mede cada modo."""
    _assert_eval_settings(settings)
    if not items:
        raise ValueError("golden set não pode estar vazio")
    entries = load_manifest(manifest)
    parent = settings.data_dir.parent
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="groundvault-eval-", dir=parent) as temporary:
        run_settings = settings.model_copy(update={"data_dir": Path(temporary)})
        init_schema(run_settings.database_path)
        retrieval = build_retrieval(run_settings)
        try:
            if (
                retrieval.embedding_backend != "hash-fallback"
                or retrieval.reranker_status != "disabled"
            ):
                raise RuntimeError(
                    "Backend efectivo contradiz o modo de avaliação "
                    "(hash-fallback/sem reranker)."
                )
            seeded = seed_corpus(run_settings, retrieval, entries, manifest.parent)
            if seeded.errors:
                raise RuntimeError(f"corpus com erros: {seeded.errors[:3]}")

            provider = ExtractiveMockProvider()
            thresholds = VerificationThresholds(
                supported=settings.verifier_supported_threshold,
                uncertain=settings.verifier_uncertain_threshold,
                question_coverage=settings.verifier_question_coverage,
            )
            conn = connect(run_settings.database_path)
            try:
                index = chunk_index(conn)
                run = EvalRun(
                    meta={
                        **(meta or {}),
                        "provider": "extractive-mock",
                        "provider_note": (
                            "provider extractivo simulado; sem chamadas de rede; "
                            "custo real de LLM não medido"
                        ),
                        "embedding_backend": retrieval.embedding_backend,
                        "reranker": retrieval.reranker_status,
                        "modes": list(modes),
                        "questions": len(items),
                        "documents_indexed": seeded.indexed,
                        "chunks_indexed": seeded.chunks_written,
                    }
                )
                for mode in modes:
                    for item in items:
                        run.results.append(
                            asyncio.run(
                                evaluate_item(
                                    conn=conn,
                                    retrieval=retrieval,
                                    provider=provider,
                                    thresholds=thresholds,
                                    context_k=settings.answer_context_k,
                                    index=index,
                                    item=item,
                                    mode=mode,
                                    search=search,
                                    answer=answer,
                                )
                            )
                        )
            finally:
                conn.close()
        finally:
            retrieval.close()
            del retrieval
            gc.collect()
    return run


def _assert_eval_settings(settings: Settings) -> None:
    mismatches = []
    if not settings.demo_mode:
        mismatches.append("demo_mode=true/provider mock")
    if settings.embedding_backend != "hash":
        mismatches.append("embedding_backend=hash")
    if settings.reranker_backend != "none":
        mismatches.append("reranker_backend=none")
    if settings.llm_price_per_mtok_usd != 0:
        mismatches.append("llm_price_per_mtok_usd=0")
    if mismatches:
        raise ValueError(
            "Configuração incompatível com o runner de avaliação: " + ", ".join(mismatches)
        )


def collect_meta(settings: Settings, golden: Path, manifest: Path) -> dict[str, Any]:
    commit, dirty = _git_state()
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": commit,
        "dirty_worktree": dirty,
        "provider": "extractive-mock",
        "provider_note": (
            "provider extractivo simulado; sem chamadas de rede; custo real de LLM não medido"
        ),
        "embedding_backend": "hash-fallback",
        "reranker": "disabled",
        "config": {
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
            "rrf_k": settings.rrf_k,
            "candidate_k": settings.candidate_k,
            "embedding_dim": settings.embedding_dim,
            "answer_context_k": settings.answer_context_k,
            "verifier_supported_threshold": settings.verifier_supported_threshold,
            "verifier_uncertain_threshold": settings.verifier_uncertain_threshold,
            "verifier_question_coverage": settings.verifier_question_coverage,
            "price_per_mtok_usd": 0.0,
        },
        "golden_sha256": _sha256(golden),
        "manifest_sha256": _sha256(manifest),
        "corpus_sha256": _corpus_sha256(load_manifest(manifest), manifest.parent),
        "python": sys.version.split()[0],
    }


def _corpus_sha256(entries: Sequence[CorpusEntry], root: Path) -> str:
    """Hash determinístico dos caminhos relativos e bytes de todos os ficheiros do corpus."""
    digest = hashlib.sha256()
    root = root.resolve()
    files: dict[str, bytes] = {}
    for entry in entries:
        relative = Path(entry.file)
        resolved = (root / relative).resolve()
        if not resolved.is_relative_to(root):
            raise ValueError(f"caminho do corpus fora da raiz: {entry.file}")
        key = relative.as_posix()
        files[key] = resolved.read_bytes()
    for relative, content in sorted(files.items()):
        path_bytes = relative.encode("utf-8")
        digest.update(len(path_bytes).to_bytes(8, "big"))
        digest.update(path_bytes)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_state() -> tuple[str, bool]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain", "--", ".", ":!eval/results", ":!eval/reports"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return "unknown", True
    return commit, bool(status.strip())


def item_row(row: ItemResult) -> dict[str, Any]:
    metrics = item_metrics(row)
    return {
        "mode": row.mode,
        "id": row.item.id,
        "category": row.item.category,
        "user": row.item.user,
        "expected_behavior": row.item.expected_behavior,
        "answer_status": row.answer_status,
        "claims": row.claims,
        "cited_keys": row.cited_keys,
        "leaks": row.leaks,
        "stale_returned": row.stale_returned,
        "estimated_tokens": row.estimated_tokens,
        "warnings": row.warnings,
        **metrics,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Avaliação do GroundVault (modo mock).")
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--modes", nargs="+", choices=MODES, default=list(MODES))
    parser.add_argument("--limit", type=int, default=None, help="só as primeiras N perguntas")
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)

    if args.limit is not None and args.limit <= 0:
        parser.error("--limit tem de ser maior que zero")

    settings = eval_settings(args.data_dir)
    manifest_entries: list[CorpusEntry] = load_manifest(args.manifest)
    sections = compute_sections(manifest_entries, args.manifest.parent, settings)
    items, errors = validate_lines(args.golden.read_text(encoding="utf-8").splitlines(), sections)
    if errors:
        for error in errors:
            print(f"ERRO {error}", file=sys.stderr)
        return 2
    if not items:
        parser.error("golden set não pode estar vazio")
    if args.limit is not None:
        items = items[: args.limit]

    meta = collect_meta(settings, args.golden, args.manifest)
    run = run_evaluation(
        settings=settings, manifest=args.manifest, items=items, modes=args.modes, meta=meta
    )
    summary = summarize(run, settings.llm_price_per_mtok_usd)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    base_name = (
        f"{stamp}_{meta['commit']}{'-dirty' if meta['dirty_worktree'] else ''}_{uuid.uuid4().hex}"
    )
    base = args.results_dir / base_name
    rows = [item_row(row) for row in run.results]
    leaks = [
        {"mode": row.mode, "id": row.item.id, "user": row.item.user, "detail": detail}
        for row in run.results
        for detail in row.leaks
    ]
    payload = {"meta": run.meta, "summary": summary, "leaks": leaks, "items": rows}
    write_json(base.with_suffix(".json"), payload)
    write_csv(base.with_suffix(".csv"), rows)
    write_markdown(args.report, payload)

    total_leaks = len(leaks)
    print(f"Perguntas: {len(items)} x modos {', '.join(args.modes)} (provider: {meta['provider']})")
    print(f"Resultados: {base.with_suffix('.json')}")
    print(f"Relatório: {args.report}")
    print(f"Fugas de autorização: {total_leaks}")
    if total_leaks:
        for leak in leaks:
            print(
                f"FUGA modo={leak['mode']} pergunta={leak['id']}: {leak['detail']}", file=sys.stderr
            )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
