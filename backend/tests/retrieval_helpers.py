"""Helpers de pesquisa para os testes: ingestão directa no SQLite e corpus demo."""

import sqlite3
from pathlib import Path

from app.config import Settings
from app.ingestion.service import IngestResult, ingest_document
from app.store.db import connect, init_schema

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_MANIFEST = REPO_ROOT / "data" / "demo" / "corpus.yaml"


def open_db(settings: Settings) -> sqlite3.Connection:
    init_schema(settings.database_path)
    return connect(settings.database_path)


def ingest_text(
    conn: sqlite3.Connection,
    settings: Settings,
    *,
    tenant_id: str,
    text: str,
    title: str,
    logical_id: str,
    groups: str,
    filename: str = "documento.md",
) -> IngestResult:
    return ingest_document(
        conn,
        settings=settings,
        tenant_id=tenant_id,
        filename=filename,
        data=text.encode("utf-8"),
        title=title,
        logical_id=logical_id,
        acl_groups=groups,
    )
