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
class IndexableChunk:
    """Chunk com o texto e as permissões necessárias para construir índices (BM25)."""

    chunk_id: str
    tenant_id: str
    text: str
    acl_groups: tuple[str, ...]


@dataclass(frozen=True)
class ChunkDetail:
    """Chunk com os metadados de apresentação e a permissão do documento a que pertence."""

    chunk_id: str
    document_id: str
    tenant_id: str
    title: str
    version: int
    status: str
    section: str | None
    page: int | None
    text: str
    acl_groups: tuple[str, ...]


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
