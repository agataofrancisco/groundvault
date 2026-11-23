"""Reranker opcional (cross-encoder). Só reordena candidatos já autorizados.

Se o backend não estiver configurado ou o extra `[ml]` não estiver instalado, devolve None
e a pesquisa segue sem reranking (`reranked: false` com um aviso). Nunca levanta erro por isso.
"""

import importlib.util
import logging
from collections.abc import Sequence
from typing import Any, Protocol

from app.config import Settings

logger = logging.getLogger("groundvault.retrieval")  # no formatador JSON com redacção


class Reranker(Protocol):
    def score(self, query: str, texts: Sequence[str]) -> list[float]: ...


class CrossEncoderReranker:
    def __init__(self, model_name: str) -> None:
        self._model_name = model_name
        self._model: Any = None

    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        model = self._load()
        pairs = [(query, text) for text in texts]
        return [float(value) for value in model.predict(pairs)]

    def _load(self) -> Any:
        if self._model is None:
            from sentence_transformers import CrossEncoder  # extra [ml], import lazy

            self._model = CrossEncoder(self._model_name)
        return self._model


def build_reranker(settings: Settings) -> Reranker | None:
    if settings.reranker_backend == "none":
        return None
    if importlib.util.find_spec("sentence_transformers") is None:
        logger.warning("Reranker indisponível: o extra [ml] não está instalado.")
        return None
    return CrossEncoderReranker(settings.reranker_model)
