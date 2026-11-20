"""Grupo 3 (3.4): deduplicação por checksum, versões por logical_id e falhas sem escrita."""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from app.config import Settings
from app.errors import IngestionError
from app.ingestion.service import IngestResult, ingest_document
from app.store.db import connect, init_schema
from app.store.repository import find_current_by_logical_id, list_chunks, list_documents
from tests.conftest import make_settings
from tests.pdf_factory import make_blank_pdf

V1 = "# Política de Teletrabalho\n\n1. Objeto\n\nOs pedidos têm 15 dias de antecedência.\n"
V2 = "# Política de Teletrabalho\n\n1. Objeto\n\nOs pedidos têm 30 dias de antecedência.\n"
VM = "vm-advogados"
NORTE = "norte-compliance"


@dataclass(frozen=True)
class Upload:
    content: bytes
    filename: str = "politica.md"
    tenant_id: str = VM
    title: str | None = "Política de Teletrabalho"
    logical_id: str | None = None
    acl_groups: str | None = "laboral"


@pytest.fixture
def conn(settings: Settings) -> Iterator[sqlite3.Connection]:
    init_schema(settings.database_path)
    connection = connect(settings.database_path)
    yield connection
    connection.close()


def _ingest(conn: sqlite3.Connection, settings: Settings, upload: Upload) -> IngestResult:
    return ingest_document(
        conn,
        settings=settings,
        tenant_id=upload.tenant_id,
        filename=upload.filename,
        data=upload.content,
        title=upload.title,
        logical_id=upload.logical_id,
        acl_groups=upload.acl_groups,
    )


def _md(text: str, **overrides: str | None) -> Upload:
    return replace(Upload(content=text.encode("utf-8")), **overrides)


def test_first_upload_indexes_chunks(conn: sqlite3.Connection, settings: Settings) -> None:
    result = _ingest(conn, settings, _md(V1))
    assert result.duplicate is False
    assert result.status == "indexed"
    assert result.chunks >= 1
    assert len(list_chunks(conn, result.document_id)) == result.chunks


def test_identical_upload_returns_existing_document(
    conn: sqlite3.Connection, settings: Settings
) -> None:
    first = _ingest(conn, settings, _md(V1))
    second = _ingest(conn, settings, _md(V1, filename="copia.md", title="Outro título"))

    assert second.duplicate is True
    assert second.document_id == first.document_id
    assert second.chunks == first.chunks
    assert len(list_documents(conn, VM)) == 1


def test_same_content_in_other_tenant_is_not_a_duplicate(
    conn: sqlite3.Connection, settings: Settings
) -> None:
    _ingest(conn, settings, _md(V1))
    other = _ingest(conn, settings, _md(V1, tenant_id=NORTE))
    assert other.duplicate is False


def test_new_content_with_same_logical_id_creates_version_two(
    conn: sqlite3.Connection, settings: Settings
) -> None:
    v1 = _ingest(conn, settings, _md(V1, logical_id="politica-teletrabalho"))
    v2 = _ingest(conn, settings, _md(V2, logical_id="politica-teletrabalho"))

    assert v2.duplicate is False
    assert v2.document_id != v1.document_id
    current = find_current_by_logical_id(conn, VM, "politica-teletrabalho")
    assert current is not None
    assert current.id == v2.document_id
    assert current.version == 2

    by_id = {d.id: (d.version, d.status) for d in list_documents(conn, VM)}
    assert by_id[v1.document_id] == (1, "superseded")
    assert by_id[v2.document_id] == (2, "indexed")


def test_reuploading_superseded_content_creates_a_new_version(
    conn: sqlite3.Connection, settings: Settings
) -> None:
    _ingest(conn, settings, _md(V1, logical_id="politica-teletrabalho"))
    _ingest(conn, settings, _md(V2, logical_id="politica-teletrabalho"))
    again = _ingest(conn, settings, _md(V1, logical_id="politica-teletrabalho"))

    # A dedup só compara com versões indexadas: o conteúdo antigo volta como versão 3.
    assert again.duplicate is False
    current = find_current_by_logical_id(conn, VM, "politica-teletrabalho")
    assert current is not None
    assert current.version == 3


def test_logical_id_defaults_to_slug_of_title(conn: sqlite3.Connection, settings: Settings) -> None:
    _ingest(conn, settings, _md(V1, title="Política de Teletrabalho"))
    stored = list_documents(conn, VM)
    assert [d.logical_id for d in stored] == ["politica-de-teletrabalho"]


def test_title_defaults_to_filename_stem(conn: sqlite3.Connection, settings: Settings) -> None:
    _ingest(conn, settings, _md(V1, title=None, filename="pasta/Parecer Fiscal.md"))
    stored = list_documents(conn, VM)
    assert stored[0].title == "Parecer Fiscal"


def test_pdf_without_text_writes_nothing(conn: sqlite3.Connection, settings: Settings) -> None:
    upload = Upload(content=make_blank_pdf(), filename="digitalizado.pdf")
    with pytest.raises(IngestionError) as info:
        _ingest(conn, settings, upload)
    assert info.value.code == "pdf_no_text"
    assert list_documents(conn, VM) == []


def test_invalid_groups_write_nothing(conn: sqlite3.Connection, settings: Settings) -> None:
    with pytest.raises(IngestionError) as info:
        _ingest(conn, settings, _md(V1, acl_groups=""))
    assert info.value.code == "invalid_acl_groups"
    assert list_documents(conn, VM) == []


def test_whitespace_only_document_is_rejected(conn: sqlite3.Connection, settings: Settings) -> None:
    with pytest.raises(IngestionError) as info:
        _ingest(conn, settings, _md("   \n\n  \n", filename="vazio.txt"))
    assert info.value.code == "empty_document"
    assert list_documents(conn, VM) == []


def test_oversized_upload_is_rejected_before_indexing(tmp_path: Path) -> None:
    small = make_settings(tmp_path, max_upload_bytes=20)
    init_schema(small.database_path)
    connection = connect(small.database_path)
    try:
        with pytest.raises(IngestionError) as info:
            _ingest(connection, small, _md(V1))
        assert info.value.status_code == 413
        assert list_documents(connection, VM) == []
    finally:
        connection.close()
