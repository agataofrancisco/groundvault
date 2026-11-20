"""Registos imutáveis devolvidos pelo repositório."""

from dataclasses import dataclass

DOCUMENT_STATUS_INDEXED = "indexed"
DOCUMENT_STATUS_SUPERSEDED = "superseded"


@dataclass(frozen=True)
class DocumentRecord:
    id: str
    tenant_id: str
    logical_id: str
    title: str
    version: int
    checksum: str
    status: str
    acl_groups: tuple[str, ...]
    mime: str
    created_at: str
    chunk_count: int = 0


@dataclass(frozen=True)
class ChunkRecord:
    id: str
    document_id: str
    tenant_id: str
    ordinal: int
    text: str
    section: str | None
    page: int | None
    start_offset: int
    end_offset: int
    acl_groups: tuple[str, ...]
    checksum: str
    version: int
