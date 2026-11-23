"""Embeddings atrás de uma interface comum.

- `HashEmbedding`: feature hashing determinístico (fallback de demo). NÃO é semântico:
  só apanha sobreposição de termos. Os relatórios têm de o identificar como `hash-fallback`.
- `SentenceTransformerEmbedding`: modelo real. Só é importado quando o extra `[ml]` está
  instalado e a configuração pede este backend (carregamento lazy).
"""

import hashlib
import importlib.util
import logging
import math
from collections.abc import Sequence
from typing import Any, Protocol

from app.config import Settings
from app.retrieval.tokenizer import tokenize

logger = logging.getLogger("groundvault.retrieval")  # no formatador JSON com redacção

HASH_BACKEND_NAME = "hash-fallback"
SENTENCE_TRANSFORMERS_BACKEND_NAME = "sentence-transformers"


class Embedder(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def dimension(self) -> int: ...

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class HashEmbedding:
    """Cada token cai num índice fixo (blake2b, estável entre processos) com sinal ±1.

    O vector final é normalizado para norma L2 igual a 1. Texto sem tokens dá vector nulo.
    """

    def __init__(self, dimension: int = 384) -> None:
        self._dimension = dimension

    @property
    def name(self) -> str:
        return HASH_BACKEND_NAME

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self._dimension
        for token in tokenize(text):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            value = int.from_bytes(digest, "big")
            sign = -1.0 if value >> 63 else 1.0
            vector[value % self._dimension] += sign
        return _l2_normalize(vector)


class SentenceTransformerEmbedding:
    """Modelo real, carregado na primeira utilização. Modelos e5 usam prefixos query/passage."""

    def __init__(self, model_name: str) -> None:
        self._model_name = model_name
        self._query_prefix, self._passage_prefix = e5_prefixes(model_name)
        self._model: Any = None

    @property
    def name(self) -> str:
        return SENTENCE_TRANSFORMERS_BACKEND_NAME

    @property
    def dimension(self) -> int:
        return int(self._load().get_sentence_embedding_dimension())

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        return self._encode([self._passage_prefix + text for text in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._encode([self._query_prefix + text])[0]

    def _encode(self, inputs: list[str]) -> list[list[float]]:
        vectors = self._load().encode(inputs, normalize_embeddings=True)
        return [[float(value) for value in row] for row in vectors]

    def _load(self) -> Any:
        if self._model is None:
            from sentence_transformers import SentenceTransformer  # extra [ml], import lazy

            self._model = SentenceTransformer(self._model_name)
        return self._model


def e5_prefixes(model_name: str) -> tuple[str, str]:
    """Os modelos e5 foram treinados com prefixos; sem eles a qualidade degrada."""
    if "e5" in model_name.lower():
        return "query: ", "passage: "
    return "", ""


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedding_backend == "sentence-transformers":
        if importlib.util.find_spec("sentence_transformers") is not None:
            return SentenceTransformerEmbedding(settings.embedding_model)
        logger.warning(
            "EMBEDDING_BACKEND=sentence-transformers mas o extra [ml] não está instalado; "
            "a usar hash-fallback."
        )
    return HashEmbedding(settings.embedding_dim)


def _l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0.0:
        return vector
    return [value / norm for value in vector]
