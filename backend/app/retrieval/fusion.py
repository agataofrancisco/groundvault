"""Reciprocal Rank Fusion (RRF): combina rankings usando apenas as posições.

score(d) = soma, sobre cada ranking r em que d aparece, de 1 / (k + posição_r(d)),
com posições a começar em 1. Como só usa posições, não é preciso normalizar scores de
escalas diferentes (BM25 e cosseno). Empates mantêm a ordem em que os chunks foram vistos.
"""

from collections.abc import Sequence


def rrf_scores(rankings: Sequence[Sequence[str]], k: int) -> dict[str, float]:
    if k < 1:
        raise ValueError("k tem de ser >= 1")
    scores: dict[str, float] = {}
    for ranking in rankings:
        seen: set[str] = set()
        for position, item in enumerate(ranking, start=1):
            if item in seen:  # um chunk conta uma vez por ranking
                continue
            seen.add(item)
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + position)
    return scores


def fuse(rankings: Sequence[Sequence[str]], k: int) -> list[tuple[str, float]]:
    scores = rrf_scores(rankings, k)
    return sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
