"""Grupo 3 (3.1): schema SQLite e repositório (criar, ler, superseded, eliminar)."""

import sqlite3
from pathlib import Path

from app.store.db import connect, init_schema
from app.store.models import ChunkRecord, DocumentRecord
from app.store.repository import (
    delete_document,
    find_current_by_logical_id,
    get_document,
    insert_chunks,
    insert_document,
    list_chunks,
    list_documents,
    mark_superseded,
    parse_groups,
)

NOW = "2026-11-20T10:00:00+00:00"


def _doc(doc_id: str, tenant: str = "vm-advogados", version: int = 1) -> DocumentRecord:
    return DocumentRecord(
        id=doc_id,
        tenant_id=tenant,
        logical_id="politica-teletrabalho",
        title="Política de Teletrabalho",
        version=version,
        checksum=f"sha-{doc_id}",
        status="indexed",
        acl_groups=("laboral", "fiscal"),
        mime="text/markdown",
        created_at=NOW,
    )


def _chunk(doc_id: str, ordinal: int, tenant: str = "vm-advogados") -> ChunkRecord:
    return ChunkRecord(
        id=f"{doc_id}-{ordinal:04d}",
        document_id=doc_id,
        tenant_id=tenant,
        ordinal=ordinal,
        text=f"texto {ordinal}",
        section="1. Âmbito",
        page=None,
        start_offset=ordinal * 10,
        end_offset=ordinal * 10 + 9,
        acl_groups=("laboral", "fiscal"),
        checksum=f"sha-{doc_id}",
        version=1,
    )


def _db(tmp_path: Path) -> sqlite3.Connection:
    path = tmp_path / "store.sqlite"
    init_schema(path)
    return connect(path)


def test_create_read_and_count_chunks(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    with conn:
        insert_document(conn, _doc("d1"))
        insert_chunks(conn, [_chunk("d1", 0), _chunk("d1", 1)])

    stored = get_document(conn, "vm-advogados", "d1")
    assert stored is not None
    assert stored.acl_groups == ("fiscal", "laboral")
    assert stored.chunk_count == 2
    assert [c.ordinal for c in list_chunks(conn, "d1")] == [0, 1]


def test_mark_superseded_keeps_row_and_changes_status(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    with conn:
        insert_document(conn, _doc("d1"))
        mark_superseded(conn, "d1")

    stored = get_document(conn, "vm-advogados", "d1")
    assert stored is not None
    assert stored.status == "superseded"


def test_current_version_ignores_superseded(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    with conn:
        insert_document(conn, _doc("v1", version=1))
        mark_superseded(conn, "v1")
        insert_document(conn, _doc("v2", version=2))

    current = find_current_by_logical_id(conn, "vm-advogados", "politica-teletrabalho")
    assert current is not None
    assert current.id == "v2"


def test_reads_are_scoped_to_tenant(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    with conn:
        insert_document(conn, _doc("d1", tenant="vm-advogados"))

    assert get_document(conn, "norte-compliance", "d1") is None
    assert list_documents(conn, "norte-compliance") == []
    assert len(list_documents(conn, "vm-advogados")) == 1


def test_delete_removes_document_and_chunks(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    with conn:
        insert_document(conn, _doc("d1"))
        insert_chunks(conn, [_chunk("d1", 0)])

    with conn:
        assert delete_document(conn, "vm-advogados", "d1") is True
    assert get_document(conn, "vm-advogados", "d1") is None
    assert list_chunks(conn, "d1") == []


def test_second_delete_is_a_noop_returning_false(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    with conn:
        insert_document(conn, _doc("d1"))
    with conn:
        assert delete_document(conn, "vm-advogados", "d1") is True
        assert delete_document(conn, "vm-advogados", "d1") is False


def test_delete_from_other_tenant_does_nothing(tmp_path: Path) -> None:
    conn = _db(tmp_path)
    with conn:
        insert_document(conn, _doc("d1", tenant="vm-advogados"))
        insert_chunks(conn, [_chunk("d1", 0)])
    with conn:
        assert delete_document(conn, "norte-compliance", "d1") is False
    assert get_document(conn, "vm-advogados", "d1") is not None
    assert len(list_chunks(conn, "d1")) == 1


def test_parse_groups_never_raises() -> None:
    assert parse_groups(None) == ()
    assert parse_groups(123) == ()
    assert parse_groups("nao-e-json{") == ()
    assert parse_groups('{"a": 1}') == ()
    assert parse_groups('["fiscal", 3, "laboral", "fiscal"]') == ("fiscal", "laboral")
