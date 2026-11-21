"""Grupo 5.4: fusão RRF (exemplo calculado à mão, deduplicação, posições) e fallback do reranker."""

from pathlib import Path

import pytest

from app.retrieval.fusion import fuse, rrf_scores
from app.retrieval.reranking import build_reranker
from tests.conftest import make_settings


def test_hand_computed_rrf_example_k60() -> None:
    # dense: A(1) B(2) C(3); bm25: B(1) D(2) A(3)
    # A = 1/61 + 1/63 = 0.032266   B = 1/62 + 1/61 = 0.032522
    # D = 1/62        = 0.016129   C = 1/63       = 0.015873
    fused = fuse([["A", "B", "C"], ["B", "D", "A"]], k=60)
    scores = dict(fused)
    assert scores["A"] == pytest.approx(1 / 61 + 1 / 63)
    assert scores["B"] == pytest.approx(1 / 62 + 1 / 61)
    assert scores["D"] == pytest.approx(1 / 62)
    assert scores["C"] == pytest.approx(1 / 63)
    assert [chunk for chunk, _ in fused] == ["B", "A", "D", "C"]


def test_chunk_found_by_both_methods_is_listed_once() -> None:
    # X e Y estão nas posições 1 e 2 dos dois métodos: o mesmo score, e o empate mantém
    # a ordem em que foram vistos pela primeira vez.
    fused = fuse([["X", "Y"], ["Y", "X"]], k=60)
    assert [chunk for chunk, _ in fused] == ["X", "Y"]
    assert fused[0][1] == pytest.approx(1 / 61 + 1 / 62)


def test_chunk_found_by_both_methods_outranks_single_method_at_same_position() -> None:
    # c2 está na posição 2 nos dois métodos; c1 só na posição 1 de dense; c3 só na posição 1 de bm25
    scores = rrf_scores([["c1", "c2"], ["c3", "c2"]], k=60)
    assert scores["c2"] == pytest.approx(2 / 62)
    assert scores["c2"] > scores["c1"]
    assert scores["c1"] == pytest.approx(1 / 61)
    assert scores["c3"] == pytest.approx(1 / 61)


def test_duplicate_inside_one_ranking_counts_once() -> None:
    assert rrf_scores([["A", "A", "B"]], k=60) == {
        "A": pytest.approx(1 / 61),
        "B": pytest.approx(1 / 63),
    }


def test_positions_start_at_one() -> None:
    assert rrf_scores([["A"]], k=60)["A"] == pytest.approx(1 / 61)


def test_empty_rankings_give_empty_fusion() -> None:
    assert fuse([[], []], k=60) == []


def test_k_must_be_positive() -> None:
    with pytest.raises(ValueError):
        rrf_scores([["A"]], k=0)


def test_reranker_is_none_when_backend_is_disabled(tmp_path: Path) -> None:
    assert build_reranker(make_settings(tmp_path, reranker_backend="none")) is None


def test_reranker_is_none_when_extra_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.retrieval import reranking

    monkeypatch.setattr(reranking.importlib.util, "find_spec", lambda name: None)
    assert build_reranker(make_settings(tmp_path, reranker_backend="cross-encoder")) is None
