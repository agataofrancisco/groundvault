"""Grupo 8.1: métricas calculadas à mão sobre exemplos pequenos."""

import pytest
from metrics import (
    citation_coverage,
    citation_precision,
    is_correct_abstention,
    mean,
    percentile,
    rate,
    recall_at_k,
    reciprocal_rank,
)


def test_recall_at_5_counts_relevant_keys_in_the_first_five() -> None:
    ranked = ["a", "b", "c", "d", "e", "f"]
    assert recall_at_k(ranked, {"a", "f"}, 5) == 0.5  # "f" está na 6.ª posição: não conta
    assert recall_at_k(ranked, {"a", "b"}, 5) == 1.0
    assert recall_at_k(ranked, {"z"}, 5) == 0.0


def test_recall_is_not_applicable_without_relevant_keys() -> None:
    assert recall_at_k(["a"], set(), 5) is None


def test_reciprocal_rank_uses_the_first_relevant_position() -> None:
    assert reciprocal_rank(["x", "y", "z"], {"z"}) == pytest.approx(1 / 3)
    assert reciprocal_rank(["x", "z", "y"], {"y", "z"}) == pytest.approx(1 / 2)
    assert reciprocal_rank(["x"], {"q"}) == 0.0
    assert reciprocal_rank(["x"], set()) is None


def test_citation_precision_returns_counts_for_pooling() -> None:
    assert citation_precision(["a", "b", "a"], {"a"}) == (2, 3)
    assert citation_precision([], {"a"}) == (0, 0)


def test_citation_coverage_needs_one_relevant_citation() -> None:
    assert citation_coverage(["b"], {"a"}) is False
    assert citation_coverage(["b", "a"], {"a"}) is True
    assert citation_coverage([], {"a"}) is False
    assert citation_coverage(["a"], set()) is None


def test_percentile_nearest_rank_on_known_values() -> None:
    values = list(range(1, 11))  # 1..10
    assert percentile(values, 50) == 5
    assert percentile(values, 95) == 10
    assert percentile(values, 0) == 1
    assert percentile([7.0], 95) == 7.0
    assert percentile([], 50) is None


def test_percentile_rejects_out_of_range_request() -> None:
    with pytest.raises(ValueError):
        percentile([1.0], 101)


def test_mean_and_rate() -> None:
    assert mean([1.0, 2.0, 3.0]) == 2.0
    assert mean([]) is None
    assert rate([True, False, True, True]) == 0.75
    assert rate([]) is None


def test_correct_abstention_only_applies_to_abstain_items() -> None:
    assert is_correct_abstention("abstain", "insufficient_evidence") is True
    assert is_correct_abstention("abstain", "answered") is False
    assert is_correct_abstention("answer", "insufficient_evidence") is None
