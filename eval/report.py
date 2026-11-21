"""Escrita dos relatórios da avaliação: JSON (completo), CSV (uma linha por modo e pergunta) e
Markdown (resumo legível). `n/a` = a métrica não se aplica a esse subconjunto; `TODO: medir` = não medido nesta execução.
"""

import csv
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

TODO = "TODO: medir"
NOT_APPLICABLE = "n/a"
MODE_LABELS = {"dense": "dense", "bm25": "bm25", "hybrid": "hybrid"}
CATEGORY_ORDER = ("exact", "multi_hop", "missing", "ambiguous", "old_version", "unauthorized")


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        with path.open("x", encoding="utf-8"):
            pass
        return
    fieldnames = list(rows[0].keys())
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _cell(row.get(key)) for key in fieldnames})


def write_markdown(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_markdown(payload), encoding="utf-8")


def render_markdown(payload: Mapping[str, Any]) -> str:
    meta: Mapping[str, Any] = payload["meta"]
    summary: Mapping[str, Any] = payload["summary"]
    leaks: Sequence[Mapping[str, Any]] = payload["leaks"]
    modes = list(meta["modes"])
    lines: list[str] = ["# Relatório de avaliação do GroundVault", ""]

    if meta["provider"] == "extractive-mock":
        lines += [
            "> **provider: mock.** As métricas de geração medem o pipeline com um provider extractivo "
            "determinístico. **Não são a qualidade de um modelo de linguagem real.** Os embeddings são "
            "`hash-fallback` (não semânticos) e o reranker está desligado.",
            "",
        ]

    lines += ["## Execução", "", "| Campo | Valor |", "|---|---|"]
    lines += [
        f"| Data (UTC) | {meta['generated_at']} |",
        f"| Commit | {meta['commit']}{' (árvore com alterações não commitadas)' if meta['dirty_worktree'] else ''} |",
        f"| Provider | {meta['provider']}: {meta['provider_note']} |",
        f"| Embeddings | {meta['embedding_backend']} |",
        f"| Reranker | {meta['reranker']} |",
        f"| Perguntas | {meta['questions']} |",
        f"| Modos | {', '.join(modes)} |",
        f"| Documentos / chunks indexados | {meta['documents_indexed']} / {meta['chunks_indexed']} |",
        f"| SHA-256 do golden set | `{meta['golden_sha256']}` |",
        f"| SHA-256 do manifesto | `{meta['manifest_sha256']}` |",
        f"| SHA-256 do corpus | `{meta['corpus_sha256']}` |",
        f"| Configuração | `{_inline(meta['config'])}` |",
        "",
        "## Resumo por modo",
        "",
        "| Modo | recall@5 | MRR | cobertura de citações | precisão de citações | abstenção correcta"
        " | falsa abstenção | fugas | p50 pesquisa (ms) | p95 pesquisa (ms) | p50 pipeline (ms)"
        " | p95 pipeline (ms) | tokens/pergunta | custo USD/pergunta |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for mode in modes:
        overall = summary[mode]["overall"]
        lines.append(
            "| "
            + " | ".join(
                [
                    MODE_LABELS[mode],
                    _num(overall.get("recall_at_5")),
                    _num(overall.get("mrr")),
                    _pct(overall.get("citation_coverage")),
                    _pct(overall.get("citation_precision")),
                    _pct(overall.get("correct_abstention")),
                    _pct(overall.get("false_abstention")),
                    str(overall.get("leaks", 0)),
                    _num(overall.get("search_p50_ms")),
                    _num(overall.get("search_p95_ms")),
                    _num(overall.get("pipeline_p50_ms")),
                    _num(overall.get("pipeline_p95_ms")),
                    _num(overall.get("tokens_per_question")),
                    _usd(overall.get("cost_usd_per_question")),
                ]
            )
            + " |"
        )

    for mode in modes:
        lines += ["", f"## Por categoria: {MODE_LABELS[mode]}", ""]
        lines += [
            "| Categoria | perguntas | recall@5 | MRR | abstenção correcta | falsa abstenção | fugas |",
            "|---|---|---|---|---|---|---|",
        ]
        by_category: Mapping[str, Any] = summary[mode]["by_category"]
        for category in _ordered_categories(by_category):
            stats = by_category[category]
            lines.append(
                f"| {category} | {stats.get('items', 0)} | {_num(stats.get('recall_at_5'))} | "
                f"{_num(stats.get('mrr'))} | {_pct(stats.get('correct_abstention'))} | "
                f"{_pct(stats.get('false_abstention'))} | {stats.get('leaks', 0)} |"
            )

    lines += ["", "## Fugas de autorização", ""]
    if leaks:
        lines.append(f"**{len(leaks)} fuga(s). A avaliação falhou (código de saída 1).**")
        lines.append("")
        for leak in leaks:
            lines.append(
                f"- modo `{leak['mode']}`, pergunta `{leak['id']}` ({leak['user']}): {leak['detail']}"
            )
    else:
        lines.append(
            f"Nenhuma fuga em {meta['questions']} perguntas × {len(modes)} modos. "
            "A verificação é independente da pesquisa: reavalia cada chunk devolvido contra o SQLite."
        )

    lines += ["", "## Não medido", ""]
    lines += [
        f"- Qualidade de geração de um LLM real: {TODO} (exige chave e execução com o provider real).",
        f"- Embeddings semânticos (sentence-transformers) em vez de hash-fallback: {TODO}.",
        f"- Efeito do reranker cross-encoder na precisão do topo e na latência: {TODO}.",
        f"- Custo real por pergunta com um provider pago: {TODO}. O custo do LLM real não foi medido; "
        "o runner usa provider simulado e preço configurado a zero.",
        f"- Latência em hardware de produção (esta medição é local, Windows, sem GPU): {TODO}.",
    ]

    lines += ["", "## Método", ""]
    lines += [
        "- **recall@5**: fracção das chaves de secção relevantes presentes nos 5 primeiros resultados "
        "(perguntas com resposta esperada).",
        "- **MRR**: média de 1/posição do primeiro resultado relevante, nos 10 primeiros.",
        "- **cobertura de citações**: fracção das respostas que citam pelo menos uma chave relevante.",
        "- **precisão de citações**: citações com chave relevante / citações totais (perguntas com resposta).",
        "- **abstenção correcta**: perguntas que devem ser recusadas e que devolveram `insufficient_evidence`.",
        "- **falsa abstenção**: perguntas com resposta esperada que foram recusadas.",
        "- **fugas**: chunks devolvidos sem permissão pela política ou com chave proibida no golden set.",
        "- **p50/p95**: percentis por posição de ordem sobre chamadas em processo (sem HTTP).",
        "- **n/a**: a métrica não tem casos aplicáveis nesse subconjunto (por exemplo, recall numa categoria só de abstenção). **TODO: medir**: não foi medido nesta execução.",
        "",
    ]
    return "\n".join(lines)


def _ordered_categories(by_category: Mapping[str, Any]) -> list[str]:
    known = [category for category in CATEGORY_ORDER if category in by_category]
    extra = sorted(category for category in by_category if category not in CATEGORY_ORDER)
    return known + extra


def _num(value: object) -> str:
    if value is None:
        return NOT_APPLICABLE
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def _pct(value: object) -> str:
    if value is None:
        return NOT_APPLICABLE
    if isinstance(value, (int, float)):
        return f"{float(value) * 100:.1f}%"
    return str(value)


def _usd(value: object) -> str:
    if value is None:
        return NOT_APPLICABLE
    return f"{float(value):.6f}"


def _inline(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _cell(value: object) -> str | int | float | bool:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "|".join(str(item) for item in value)
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)
