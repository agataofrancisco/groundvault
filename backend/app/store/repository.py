"""Repositório de documentos e chunks. Todas as consultas de leitura são filtradas por tenant."""

import json
import sqlite3
from collections.abc import Iterable, Sequence

from app.store.models import (
    DOCUMENT_STATUS_INDEXED,
    DOCUMENT_STATUS_SUPERSEDED,
    ChunkDetail,
    ChunkRecord,
    DocumentRecord,
    IndexableChunk,
)


def parse_groups(raw: object) -> tuple[str, ...]:
    """Converte o JSON guardado em tuplo de grupos. Nunca lança erro: valores inválidos dão ()."""
    if not isinstance(raw, str):
        return ()
    try:
        value = json.loads(raw)
    except (ValueError, TypeError):
        return ()
    if not isinstance(value, list):
        return ()
    return tuple(sorted({item for item in value if isinstance(item, str)}))


def _document_from_row(row: sqlite3.Row) -> DocumentRecord:
    keys = row.keys()
    return DocumentRecord(
        id=str(row["id"]),
        tenant_id=str(row["tenant_id"]),
        logical_id=str(row["logical_id"]),
        title=str(row["title"]),
        version=int(row["version"]),
        checksum=str(row["checksum"]),
        status=str(row["status"]),
        acl_groups=parse_groups(row["acl_groups"]),
        mime=str(row["mime"]),
        created_at=str(row["created_at"]),
        chunk_count=int(row["chunk_count"]) if "chunk_count" in keys else 0,
    )


