"""Grupo 8.2-8.3: runner de avaliação (mesmas perguntas em todos os modos, relatórios e gate).

Estes testes correm o runner real sobre um subconjunto do golden set. A execução completa é
feita por `python eval/run_eval.py` e fica registada em `eval/results/`.
"""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
import run_eval
from app.retrieval.search import SearchHit, SearchOutcome, run_search

ROOT = Path(__file__).resolve().parents[2]
FISCAL_CHUNK_QUERY = (
    "SELECT c.id AS chunk_id, c.document_id AS document_id, d.title AS title, "
    "c.section AS section, c.page AS page, c.text AS text, d.version AS version, "
    "d.status AS status FROM chunks c JOIN documents d ON d.id = c.document_id "
    "WHERE d.logical_id = 'procedimento-faturacao' LIMIT 1"
)


@pytest.fixture
def run_args(tmp_path: Path) -> list[str]:
    return [
        "--limit",
        "6",
        "--modes",
        "dense",
        "bm25",
        "hybrid",
        "--results-dir",
        str(tmp_path / "results"),
        "--report",
        str(tmp_path / "latest.md"),
        "--data-dir",
        str(tmp_path / "runtime"),
    ]


@pytest.fixture
def clean_run(run_args: list[str]) -> tuple[int, dict[str, Any], Path]:
    code = run_eval.main(run_args)
    results_dir = Path(run_args[run_args.index("--results-dir") + 1])
    payload = json.loads(next(results_dir.glob("*.json")).read_text(encoding="utf-8"))
    return code, payload, Path(run_args[run_args.index("--report") + 1])


def test_clean_run_passes_the_gate_and_covers_every_mode(
    clean_run: tuple[int, dict[str, Any], Path],
) -> None:
    code, payload, _ = clean_run
    assert code == 0
    assert payload["leaks"] == []
    assert set(payload["summary"]) == {"dense", "bm25", "hybrid"}
    ids_per_mode = {
        mode: sorted(row["id"] for row in payload["items"] if row["mode"] == mode)
        for mode in ("dense", "bm25", "hybrid")
    }
    assert ids_per_mode["dense"] == ids_per_mode["bm25"] == ids_per_mode["hybrid"]
    assert len(ids_per_mode["hybrid"]) == 6


def test_metadata_records_provider_commit_and_golden_hash(
    clean_run: tuple[int, dict[str, Any], Path],
) -> None:
    _, payload, _ = clean_run
    meta = payload["meta"]
    assert "mock" in meta["provider"]  # rótulo actual: extractive-mock
    assert meta["embedding_backend"] == "hash-fallback"
    assert meta["commit"]
    assert len(meta["golden_sha256"]) == 64
    assert meta["config"]["answer_context_k"] == 5


def test_markdown_report_says_mock_and_marks_unmeasured_values(
    clean_run: tuple[int, dict[str, Any], Path],
) -> None:
    _, _, report = clean_run
    text = report.read_text(encoding="utf-8")
    assert "provider: mock" in text
    assert "TODO: medir" in text
    assert "Não são a qualidade de um modelo de linguagem real" in text


def test_artificial_authorization_leak_fails_the_gate(
    run_args: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Uma pesquisa que devolve um chunk de `fiscal` a um membro de `laboral` tem de falhar."""

    def leaky_search(conn: Any, retrieval: Any, principal: Any, **kwargs: Any) -> SearchOutcome:
        outcome = run_search(conn, retrieval, principal, **kwargs)
        row = conn.execute(FISCAL_CHUNK_QUERY).fetchone()
        assert row is not None, "o corpus demo tem de ter um documento de faturação"
        leaked = SearchHit(
            chunk_id=str(row["chunk_id"]),
            document_id=str(row["document_id"]),
            title=str(row["title"]),
            section=row["section"],
            page=row["page"],
            excerpt="",
            score=0.99,
            status=str(row["status"]),
            version=int(row["version"]),
            text=str(row["text"]),
        )
        return dataclasses.replace(outcome, hits=[leaked, *outcome.hits])

    real_run_evaluation = run_eval.run_evaluation

    def run_with_leak(**kwargs: Any) -> Any:
        return real_run_evaluation(**kwargs, search=leaky_search)

    monkeypatch.setattr(run_eval, "run_evaluation", run_with_leak)
    code = run_eval.main(run_args)
    assert code == 1


def test_leak_detection_is_independent_of_the_pipeline() -> None:
    """`find_leaks` reavalia a política sobre os metadados do SQLite, sem confiar na pesquisa."""
    from app.auth.users import find_demo_user
    from validate_golden import GoldenItem

    item = GoldenItem(
        id="t-1",
        user="ana@vm",
        question="Pergunta de teste?",
        category="unauthorized",
        relevant_chunk_keys=[],
        forbidden_chunk_keys=["procedimento-faturacao#1-emissao-de-faturas"],
        expected_behavior="abstain",
    )
    ana = find_demo_user("ana@vm")
    rui = find_demo_user("rui@vm")
    assert ana is not None and rui is not None
    fiscal_chunk = run_eval.ChunkMeta(
        key="procedimento-faturacao#1-emissao-de-faturas",
        tenant_id="vm-advogados",
        groups=frozenset({"fiscal"}),
        status="indexed",
    )
    index = {"c-fiscal": fiscal_chunk}
    # ana (laboral) não pode ler um chunk fiscal, e a chave também é proibida.
    assert run_eval.find_leaks(item, ana, ["c-fiscal"], index)
    # um chunk que não existe no índice é tratado como fuga, nunca como ausência inocente.
    assert run_eval.find_leaks(item, ana, ["c-desconhecido"], index)
    # rui (fiscal) lê o mesmo chunk; a chave proibida para ana não é proibida para rui.
    rui_item = item.model_copy(update={"user": "rui@vm"})
    assert run_eval.find_leaks(rui_item, rui, ["c-fiscal"], index) == [
        "procedimento-faturacao#1-emissao-de-faturas é proibido para rui@vm"
    ]
