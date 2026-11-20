"""Grupo 3 (3.2): extracção de texto por página, PDF sem texto (422) e PDF corrompido."""

import pytest

from app.errors import IngestionError
from app.ingestion.extraction import extract_pages
from app.ingestion.validation import FileKind
from tests.pdf_factory import make_blank_pdf, make_text_pdf


def test_pdf_text_is_extracted_per_page_with_page_numbers() -> None:
    data = make_text_pdf(
        [
            ["1. Objeto", "A política regula o teletrabalho."],
            ["2. Prazos", "O pedido tem 15 dias de antecedência."],
        ]
    )
    pages = extract_pages(FileKind.PDF, data)

    assert [p.page for p in pages] == [1, 2]
    assert "A política regula o teletrabalho." in pages[0].text
    assert "15 dias" in pages[1].text
    assert "15 dias" not in pages[0].text


def test_pdf_accents_survive_extraction() -> None:
    data = make_text_pdf([["Âmbito: prazo máximo ação"]])
    text = extract_pages(FileKind.PDF, data)[0].text
    assert "Âmbito" in text
    assert "ação" in text


def test_blank_pdf_is_rejected_with_pdf_no_text() -> None:
    with pytest.raises(IngestionError) as info:
        extract_pages(FileKind.PDF, make_blank_pdf())
    assert info.value.status_code == 422
    assert info.value.code == "pdf_no_text"
    assert "OCR" in info.value.message


def test_corrupt_pdf_is_rejected_without_crashing() -> None:
    with pytest.raises(IngestionError) as info:
        extract_pages(FileKind.PDF, b"%PDF-1.4\nlixo sem estrutura xref \x00\xff")
    assert info.value.status_code == 422
    assert info.value.code in {"pdf_unreadable", "pdf_no_text"}


def test_text_file_strips_bom_and_normalises_newlines() -> None:
    data = "﻿Primeira linha\r\nSegunda linha\rTerceira".encode()
    pages = extract_pages(FileKind.TXT, data)
    assert len(pages) == 1
    assert pages[0].page is None
    assert pages[0].text == "Primeira linha\nSegunda linha\nTerceira"