def insert_document(conn: sqlite3.Connection, doc: DocumentRecord) -> None:
    conn.execute(
        """
        INSERT INTO documents (id, tenant_id, logical_id, title, version, checksum, status,
                               acl_groups, mime, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            doc.id,
            doc.tenant_id,
            doc.logical_id,
            doc.title,
            doc.version,
            doc.checksum,
            doc.status,
            json.dumps(sorted(doc.acl_groups)),
            doc.mime,
            doc.created_at,
        ),
    )


def insert_chunks(conn: sqlite3.Connection, chunks: Iterable[ChunkRecord]) -> int:
    rows = [
        (
            chunk.id,
            chunk.document_id,
            chunk.tenant_id,
            chunk.ordinal,
            chunk.text,
            chunk.section,
            chunk.page,
            chunk.start_offset,
            chunk.end_offset,
            json.dumps(sorted(chunk.acl_groups)),
            chunk.checksum,
            chunk.version,
        )
        for chunk in chunks
    ]
    conn.executemany(
        """
        INSERT INTO chunks (id, document_id, tenant_id, ordinal, text, section, page,
                            start_offset, end_offset, acl_groups, checksum, version)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    return len(rows)


_SELECT_WITH_COUNT = """
    SELECT d.*, (SELECT COUNT(*) FROM chunks c WHERE c.document_id = d.id) AS chunk_count
    FROM documents d
"""


def get_document(
    conn: sqlite3.Connection, tenant_id: str, document_id: str
) -> DocumentRecord | None:
    row = conn.execute(
        _SELECT_WITH_COUNT + " WHERE d.tenant_id = ? AND d.id = ?",
        (tenant_id, document_id),
    ).fetchone()
    return _document_from_row(row) if row is not None else None


def list_documents(conn: sqlite3.Connection, tenant_id: str) -> list[DocumentRecord]:
    rows = conn.execute(
        _SELECT_WITH_COUNT + " WHERE d.tenant_id = ? ORDER BY d.created_at, d.id",
        (tenant_id,),
    ).fetchall()
    return [_document_from_row(row) for row in rows]


def find_indexed_by_checksum(
    conn: sqlite3.Connection, tenant_id: str, checksum: str
) -> DocumentRecord | None:
    row = conn.execute(
        _SELECT_WITH_COUNT
        + " WHERE d.tenant_id = ? AND d.checksum = ? AND d.status = ? ORDER BY d.version DESC",
        (tenant_id, checksum, DOCUMENT_STATUS_INDEXED),
    ).fetchone()
    return _document_from_row(row) if row is not None else None


def find_current_by_logical_id(
    conn: sqlite3.Connection, tenant_id: str, logical_id: str
) -> DocumentRecord | None:
    row = conn.execute(
        _SELECT_WITH_COUNT
        + " WHERE d.tenant_id = ? AND d.logical_id = ? AND d.status = ? "
        + "ORDER BY d.version DESC LIMIT 1",
        (tenant_id, logical_id, DOCUMENT_STATUS_INDEXED),
    ).fetchone()
    return _document_from_row(row) if row is not None else None


def mark_superseded(conn: sqlite3.Connection, document_id: str) -> None:
    conn.execute(
        "UPDATE documents SET status = ? WHERE id = ?",
        (DOCUMENT_STATUS_SUPERSEDED, document_id),
    )


def delete_document(conn: sqlite3.Connection, tenant_id: str, document_id: str) -> bool:
    """Remove o documento e os seus chunks. Devolve False se não existir neste tenant."""
    exists = conn.execute(
        "SELECT 1 FROM documents WHERE tenant_id = ? AND id = ?", (tenant_id, document_id)
    ).fetchone()
    if exists is None:
        return False
    conn.execute(
        "DELETE FROM chunks WHERE document_id = ? AND tenant_id = ?", (document_id, tenant_id)
    )
    conn.execute("DELETE FROM documents WHERE id = ? AND tenant_id = ?", (document_id, tenant_id))
    return True


def list_chunks(conn: sqlite3.Connection, document_id: str) -> Sequence[ChunkRecord]:
    rows = conn.execute(
        "SELECT * FROM chunks WHERE document_id = ? ORDER BY ordinal", (document_id,)
    ).fetchall()
    return [
        ChunkRecord(
            id=str(row["id"]),
            document_id=str(row["document_id"]),
            tenant_id=str(row["tenant_id"]),
            ordinal=int(row["ordinal"]),
            text=str(row["text"]),
            section=row["section"],
            page=row["page"],
            start_offset=int(row["start_offset"]),
            end_offset=int(row["end_offset"]),
            acl_groups=parse_groups(row["acl_groups"]),
            checksum=str(row["checksum"]),
            version=int(row["version"]),
        )
        for row in rows
    ]


def find_any_by_checksum(
    conn: sqlite3.Connection, tenant_id: str, checksum: str
) -> DocumentRecord | None:
    """Procura por conteúdo idêntico em qualquer estado (usado pelo seed para ser idempotente)."""
    row = conn.execute(
        _SELECT_WITH_COUNT + " WHERE d.tenant_id = ? AND d.checksum = ? ORDER BY d.version DESC",
        (tenant_id, checksum),
    ).fetchone()
    return _document_from_row(row) if row is not None else None


def list_indexable_chunks(
    conn: sqlite3.Connection, tenant_id: str, include_superseded: bool
) -> list[IndexableChunk]:
    sql = """
        SELECT c.id AS chunk_id, c.tenant_id AS tenant_id, c.text AS text,
               d.acl_groups AS acl_groups
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        WHERE c.tenant_id = ?
    """
    params: list[object] = [tenant_id]
    if not include_superseded:
        sql += " AND d.status = ?"
        params.append(DOCUMENT_STATUS_INDEXED)
    # Ordem estável pela identidade lógica, e não pelo id aleatório do documento: os empates de
    # BM25 desempatam sempre da mesma forma, por isso a avaliação é reproduzível entre execuções.
    sql += " ORDER BY d.logical_id, d.version, c.ordinal"
    rows = conn.execute(sql, params).fetchall()
    return [
        IndexableChunk(
            chunk_id=str(row["chunk_id"]),
            tenant_id=str(row["tenant_id"]),
            text=str(row["text"]),
            acl_groups=parse_groups(row["acl_groups"]),
        )
        for row in rows
    ]


def get_chunk_details(conn: sqlite3.Connection, chunk_ids: Sequence[str]) -> dict[str, ChunkDetail]:
    """Detalhes de chunks por id, sem filtro de tenant: quem chama tem de revalidar a permissão."""
    unique = list(dict.fromkeys(chunk_ids))
    if not unique:
        return {}
    placeholders = ",".join("?" * len(unique))
    rows = conn.execute(
        f"""
        SELECT c.id AS chunk_id, c.document_id AS document_id, c.tenant_id AS tenant_id,
               c.section AS section, c.page AS page, c.text AS text,
               d.title AS title, d.version AS version, d.status AS status,
               d.acl_groups AS acl_groups
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        WHERE c.id IN ({placeholders})
        """,
        unique,
    ).fetchall()
    details = (
        ChunkDetail(
            chunk_id=str(row["chunk_id"]),
            document_id=str(row["document_id"]),
            tenant_id=str(row["tenant_id"]),
            title=str(row["title"]),
            version=int(row["version"]),
            status=str(row["status"]),
            section=row["section"] if isinstance(row["section"], str) else None,
            page=int(row["page"]) if isinstance(row["page"], int) else None,
            text=str(row["text"]),
            acl_groups=parse_groups(row["acl_groups"]),
        )
        for row in rows
    )
    return {detail.chunk_id: detail for detail in details}
