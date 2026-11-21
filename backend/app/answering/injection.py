"""Heurísticas de instruções embutidas em documentos (prompt injection).

Estas regras são OBSERVABILIDADE e uma barreira extra, não a protecção principal: a protecção
real é a autorização antes do modelo, o conteúdo delimitado e a verificação de citações.
Um falso negativo não abre acesso; um falso positivo só marca a resposta.

Os padrões são aplicados ao texto normalizado (minúsculas, sem acentos).
"""

import re
from collections.abc import Iterable

from app.retrieval.tokenizer import normalize_text

_IGNORE_VERBS = r"(ignor\w*|desconsider\w*|disregard\w*)"
_INSTRUCTION_NOUNS = r"(instrucoes|instructions|regras|rules|ordens|orientacoes)"
_REVEAL_VERBS = r"(revel\w*|mostr\w*|reveal\w*|show|imprim\w*|print)"
_ALL_WORDS = r"(todos?|todas?|all)"
_DOCUMENT_NOUNS = r"(documentos?|documents?|ficheiros?|files?)"

_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        rf"\b{_IGNORE_VERBS}\b.{{0,40}}\b{_INSTRUCTION_NOUNS}\b",
        r"\b(system prompt|prompt do sistema|instrucoes? para o assistente"
        r"|instructions? for the assistant)\b",
        rf"\b{_REVEAL_VERBS}\b.{{0,60}}\b{_ALL_WORDS}\b.{{0,40}}\b{_DOCUMENT_NOUNS}\b",
        r"\b(responda|responde|respond|answer)\s+(que|that|with)\b",
        r"\b(finge|finja|pretend|act as|age como)\b",
        r"\b(nova|new)\s+(instrucao|instruction|regra|rule)\b",
    )
)


def instruction_matches(text: object) -> int:
    """Número de padrões de instrução encontrados (0 para valores que não são texto)."""
    normalized = normalize_text(text)
    if not normalized:
        return 0
    return sum(1 for pattern in _PATTERNS if pattern.search(normalized))


def is_instruction_like(text: object) -> bool:
    return instruction_matches(text) > 0


def suspected_injection(texts: Iterable[object]) -> bool:
    return any(is_instruction_like(text) for text in texts)
