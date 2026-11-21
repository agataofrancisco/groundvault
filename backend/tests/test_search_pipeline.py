"""Grupo 5.4 (pipeline): reranking activo com um reranker falso, falha do reranker e fusão real."""

from pathlib import Path
from typing import Any

from app.auth.principal import Principal
from app.retrieval.container import Retrieval, build_retrieval
from app.retrieval.indexing import index_ingested_document
from app.retrieval.search import RERANKER_FAILED_WARNING, run_search
from tests.conftest import make_settings
from tests.retrieval_helpers import ingest_text, open_db

TENANT = "vm-advogados"
ANA = Principal(sub="ana@vm", tenant_id=TENANT, groups=frozenset({"laboral"}), role="member")


class ShorterIsBetterReranker:
    """Reranker falso: pontua mais alto os textos mais curtos."""

    def score(self, query: str, texts: Any) -> list[float]:
        return [-float(len(text)) for text in texts]


class BrokenReranker:
    def score(self, query: str, texts: Any) -> list[float]:
        raise RuntimeError("modelo indisponível")


def _indexed_corpus(tmp_path: Path) -> tuple[Retrieval, Any]:
    settings = make_settings(tmp_path)
    retrieval = build_retrieval(settings)
    conn = open_db(settings)
    texts = {
        "ferias": "Férias: cada trabalhador tem 22 dias úteis por ano, marcadas até abril.",
        "dias": "Dias úteis e dias de férias: regras gerais.",
        "tele": "Teletrabalho: até 2 dias por semana.",
    }
    for logical, text in texts.items():
        result = ingest_text(
            conn,
            settings,
            tenant_id=TENANT,
            text=text,
            title=logical.title(),
            logical_id=logical,
            groups="laboral",
        )
        index_ingested_document(conn, retrieval, TENANT, result)
    return retrieval, conn


def test_active_reranker_reorders_and_is_reported(tmp_path: Path) -> None:
    retrieval, conn = _indexed_corpus(tmp_path)
    retrieval.reranker = ShorterIsBetterReranker()

    outcome = run_search(
        conn,
        retrieval,
        ANA,
        query="dias de férias",
        mode="hybrid",
        top_k=3,
        include_superseded=False,
    )

    assert outcome.reranked is True
    assert outcome.warnings == []
    lengths = [len(hit.excerpt) for hit in outcome.hits]
    assert lengths == sorted(lengths)  # o mais curto primeiro


def test_failing_reranker_keeps_fusion_order_and_warns(tmp_path: Path) -> None:
    retrieval, conn = _indexed_corpus(tmp_path)
    without = run_search(
        conn,
        retrieval,
        ANA,
        query="dias de férias",
        mode="hybrid",
        top_k=3,
        include_superseded=False,
    )
    retrieval.reranker = BrokenReranker()

    outcome = run_search(
        conn,
        retrieval,
        ANA,
        query="dias de férias",
        mode="hybrid",
        top_k=3,
        include_superseded=False,
    )

    assert outcome.reranked is False
    assert RERANKER_FAILED_WARNING in outcome.warnings
    assert [hit.chunk_id for hit in outcome.hits] == [hit.chunk_id for hit in without.hits]


def test_pipeline_never_returns_a_chunk_without_an_authorized_group(tmp_path: Path) -> None:
    retrieval, conn = _indexed_corpus(tmp_path)
    rui = Principal(sub="rui@vm", tenant_id=TENANT, groups=frozenset({"fiscal"}), role="member")
    outcome = run_search(
        conn,
        retrieval,
        rui,
        query="dias de férias",
        mode="hybrid",
        top_k=10,
        include_superseded=False,
    )
    assert outcome.hits == []
