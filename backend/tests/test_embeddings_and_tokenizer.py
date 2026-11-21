"""Grupo 5.1: tokenizador e embeddings (determinismo, norma L2, fallback e prefixos e5)."""

import logging
import math
from pathlib import Path

import pytest

from app.retrieval import embeddings
from app.retrieval.embeddings import (
    HASH_BACKEND_NAME,
    HashEmbedding,
    SentenceTransformerEmbedding,
    build_embedder,
    e5_prefixes,
)
from app.retrieval.tokenizer import normalize_text, tokenize
from tests.conftest import make_settings


def test_tokenizer_strips_accents_and_lowercases() -> None:
    assert tokenize("Teletrabalho, Âmbito e AÇÃO!") == ["teletrabalho", "ambito", "e", "acao"]


def test_tokenizer_turns_ordinal_marker_into_plain_token() -> None:
    assert tokenize("Artigo 127.º") == ["artigo", "127", "o"]


def test_tokenizer_is_defensive_for_non_string_values() -> None:
    assert tokenize(None) == []
    assert tokenize(42) == []
    assert tokenize(["lista", "não", "é", "texto"]) == []
    assert normalize_text(None) == ""


def test_hash_embedding_is_deterministic_across_instances() -> None:
    text = "Política de teletrabalho até 3 dias por semana"
    assert HashEmbedding(384).embed_query(text) == HashEmbedding(384).embed_query(text)


def test_hash_embedding_has_unit_l2_norm() -> None:
    vector = HashEmbedding(384).embed_query("Política de teletrabalho até 3 dias por semana")
    assert len(vector) == 384
    assert math.sqrt(sum(value * value for value in vector)) == pytest.approx(1.0, abs=1e-9)


def test_different_texts_produce_different_vectors() -> None:
    embedder = HashEmbedding(384)
    assert embedder.embed_query("regulamento de férias") != embedder.embed_query(
        "tabela de retribuições"
    )


def test_accents_do_not_change_the_hash_vector() -> None:
    embedder = HashEmbedding(384)
    assert embedder.embed_query("ação férias") == embedder.embed_query("acao ferias")


def test_empty_text_gives_zero_vector_without_error() -> None:
    assert HashEmbedding(16).embed_query("!!!") == [0.0] * 16


def test_passages_and_queries_share_the_same_hash_space() -> None:
    embedder = HashEmbedding(384)
    assert embedder.embed_passages(["prazo de aviso"])[0] == embedder.embed_query("prazo de aviso")


def test_default_build_uses_hash_fallback(tmp_path: Path) -> None:
    embedder = build_embedder(make_settings(tmp_path))
    assert embedder.name == HASH_BACKEND_NAME
    assert embedder.dimension == 384


def test_sentence_transformers_request_falls_back_when_extra_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(embeddings.importlib.util, "find_spec", lambda name: None)
    settings = make_settings(tmp_path, embedding_backend="sentence-transformers")
    with caplog.at_level(logging.WARNING):
        embedder = build_embedder(settings)
    assert embedder.name == HASH_BACKEND_NAME
    assert "extra [ml]" in caplog.text


def test_sentence_transformer_model_is_not_loaded_on_construction() -> None:
    embedder = SentenceTransformerEmbedding("intfloat/multilingual-e5-small")
    assert embedder.name == "sentence-transformers"
    assert embedder._model is None  # carregamento lazy: nada é descarregado ao criar


def test_e5_models_use_query_and_passage_prefixes() -> None:
    assert e5_prefixes("intfloat/multilingual-e5-small") == ("query: ", "passage: ")
    assert e5_prefixes("cross-encoder/other") == ("", "")
