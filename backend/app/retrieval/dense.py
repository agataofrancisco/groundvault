"""Índice denso ChromaDB, derivado do SQLite (o SQLite é a fonte de verdade).

Uma colecção por tenant. Metadados por vector: tenant_id, document_id, status, version e
`grp_<grupo>: True` para cada grupo ACL. A filtragem por grupo é feita no `where`
($or sobre grp_*); o resultado é sempre revalidado contra o SQLite (ver access.py).
"""

import hashlib
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.retrieval.embeddings import Embedder
from app.store.models import DOCUMENT_STATUS_INDEXED, ChunkRecord, DocumentRecord

_STATUS_KEY = "status"
_DOCUMENT_KEY = "document_id"


@dataclass(frozen=True)
class DenseHit:
    chunk_id: str
    score: float  # similaridade cosseno (1 - distância)


def collection_name_for_tenant(tenant_id: str) -> str:
    """Nome de colecção válido para o Chroma (3-63 caracteres alfanuméricos, '-', '_', '.')."""
    digest = hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()[:40]
    return f"gv-{digest}"


def group_key(group: str) -> str:
    return f"grp_{group}"


def document_metadata(document: DocumentRecord, status: str | None = None) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "tenant_id": document.tenant_id,
        _DOCUMENT_KEY: document.id,
        _STATUS_KEY: status or document.status,
        "version": document.version,
    }
    for group in document.acl_groups:
        metadata[group_key(group)] = True
    return metadata


def build_where(tenant_id: str, groups: Iterable[str], include_superseded: bool) -> dict[str, Any]:
    """Filtro Chroma: tenant E (algum grupo do utilizador) E (indexado, se não incluir antigas)."""
    conditions: list[dict[str, Any]] = [{"tenant_id": {"$eq": tenant_id}}]
    if not include_superseded:
        conditions.append({_STATUS_KEY: {"$eq": DOCUMENT_STATUS_INDEXED}})
    group_conditions = [{group_key(group): {"$eq": True}} for group in sorted(set(groups))]
    if len(group_conditions) == 1:
        conditions.append(group_conditions[0])
    else:
        conditions.append({"$or": group_conditions})
    return {"$and": conditions}


class DenseIndex:
    def __init__(self, path: Path, embedder: Embedder) -> None:
        path.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(
            path=str(path), settings=ChromaSettings(anonymized_telemetry=False)
        )
        self._embedder = embedder
        self._lock = threading.RLock()

    def close(self) -> None:
        """Fecha os recursos persistentes do cliente Chroma."""
        with self._lock:
            close = getattr(self._client, "close", None)
            if callable(close):
                close()

    def index_document(self, document: DocumentRecord, chunks: Sequence[ChunkRecord]) -> int:
        if not chunks:
            return 0
        vectors = self._embedder.embed_passages([chunk.text for chunk in chunks])
        metadatas = [document_metadata(document) for _ in chunks]
        with self._lock:
            self._collection(document.tenant_id).upsert(
                ids=[chunk.id for chunk in chunks],
                embeddings=vectors,
                metadatas=metadatas,
            )
        return len(chunks)

    def set_document_status(self, tenant_id: str, document_id: str, status: str) -> int:
        """Actualiza o estado dos vectores de um documento (ex.: marcar como superseded)."""
        with self._lock:
            collection = self._collection(tenant_id)
            found = collection.get(
                where={_DOCUMENT_KEY: {"$eq": document_id}},
                include=["embeddings", "metadatas"],
            )
            ids = list(found["ids"])
            if not ids:
                return 0
            metadatas = [{**(meta or {}), _STATUS_KEY: status} for meta in found["metadatas"] or []]
            collection.upsert(ids=ids, embeddings=found["embeddings"], metadatas=metadatas)
            return len(ids)

    def delete_document(self, tenant_id: str, document_id: str) -> None:
        with self._lock:
            self._collection(tenant_id).delete(where={_DOCUMENT_KEY: {"$eq": document_id}})

    def count(self, tenant_id: str) -> int:
        with self._lock:
            return int(self._collection(tenant_id).count())

    def ping(self) -> bool:
        """Verifica que o Chroma local responde (usado pelo /health). Nunca levanta erro."""
        try:
            with self._lock:
                self._client.heartbeat()
        except Exception:  # o health reporta 'error' em vez de falhar
            return False
        return True

    def search(
        self,
        tenant_id: str,
        groups: Iterable[str],
        query_vector: list[float],
        limit: int,
        include_superseded: bool,
    ) -> list[DenseHit]:
        group_list = sorted(set(groups))
        if not group_list or limit < 1:
            return []
        where = build_where(tenant_id, group_list, include_superseded)
        with self._lock:
            result = self._collection(tenant_id).query(
                query_embeddings=[query_vector],
                n_results=limit,
                where=where,
                include=["distances"],
            )
        ids = result["ids"][0] if result["ids"] else []
        distances = result["distances"][0] if result["distances"] else []
        return [
            DenseHit(chunk_id=str(chunk_id), score=1.0 - float(distance))
            for chunk_id, distance in zip(ids, distances, strict=True)
        ]

    def _collection(self, tenant_id: str) -> Any:
        return self._client.get_or_create_collection(
            name=collection_name_for_tenant(tenant_id),
            metadata={"hnsw:space": "cosine"},
        )
