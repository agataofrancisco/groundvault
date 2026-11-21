"""Indexa o corpus demo (data/demo/corpus.yaml) de forma idempotente.

Uso (a partir da raiz do projecto, com DEMO_MODE=true):
    $env:DEMO_MODE="true"; $env:PYTHONPATH="backend"; .venv/Scripts/python -m app.scripts.seed

Idempotência: um ficheiro cujo conteúdo (SHA-256) já existe no tenant, em qualquer estado,
é ignorado. Se o logical_id ou a versão não coincidirem com o manifesto, é erro.
"""

import argparse
import hashlib
import sys
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from sqlite3 import Connection

from app.config import Settings, get_settings
from app.errors import AppError
from app.ingestion.corpus import CorpusEntry, CorpusError, load_manifest
from app.ingestion.service import ingest_document
from app.retrieval.container import Retrieval, build_retrieval
from app.retrieval.indexing import index_ingested_document
from app.store.db import connect, init_schema
from app.store.repository import find_any_by_checksum

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MANIFEST = ROOT / "data" / "demo" / "corpus.yaml"


class SeedMismatchError(RuntimeError):
    """O conteúdo existe no tenant mas com outro logical_id ou versão do que o manifesto diz."""


@dataclass
class SeedReport:
    indexed: int = 0
    skipped: int = 0
    chunks_written: int = 0
    lines: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def seed_corpus(
    settings: Settings,
    retrieval: Retrieval,
    entries: Sequence[CorpusEntry],
    base_dir: Path,
) -> SeedReport:
    report = SeedReport()
    init_schema(settings.database_path)
    with closing(connect(settings.database_path)) as conn:
        for entry in entries:
            label = f"{entry.logical_id} v{entry.version} ({entry.file})"
            try:
                outcome = _seed_entry(conn, settings, retrieval, entry, base_dir)
            except (OSError, AppError, SeedMismatchError) as exc:
                report.errors.append(f"{label}: {exc}")
                report.lines.append(f"ERRO   {label}: {exc}")
                continue
            if outcome is None:
                report.skipped += 1
                report.lines.append(f"SKIP   {label}: já indexado")
            else:
                report.indexed += 1
                report.chunks_written += outcome
                report.lines.append(f"OK     {label}: {outcome} chunks")
    return report


def _seed_entry(
    conn: Connection,
    settings: Settings,
    retrieval: Retrieval,
    entry: CorpusEntry,
    base_dir: Path,
) -> int | None:
    """Devolve o número de chunks escritos, ou None se o conteúdo já existia."""
    path = base_dir / entry.file
    data = path.read_bytes()
    checksum = hashlib.sha256(data).hexdigest()

    existing = find_any_by_checksum(conn, entry.tenant_id, checksum)
    if existing is not None:
        if existing.logical_id != entry.logical_id or existing.version != entry.version:
            raise SeedMismatchError(
                f"conteúdo já existe como '{existing.logical_id}' v{existing.version}, "
                f"mas o manifesto diz '{entry.logical_id}' v{entry.version}"
            )
        return None

    result = ingest_document(
        conn,
        settings=settings,
        tenant_id=entry.tenant_id,
        filename=path.name,
        data=data,
        title=entry.title,
        logical_id=entry.logical_id,
        acl_groups=",".join(entry.acl_groups),
    )
    if result.version != entry.version:
        raise SeedMismatchError(
            f"versão obtida {result.version}, esperada {entry.version}: "
            "liste as versões por ordem no manifesto"
        )
    index_ingested_document(conn, retrieval, entry.tenant_id, result)
    return result.chunks


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Indexa o corpus demo de forma idempotente.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args(argv)

    settings = get_settings()
    init_schema(settings.database_path)
    try:
        entries = load_manifest(args.manifest)
    except CorpusError as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 2

    report = seed_corpus(settings, build_retrieval(settings), entries, args.manifest.parent)
    for line in report.lines:
        print(line)
    print(
        f"Resumo: {report.indexed} indexados ({report.chunks_written} chunks), "
        f"{report.skipped} já existentes, {len(report.errors)} erros."
    )
    return 1 if report.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
