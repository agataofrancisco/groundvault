"""Verificador independente de suporte: compara cada afirmação com os chunks que ela cita.

Não usa o modelo gerador para se avaliar a si próprio. Ordem das verificações (ver docs/learn/07):
1. citações que não foram fornecidas nesse pedido -> unsupported (`invented_citation`);
2. afirmação com forma de instrução -> unsupported (`instruction_text`);
3. números e datas da afirmação têm de existir nos chunks citados
   -> unsupported (`numeric_mismatch`);
4. sobreposição lexical de termos de conteúdo: >= supported -> supported;
   >= uncertain -> uncertain; abaixo disso -> unsupported (`low_overlap`).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from app.answering.injection import is_instruction_like
from app.answering.prompt import ChunkLike
from app.answering.schema import GeneratedClaim
from app.answering.text import content_terms, has_negation, numbers, sentences

SupportLevel = Literal["supported", "uncertain", "unsupported"]


@dataclass(frozen=True)
class VerificationThresholds:
    supported: float = 0.6
    uncertain: float = 0.3
    question_coverage: float = 0.6

    def __post_init__(self) -> None:
        if not 0 <= self.uncertain < self.supported <= 1:
            raise ValueError("limiares inválidos: 0 <= uncertain < supported <= 1")
        if not 0 <= self.question_coverage <= 1:
            raise ValueError("question_coverage tem de estar em [0, 1]")


def question_coverage(question: str, hits: Sequence[object]) -> float:
    """Fracção dos termos de conteúdo da pergunta que aparecem nos chunks recuperados.

    Porta de relevância antes da geração: se os chunks autorizados não cobrem a pergunta,
    abstém-se sem gastar uma chamada ao modelo. Um termo que não existe em nenhum chunk
    conta como não coberto.
    """
    terms = content_terms(question)
    if not terms:
        return 0.0
    covered: set[str] = set()
    for hit in hits:
        covered |= content_terms(getattr(hit, "text", ""))
    return len(terms & covered) / len(terms)


@dataclass(frozen=True)
class VerifiedClaim:
    text: str
    support: SupportLevel
    reason: str
    citation_ids: tuple[str, ...] = ()
    overlap: float = 0.0


def verify_claims(
    claims: Sequence[GeneratedClaim],
    sources: Mapping[str, ChunkLike],
    thresholds: VerificationThresholds,
) -> list[VerifiedClaim]:
    return [verify_claim(claim, sources, thresholds) for claim in claims]


def verify_claim(
    claim: GeneratedClaim,
    sources: Mapping[str, ChunkLike],
    thresholds: VerificationThresholds,
) -> VerifiedClaim:
    text = claim.text
    cited = tuple(dict.fromkeys(claim.citation_ids))
    valid = tuple(citation_id for citation_id in cited if citation_id in sources)
    if len(valid) != len(cited):
        return _unsupported(text, "invented_citation", valid)
    if is_instruction_like(text):
        return _unsupported(text, "instruction_text", valid)

    source_texts = [sources[citation_id].text for citation_id in valid]
    cited_text = " ".join(source_texts)
    claim_terms = content_terms(text)
    if not claim_terms:
        return _unsupported(text, "no_content_terms", valid)
    if not numbers(text) <= numbers(cited_text):
        return _unsupported(text, "numeric_mismatch", valid)

    # Uma afirmação negativa e a sua forma afirmativa partilham quase todos os termos.
    # Comparar marcadores nas frases mais relevantes evita tratar essa sobreposição como prova.
    claim_negated = has_negation(text)
    # Keep chunk boundaries: one source's trailing fragment cannot be joined to another source.
    source_sentences = [
        sentence
        for source_text in source_texts
        for sentence in (sentences(source_text) or ([source_text] if source_text.strip() else []))
    ]
    relevant_polarities = {
        has_negation(sentence)
        for sentence in source_sentences
        if len(claim_terms & content_terms(sentence)) / len(claim_terms)
        >= thresholds.uncertain
    }
    if any(polarity != claim_negated for polarity in relevant_polarities):
        return _unsupported(text, "negation_mismatch", valid)

    overlap = len(claim_terms & content_terms(cited_text)) / len(claim_terms)
    if overlap >= thresholds.supported:
        return VerifiedClaim(text, "supported", "ok", valid, round(overlap, 4))
    if overlap >= thresholds.uncertain:
        return VerifiedClaim(text, "uncertain", "partial_overlap", valid, round(overlap, 4))
    return VerifiedClaim(text, "unsupported", "low_overlap", valid, round(overlap, 4))


def _unsupported(text: str, reason: str, valid: tuple[str, ...]) -> VerifiedClaim:
    return VerifiedClaim(text=text, support="unsupported", reason=reason, citation_ids=valid)
