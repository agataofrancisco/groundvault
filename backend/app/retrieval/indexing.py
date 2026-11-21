"""Mantém os índices derivados em sintonia com o SQLite após upload, nova versão e remoção."""

from sqlite3 import Connection

from app.ingestion.service import IngestResult
from app.retrieval.container import Retrieval
from app.store.models import DOCUMENT_STATUS_SUPERSEDED
from app.store.repository import get_document, list_chunks


def index_ingested_document(
    conn: Connection, retrieval: Retrieval, tenant_id: str, result: IngestResult
) -> None:
    """Chamar só depois de a ingestão ter feito commit no SQLite."""
    if result.duplicate:
        return
    if result.superseded_document_id is not None:
        retrieval.dense.set_document_status(
            tenant_id, result.superseded_document_id, DOCUMENT_STATUS_SUPERSEDED
        )
    document = get_document(conn, tenant_id, result.document_id)
    if document is not None:
        retrieval.dense.index_document(document, list_chunks(conn, result.document_id))
    retrieval.bm25.invalidate_tenant(tenant_id)


def forget_document(retrieval: Retrieval, tenant_id: str, document_id: str) -> None:
    """Chamar depois de a remoção ter feito commit no SQLite."""
    retrieval.dense.delete_document(tenant_id, document_id)
    retrieval.bm25.invalidate_tenant(tenant_id)
