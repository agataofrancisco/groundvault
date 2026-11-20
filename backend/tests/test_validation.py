"""Grupo 3 (3.2): validação de tipo (extensão + assinatura), tamanho, grupos e slugs."""

import pytest

from app.errors import IngestionError
from app.ingestion.validation import (
    FileKind,
    check_signature,
    check_size,
    kind_from_filename,
    parse_acl_groups,
    slugify,
)


@pytest.mark.parametrize(
    ("filename", "kind"),
    [
        ("politica.md", FileKind.MD),
        ("NOTAS.TXT", FileKind.TXT),
        ("Parecer.PDF", FileKind.PDF),
        ("pasta/relatorio.pdf", FileKind.PDF),
    ],
)
def test_accepted_extensions(filename: str, kind: FileKind) -> None:
    assert kind_from_filename(filename) is kind


@pytest.mark.parametrize("filename", ["contrato.docx", "virus.exe", "sem-extensao", None, 42])
def test_unsupported_or_missing_extension_gets_415(filename: object) -> None:
    with pytest.raises(IngestionError) as info:
        kind_from_filename(filename)
    assert info.value.status_code == 415
    assert info.value.code == "unsupported_media_type"
    assert ".pdf" in info.value.message


def test_size_over_limit_gets_413() -> None:
    check_size(100, 100)
    with pytest.raises(IngestionError) as info:
        check_size(101, 100)
    assert info.value.status_code == 413
    assert info.value.code == "file_too_large"


def test_pdf_must_start_with_pdf_signature() -> None:
    check_signature(FileKind.PDF, b"%PDF-1.4 resto")
    with pytest.raises(IngestionError) as info:
        check_signature(FileKind.PDF, b"MZ\x90\x00 executavel renomeado")
    assert info.value.status_code == 415


def test_text_must_be_utf8_without_binary_bytes() -> None:
    check_signature(FileKind.MD, "Ação & prazo".encode())
    with pytest.raises(IngestionError) as info:
        check_signature(FileKind.TXT, b"\x00\x01binario")
    assert info.value.status_code == 415
    with pytest.raises(IngestionError):
        check_signature(FileKind.TXT, "ação".encode("latin-1"))


def test_acl_groups_are_normalised_and_deduplicated() -> None:
    assert parse_acl_groups(" Laboral , fiscal, laboral ") == ("laboral", "fiscal")


@pytest.mark.parametrize("raw", [None, "", " , ", 7, "Bad Group!", "a" * 41])
def test_invalid_acl_groups_get_422(raw: object) -> None:
    with pytest.raises(IngestionError) as info:
        parse_acl_groups(raw)
    assert info.value.status_code == 422
    assert info.value.code == "invalid_acl_groups"


def test_slugify_is_ascii_and_never_empty() -> None:
    assert slugify("Política de Teletrabalho") == "politica-de-teletrabalho"
    assert slugify("  Parecer 2026/01  ") == "parecer-2026-01"
    assert slugify(None) == "documento"
    assert slugify("???") == "documento"
    assert len(slugify("a" * 300)) <= 80
