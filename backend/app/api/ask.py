"""POST /ask: resposta fundamentada com citações, verificação e abstenção.

Ordem: pesquisa autorizada (só chunks que o utilizador pode ler) -> geração -> verificação.
A pergunta não é registada em logs nem em métricas; só contagens, estados e latências.
"""

import logging
import time
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool

from app.answering.service import AnswerResult, answer_from_hits
from app.api.deps import (
    AnswerProviderDep,
    DbDep,
    MetricsDep,
    RetrievalDep,
    SettingsDep,
    ThresholdsDep,
)
from app.auth.dependencies import CurrentUserDep
from app.config import Settings
from app.operations.logging import log_event
from app.operations.metrics import Metrics
from app.retrieval.search import SearchHit, SearchOutcome, run_search

logger = logging.getLogger("groundvault.ask")
router = APIRouter(tags=["answering"])


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, Field(min_length=1, max_length=500)]
    mode: Literal["dense", "bm25", "hybrid"] = "hybrid"
    context_k: Annotated[int | None, Field(ge=1, le=10)] = None
    include_superseded: bool = False

    @field_validator("query")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A pergunta não pode estar vazia.")
        return value


class ClaimOut(BaseModel):
    text: str
    support: str
    citation_ids: list[str]


class WithheldClaimOut(BaseModel):
    text: str
    support: str
    reason: str


class CitationOut(BaseModel):
    chunk_id: str
    document_id: str
    title: str
    version: int
    section: str | None
    page: int | None
    excerpt: str
    source_url: str


class AskOut(BaseModel):
    answer_status: str
    message: str
    claims: list[ClaimOut]
    withheld_claims: list[WithheldClaimOut]
    citations: list[CitationOut]
    suspected_injection: bool
    mode: str
    reranked: bool
    retrieved_chunks: int
    warnings: list[str]


@router.post("/ask", response_model=AskOut)
async def ask(
    body: AskIn,
    principal: CurrentUserDep,
    settings: SettingsDep,
    conn: DbDep,
    retrieval: RetrievalDep,
    provider: AnswerProviderDep,
    thresholds: ThresholdsDep,
    metrics: MetricsDep,
) -> AskOut:
    metrics.inc("ask_requests_total")
    started = time.perf_counter()
    context_k = body.context_k or settings.answer_context_k
    try:
        search = await run_in_threadpool(
            run_search,
            conn,
            retrieval,
            principal,
            query=body.query,
            mode=body.mode,
            top_k=context_k,
            include_superseded=body.include_superseded,
        )
        searched = time.perf_counter()
        result = await answer_from_hits(provider, body.query, search.hits, thresholds)
    except Exception as exc:
        # Só o nome do código ou do tipo de excepção: nunca a mensagem nem a pergunta.
        code = str(getattr(exc, "code", type(exc).__name__))
        metrics.inc("ask_errors_total", {"code": code})
        log_event(
            logger,
            "ask_failed",
            tenant_id=principal.tenant_id,
            mode=body.mode,
            error_code=code,
            latency_ms=_elapsed_ms(started),
        )
        raise

    finished = time.perf_counter()
    _record_metrics(metrics, settings, result, search, searched - started, finished - searched)
    log_event(
        logger,
        "ask_completed",
        tenant_id=principal.tenant_id,
        mode=search.mode,
        answer_status=result.answer_status,
        retrieved_chunks=len(search.hits),
        cited_chunks=len(result.cited_hits),
        claims=len(result.claims),
        withheld_claims=len(result.withheld),
        suspected_injection=result.suspected_injection,
        reranked=search.reranked,
        latency_ms=_elapsed_ms(started),
    )
    return _to_out(search, result)


def _to_out(search: SearchOutcome, result: AnswerResult) -> AskOut:
    return AskOut(
        answer_status=result.answer_status,
        message=result.message,
        claims=[
            ClaimOut(text=claim.text, support=claim.support, citation_ids=list(claim.citation_ids))
            for claim in result.claims
        ],
        withheld_claims=[
            WithheldClaimOut(text=claim.text, support=claim.support, reason=claim.reason)
            for claim in result.withheld
        ],
        citations=[_citation_out(hit) for hit in result.cited_hits],
        suspected_injection=result.suspected_injection,
        mode=search.mode,
        reranked=search.reranked,
        retrieved_chunks=len(search.hits),
        warnings=[*search.warnings, *result.warnings],
    )


def _record_metrics(
    metrics: Metrics,
    settings: Settings,
    result: AnswerResult,
    search: SearchOutcome,
    retrieval_seconds: float,
    answer_seconds: float,
) -> None:
    """Etapas: retrieval (sem reranker), rerank, geração e verificação (o resto da resposta)."""
    rerank_seconds = search.rerank_seconds
    metrics.observe(
        "ask_stage_duration_seconds",
        {"stage": "retrieval"},
        max(retrieval_seconds - rerank_seconds, 0.0),
    )
    metrics.observe("ask_stage_duration_seconds", {"stage": "rerank"}, rerank_seconds)
    call = result.llm_call
    generation_seconds = call.generation_seconds if call is not None else 0.0
    metrics.observe("ask_stage_duration_seconds", {"stage": "generation"}, generation_seconds)
    metrics.observe(
        "ask_stage_duration_seconds",
        {"stage": "verification"},
        max(answer_seconds - generation_seconds, 0.0),
    )

    metrics.inc("ask_answers_total", {"status": result.answer_status})
    if result.answer_status != "answered":
        metrics.inc("ask_abstentions_total")
    if result.suspected_injection:
        metrics.inc("ask_suspected_injection_total")
    for claim in [*result.claims, *result.withheld]:
        metrics.inc("ask_claims_total", {"support": claim.support})
    if call is not None:
        metrics.inc("ask_llm_tokens_estimated_total", amount=call.estimated_tokens)
        if settings.llm_provider != "mock":  # o provider simulado não tem custo
            cost = call.estimated_tokens * settings.llm_price_per_mtok_usd / 1_000_000
            metrics.inc("ask_llm_cost_estimated_usd_total", amount=cost)


def _citation_out(hit: SearchHit) -> CitationOut:
    return CitationOut(
        chunk_id=hit.chunk_id,
        document_id=hit.document_id,
        title=hit.title,
        version=hit.version,
        section=hit.section,
        page=hit.page,
        # A alegação é verificada contra todo o chunk; devolver esse mesmo texto como
        # evidência evita mostrar um excerto curto que não contenha a frase verificada.
        excerpt=hit.text,
        source_url=f"/documents/{hit.document_id}",
    )


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)
