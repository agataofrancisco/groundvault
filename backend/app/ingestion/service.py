"""Caso de uso de ingestão: valida, deduplica, extrai, divide em chunks e persiste.

Ordem: tipo, tamanho, assinatura, grupos, checksum, dedup, extracção, chunks, versão.
Nada é escrito se alguma etapa falhar (a escrita é uma única transacção).
"""

import hashlib
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePath

from app.config import Settings
from app.errors import IngestionError
from app.ingestion.chunking import chunk_pages
from app.ingestion.extraction import extract_pages
from app.ingestion.validation import (
    MIME_BY_KIND,
    check_signature,
    check_size,
    kind_from_filename,
    parse_acl_groups,
    slugify,
)
from app.store.models import (
    DOCUMENT_STATUS_INDEXED,
    ChunkRecord,
    DocumentRecord,
)
from app.store.repository import (
    find_current_by_logical_id,
    find_indexed_by_checksum,
    insert_chunks,
    insert_document,
    mark_superseded,
)


@dataclass(frozen=True)
class IngestResult:
    document_id: str
    chunks: int
    status: str
    duplicate: bool
    version: int = 1
    superseded_document_id: str | None = None


def ingest_document(
    conn: sqlite3.Connection,
    *,
    settings: Settings,
    tenant_id: str,
    filename: object,
    data: bytes,
    title: object = None,
    logical_id: object = None,
    acl_groups: object = None,
    now: datetime | None = None,
) -> IngestResult:
    kind = kind_from_filename(filename)
    check_size(len(data), settings.max_upload_bytes)
    check_signature(kind, data)
    groups = parse_acl_groups(acl_groups)

    checksum = hashlib.sha256(data).hexdigest()
    existing = find_indexed_by_checksum(conn, tenant_id, checksum)
    if existing is not None:
        return IngestResult(
            document_id=existing.id,
            chunks=existing.chunk_count,
            status=existing.status,
            duplicate=True,
            version=existing.version,
        )

    drafts = chunk_pages(
        extract_pages(kind, data), size=settings.chunk_size, overlap=settings.chunk_overlap
    )
    if not drafts:
        raise IngestionError(
            "O documento não tem texto utilizável.", code="empty_document", status_code=422
        )

    document_title = _title_or_default(title, filename)
    logical = slugify(_text_or_empty(logical_id).strip() or document_title)
    document_id = _new_id()
    created_at = (now or datetime.now(UTC)).isoformat()

    superseded_id: str | None = None
    with conn:
        current = find_current_by_logical_id(conn, tenant_id, logical)
        version = 1
        if current is not None:
            mark_superseded(conn, current.id)
            version = current.version + 1
            superseded_id = current.id

        insert_document(
            conn,
            DocumentRecord(
                id=document_id,
                tenant_id=tenant_id,
                logical_id=logical,
                title=document_title,
                version=version,
                checksum=checksum,
                status=DOCUMENT_STATUS_INDEXED,
                acl_groups=groups,
                mime=MIME_BY_KIND[kind],
                created_at=created_at,
            ),
        )
        insert_chunks(
            conn,
            (
                ChunkRecord(
                    id=f"{document_id}-{draft.ordinal:04d}",
                    document_id=document_id,
                    tenant_id=tenant_id,
                    ordinal=draft.ordinal,
                    text=draft.text,
                    section=draft.section,
                    page=draft.page,
                    start_offset=draft.start_offset,
                    end_offset=draft.end_offset,
                    acl_groups=groups,
                    checksum=checksum,
                    version=version,
                )
                for draft in drafts
            ),
        )

    return IngestResult(
        document_id=document_id,
        chunks=len(drafts),
        status=DOCUMENT_STATUS_INDEXED,
        duplicate=False,
        version=version,
        superseded_document_id=superseded_id,
    )


def _title_or_default(title: object, filename: object) -> str:
    typed = _text_or_empty(title).strip()
    if typed:
        return typed[:200]
    stem = PurePath(_text_or_empty(filename)).stem.strip()
    return stem[:200] or "Documento"


def _text_or_empty(value: object) -> str:
    return value if isinstance(value, str) else ""


def _new_id() -> str:
    return uuid.uuid4().hex
