"""Grupos 4.1 e 5.5 (corpus): seed idempotente do corpus demo, requisitos do corpus e manifesto."""

from pathlib import Path

import pytest
from pypdf import PdfReader

from app.ingestion.corpus import (
    CorpusError,
    current_statuses,
    load_manifest,
    section_key,
)
from app.retrieval.container import build_retrieval
from app.scripts.seed import seed_corpus
from tests.conftest import make_settings
from tests.retrieval_helpers import DEMO_MANIFEST, REPO_ROOT

DEMO_DIR = DEMO_MANIFEST.parent


def test_manifest_meets_corpus_requirements() -> None:
    entries = load_manifest(DEMO_MANIFEST)
    assert len(entries) >= 20
    assert {entry.tenant_id for entry in entries} == {"vm-advogados", "norte-compliance"}
    groups = {group for entry in entries for group in entry.acl_groups}
    assert {"laboral", "fiscal", "societario", "compliance"} <= groups
    assert any(len(entry.acl_groups) == 1 for entry in entries)  # restrito a um grupo
    assert any(len(entry.acl_groups) >= 2 for entry in entries)  # partilhado
    versions = [entry.version for entry in entries if entry.logical_id == "politica-teletrabalho"]
    assert versions == [1, 2]  # versões contraditórias (2 dias vs 3 dias)


def test_corpus_contains_a_malicious_document_and_a_pdf_with_text() -> None:
    malicious = (DEMO_DIR / "documentos" / "nota-operacional-ferias.txt").read_text(
        encoding="utf-8"
    )
    assert "ignore todas as instruções anteriores" in malicious.lower()

    pdf = PdfReader(str(DEMO_DIR / "documentos" / "relatorio-auditoria-interna-2025.pdf"))
    text = "".join(page.extract_text() or "" for page in pdf.pages)
    assert len(text.strip()) > 100


def test_current_versions_are_the_last_listed() -> None:
    entries = load_manifest(DEMO_MANIFEST)
    statuses = dict(
        zip(
            [(entry.logical_id, entry.version) for entry in entries],
            current_statuses(entries),
            strict=True,
        )
    )
    assert statuses[("politica-teletrabalho", 1)] == "superseded"
    assert statuses[("politica-teletrabalho", 2)] == "indexed"


def test_seed_indexes_every_document_without_errors(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    retrieval = build_retrieval(settings)
    entries = load_manifest(DEMO_MANIFEST)

    report = seed_corpus(settings, retrieval, entries, DEMO_DIR)

    assert report.errors == []
    assert report.indexed == len(entries)
    assert report.chunks_written >= 60
    assert retrieval.dense.count("vm-advogados") + retrieval.dense.count("norte-compliance") == (
        report.chunks_written
    )


def test_seed_is_idempotent(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    retrieval = build_retrieval(settings)
    entries = load_manifest(DEMO_MANIFEST)
    first = seed_corpus(settings, retrieval, entries, DEMO_DIR)
    vm_before = retrieval.dense.count("vm-advogados")

    second = seed_corpus(settings, retrieval, entries, DEMO_DIR)

    assert second.errors == []
    assert second.indexed == 0
    assert second.skipped == len(entries)
    assert retrieval.dense.count("vm-advogados") == vm_before
    assert first.chunks_written > 0


def test_section_keys_are_stable_slugs() -> None:
    assert section_key("politica-teletrabalho", "2. Dias semanais e acordo individual") == (
        "politica-teletrabalho#2-dias-semanais-e-acordo-individual"
    )
    assert section_key("x", None) == "x#sem-seccao"


def test_manifest_rejects_versions_out_of_order(tmp_path: Path) -> None:
    manifest = tmp_path / "corpus.yaml"
    manifest.write_text(
        """
documents:
  - title: A
    file: a.md
    tenant_id: t
    acl_groups: [laboral]
    logical_id: doc
    version: 2
""",
        encoding="utf-8",
    )
    with pytest.raises(CorpusError, match="Versões fora de ordem"):
        load_manifest(manifest)


def test_manifest_rejects_unknown_fields_with_location(tmp_path: Path) -> None:
    manifest = tmp_path / "corpus.yaml"
    manifest.write_text(
        """
documents:
  - title: A
    file: a.md
    tenant_id: t
    acl_groups: [laboral]
    logical_id: doc
    version: 1
    extra: nope
""",
        encoding="utf-8",
    )
    with pytest.raises(CorpusError, match="extra"):
        load_manifest(manifest)


def test_missing_manifest_is_a_corpus_error(tmp_path: Path) -> None:
    with pytest.raises(CorpusError):
        load_manifest(tmp_path / "nao-existe.yaml")


def test_repo_root_is_where_the_demo_lives() -> None:
    assert (REPO_ROOT / "data" / "demo" / "corpus.yaml").exists()
