"""Funções puras de métrica da avaliação (sem I/O, sem backend).

Cada função devolve `None` quando a métrica não se aplica a um caso (por exemplo, recall numa
pergunta sem chaves relevantes). Quem agrega decide se `None` vira "TODO: medir" no relatório.
As chaves são as chaves de secção estáveis do golden set (`<logical_id>#<secção>`).
"""

import math
from collections.abc import Iterable, Sequence


def recall_at_k(ranked_keys: Sequence[str], relevant: Iterable[str], k: int = 5) -> float | None:
    """Fracção das chaves relevantes que aparecem nos primeiros k resultados."""
    relevant_set = set(relevant)
    if not relevant_set:
        return None
    found = set(ranked_keys[:k]) & relevant_set
    return len(found) / len(relevant_set)


def reciprocal_rank(
    ranked_keys: Sequence[str], relevant: Iterable[str], k: int = 10
) -> float | None:
    """1 / posição do primeiro resultado relevante nos primeiros k; 0.0 se não houver nenhum."""
    relevant_set = set(relevant)
    if not relevant_set:
        return None
    for position, key in enumerate(ranked_keys[:k], start=1):
        if key in relevant_set:
            return 1.0 / position
    return 0.0


def citation_precision(cited_keys: Sequence[str], relevant: Iterable[str]) -> tuple[int, int]:
    """Devolve (citações relevantes, citações totais). A agregação faz a soma e a divisão."""
    relevant_set = set(relevant)
    relevant_count = sum(1 for key in cited_keys if key in relevant_set)
    return relevant_count, len(cited_keys)


def citation_coverage(cited_keys: Sequence[str], relevant: Iterable[str]) -> bool | None:
    """Verdadeiro se a resposta cita pelo menos uma chave relevante. None sem chaves relevantes."""
    relevant_set = set(relevant)
    if not relevant_set:
        return None
    return any(key in relevant_set for key in cited_keys)


def percentile(values: Sequence[float], pct: float) -> float | None:
    """Percentil por posição de ordem (nearest-rank). Lista vazia devolve None."""
    if not values:
        return None
    if not 0 <= pct <= 100:
        raise ValueError("pct tem de estar entre 0 e 100")
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def mean(values: Sequence[float]) -> float | None:
    """Média simples. Lista vazia devolve None (não há valor medido)."""
    if not values:
        return None
    return sum(values) / len(values)


def rate(hits: Sequence[bool]) -> float | None:
    """Proporção de verdadeiros. Lista vazia devolve None."""
    if not hits:
        return None
    return sum(1 for hit in hits if hit) / len(hits)


def is_correct_abstention(expected_behavior: str, answer_status: str) -> bool | None:
    """Para perguntas que devem abster-se: acertou se respondeu `insufficient_evidence`.

    Para perguntas com resposta esperada devolve None (esse caso é medido à parte, como
    abstenção incorrecta). Quem chama usa `expected_behavior` do golden set.
    """
    if expected_behavior != "abstain":
        return None
    return answer_status == "insufficient_evidence"
