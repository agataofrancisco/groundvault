"""Composição dos componentes de pesquisa, criada uma vez por aplicação (`app.state.retrieval`)."""

from dataclasses import dataclass

from app.config import Settings
from app.retrieval.bm25 import Bm25Cache
from app.retrieval.dense import DenseIndex
from app.retrieval.embeddings import Embedder, build_embedder
from app.retrieval.reranking import Reranker, build_reranker


@dataclass
class Retrieval:
    settings: Settings
    embedder: Embedder
    dense: DenseIndex
    bm25: Bm25Cache
    reranker: Reranker | None

    @property
    def embedding_backend(self) -> str:
        return self.embedder.name

    @property
    def reranker_status(self) -> str:
        """`disabled` (não configurado), `active` ou `unavailable` (pedido mas em falta)."""
        if self.settings.reranker_backend == "none":
            return "disabled"
        return "active" if self.reranker is not None else "unavailable"


def build_retrieval(settings: Settings) -> Retrieval:
    embedder = build_embedder(settings)
    return Retrieval(
        settings=settings,
        embedder=embedder,
        dense=DenseIndex(settings.chroma_path, embedder),
        bm25=Bm25Cache(settings.bm25_cache_size),
        reranker=build_reranker(settings),
    )
