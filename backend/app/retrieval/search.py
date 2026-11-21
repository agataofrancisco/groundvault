"""Pipeline de pesquisa: dense / bm25 / hybrid, revalidação, fusão RRF e reranking opcional.

Ordem (ver docs/learn/04): candidatos de cada método -> revalidação contra SQLite ->
fusão (ou ranking directo) -> reranking opcional -> corte para top_k.
Só chega aqui texto de chunks que o utilizador pode ler por grupo.
"""

import logging
import time
from dataclasses import dataclass
from sqlite3 import Connection
from typing import Literal

from app.auth.principal import Principal
from app.operations.logging import log_event
from app.retrieval.access import allowed_chunk_ids
from app.retrieval.container import Retrieval
from app.retrieval.fusion import fuse
from app.store.models import ChunkDetail
from app.store.repository import get_chunk_details

logger = logging.getLogger("groundvault.retrieval")

SearchMode = Literal["dense", "bm25", "hybrid"]
RERANKER_UNAVAILABLE_WARNING = "reranker_unavailable"
RERANKER_FAILED_WARNING = "reranker_failed"
EXCERPT_CHARS = 280


@dataclass(frozen=True)
class SearchHit:
    chunk_id: str
    document_id: str
    title: str
    section: str | None
    page: int | None
    excerpt: str
    score: float
    status: str
    version: int
    # Texto completo do chunk. Só é usado internamente (prompt e verificação); a API
    # expõe apenas o excerto.
    text: str = ""


@dataclass(frozen=True)
class SearchOutcome:
    mode: str
    reranked: bool
    warnings: list[str]
    hits: list[SearchHit]
    rerank_seconds: float = 0.0


def run_search(
    conn: Connection,
    retrieval: Retrieval,
    principal: Principal,
    *,
    query: str,
    mode: SearchMode,
    top_k: int,
    include_superseded: bool,
) -> SearchOutcome:
    settings = retrieval.settings
    pool = max(settings.candidate_k, top_k)

    dense_ids, dense_scores = _dense_candidates(
        retrieval, principal, query, pool, include_superseded, mode
    )
    bm25_ids, bm25_scores = _bm25_candidates(
        conn, retrieval, principal, query, pool, mode, include_superseded
    )

    allowed = allowed_chunk_ids(
        conn, principal, [*dense_ids, *bm25_ids], include_superseded=include_superseded
    )
    dense_ids = [chunk_id for chunk_id in dense_ids if chunk_id in allowed]
    bm25_ids = [chunk_id for chunk_id in bm25_ids if chunk_id in allowed]

    ranked = _rank(mode, dense_ids, dense_scores, bm25_ids, bm25_scores, settings.rrf_k)[:pool]
    details = get_chunk_details(conn, [chunk_id for chunk_id, _ in ranked])
    ranked = [(chunk_id, score) for chunk_id, score in ranked if chunk_id in details]

    rerank_started = time.perf_counter()
    ranked, reranked, warnings = _apply_reranker(retrieval, query, ranked, details)
    rerank_seconds = time.perf_counter() - rerank_started
    hits = [_hit(details[chunk_id], score) for chunk_id, score in ranked[:top_k]]
    return SearchOutcome(
        mode=mode,
        reranked=reranked,
        warnings=warnings,
        hits=hits,
        rerank_seconds=rerank_seconds,
    )


def _dense_candidates(
    retrieval: Retrieval,
    principal: Principal,
    query: str,
    pool: int,
    include_superseded: bool,
    mode: str,
) -> tuple[list[str], dict[str, float]]:
    if mode == "bm25" or not principal.groups:
        return [], {}
    vector = retrieval.embedder.embed_query(query)
    if not any(vector):  # consulta sem tokens: vector nulo não tem direcção
        return [], {}
    hits = retrieval.dense.search(
        principal.tenant_id, principal.groups, vector, pool, include_superseded
    )
    return [hit.chunk_id for hit in hits], {hit.chunk_id: hit.score for hit in hits}


def _bm25_candidates(
    conn: Connection,
    retrieval: Retrieval,
    principal: Principal,
    query: str,
    pool: int,
    mode: str,
    include_superseded: bool,
) -> tuple[list[str], dict[str, float]]:
    if mode == "dense":
        return [], {}
    entry = retrieval.bm25.get(conn, principal, include_superseded)
    hits = entry.search(query, pool)
    return [hit.chunk_id for hit in hits], {hit.chunk_id: hit.score for hit in hits}


def _rank(
    mode: str,
    dense_ids: list[str],
    dense_scores: dict[str, float],
    bm25_ids: list[str],
    bm25_scores: dict[str, float],
    rrf_k: int,
) -> list[tuple[str, float]]:
    if mode == "dense":
        return [(chunk_id, dense_scores[chunk_id]) for chunk_id in dense_ids]
    if mode == "bm25":
        return [(chunk_id, bm25_scores[chunk_id]) for chunk_id in bm25_ids]
    return fuse([dense_ids, bm25_ids], rrf_k)


def _apply_reranker(
    retrieval: Retrieval,
    query: str,
    ranked: list[tuple[str, float]],
    details: dict[str, ChunkDetail],
) -> tuple[list[tuple[str, float]], bool, list[str]]:
    if retrieval.reranker is None:
        if retrieval.settings.reranker_backend == "none":
            return ranked, False, []
        return ranked, False, [RERANKER_UNAVAILABLE_WARNING]
    if not ranked:
        return ranked, False, []
    try:
        texts = [details[chunk_id].text for chunk_id, _ in ranked]
        scores = retrieval.reranker.score(query, texts)
    except Exception as exc:  # um reranker que falha não pode derrubar a pesquisa
        log_event(logger, "reranker_failed", error_type=type(exc).__name__)
        return ranked, False, [RERANKER_FAILED_WARNING]
    order = sorted(range(len(ranked)), key=lambda index: (-scores[index], index))
    return [ranked[index] for index in order], True, []


def _hit(detail: ChunkDetail, score: float) -> SearchHit:
    return SearchHit(
        chunk_id=detail.chunk_id,
        document_id=detail.document_id,
        title=detail.title,
        section=detail.section,
        page=detail.page,
        excerpt=_excerpt(detail.text),
        score=score,
        status=detail.status,
        version=detail.version,
        text=detail.text,
    )


def _excerpt(text: str) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= EXCERPT_CHARS:
        return collapsed
    return collapsed[:EXCERPT_CHARS].rstrip() + "…"
