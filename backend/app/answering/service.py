"""Caso de uso de resposta: gerar com o modelo, verificar cada afirmação e abster-se se preciso.

Recebe apenas chunks já autorizados pela pesquisa (`run_search`). Não lê a base de dados
nem decide permissões: essa responsabilidade fica em `retrieval/search.py` e `auth/policy.py`.
"""

import time
from collections.abc import Sequence
from dataclasses import dataclass

from app.answering.injection import suspected_injection
from app.answering.prompt import SYSTEM_INSTRUCTIONS, build_user_prompt
from app.answering.providers import AnswerProvider, ProviderError
from app.answering.schema import InvalidGeneratedAnswer, parse_generated_answer
from app.answering.verifier import (
    VerificationThresholds,
    VerifiedClaim,
    question_coverage,
    verify_claims,
)
from app.errors import LlmUnavailableError
from app.retrieval.search import SearchHit

ANSWERED = "answered"
INSUFFICIENT_EVIDENCE = "insufficient_evidence"
MESSAGE_ANSWERED = "Resposta com base nas fontes citadas."
MESSAGE_INSUFFICIENT = (
    "Não há informação suficiente nos documentos a que tem acesso para responder a esta pergunta."
)


@dataclass(frozen=True)
class LlmCall:
    """Medições de uma chamada ao modelo (usadas para métricas e custo estimado)."""

    estimated_tokens: int
    generation_seconds: float


@dataclass(frozen=True)
class AnswerResult:
    answer_status: str
    message: str
    claims: tuple[VerifiedClaim, ...]  # afirmações apresentadas (supported ou uncertain)
    withheld: tuple[VerifiedClaim, ...]  # afirmações não apresentadas como facto
    cited_hits: tuple[SearchHit, ...]
    suspected_injection: bool
    warnings: tuple[str, ...] = ()
    llm_call: LlmCall | None = None


async def answer_from_hits(
    provider: AnswerProvider,
    question: str,
    hits: Sequence[SearchHit],
    thresholds: VerificationThresholds,
) -> AnswerResult:
    """Gera e verifica a resposta. Levanta `LlmUnavailableError` se o provider falhar."""
    injection = suspected_injection(hit.text for hit in hits)
    if not hits:
        return _abstain(injection, ("no_authorized_evidence",))
    if question_coverage(question, hits) < thresholds.question_coverage:
        return _abstain(injection, ("low_question_coverage",))

    started = time.perf_counter()
    try:
        raw = await provider.complete(question, hits)
    except ProviderError as exc:
        raise LlmUnavailableError(
            "O serviço de geração não está disponível. Tente novamente mais tarde.",
            details={"retrieved_chunk_ids": [hit.chunk_id for hit in hits]},
        ) from exc
    prompt = build_user_prompt(question, hits)
    call = LlmCall(
        estimated_tokens=estimate_tokens(SYSTEM_INSTRUCTIONS, prompt, raw),
        generation_seconds=time.perf_counter() - started,
    )

    try:
        generated = parse_generated_answer(raw)
    except InvalidGeneratedAnswer:
        return _abstain(injection, ("invalid_model_output",), llm_call=call)
    if generated.abstain or not generated.claims:
        return _abstain(injection, (), llm_call=call)

    sources = {hit.chunk_id: hit for hit in hits}
    verified = verify_claims(generated.claims, sources, thresholds)
    shown = [claim for claim in verified if claim.support != "unsupported"]
    if not any(claim.support == "supported" for claim in shown):
        return _abstain(injection, (), withheld=tuple(verified), llm_call=call)

    cited_ids = list(dict.fromkeys(cid for claim in shown for cid in claim.citation_ids))
    return AnswerResult(
        answer_status=ANSWERED,
        message=MESSAGE_ANSWERED,
        claims=tuple(shown),
        withheld=tuple(claim for claim in verified if claim.support == "unsupported"),
        cited_hits=tuple(sources[cid] for cid in cited_ids),
        suspected_injection=injection,
        llm_call=call,
    )


def estimate_tokens(*texts: str) -> int:
    """Estimativa grosseira (~4 caracteres por token). Não substitui a contagem do provider."""
    return sum(len(text) for text in texts) // 4


def _abstain(
    injection: bool,
    warnings: tuple[str, ...],
    *,
    withheld: tuple[VerifiedClaim, ...] = (),
    llm_call: LlmCall | None = None,
) -> AnswerResult:
    return AnswerResult(
        answer_status=INSUFFICIENT_EVIDENCE,
        message=MESSAGE_INSUFFICIENT,
        claims=(),
        withheld=withheld,
        cited_hits=(),
        suspected_injection=injection,
        warnings=warnings,
        llm_call=llm_call,
    )
