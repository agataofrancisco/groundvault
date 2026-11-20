"""Extracção de texto por página. Pura em relação ao disco: recebe bytes, devolve texto.

Os offsets dos chunks são sempre relativos ao texto devolvido aqui (normalizado), por página.
"""

import io
from dataclasses import dataclass

from pypdf import PdfReader

from app.errors import IngestionError
from app.ingestion.validation import FileKind


@dataclass(frozen=True)
class PageText:
    page: int | None
    text: str


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def extract_pages(kind: FileKind, data: bytes) -> list[PageText]:
    if kind is FileKind.PDF:
        return _extract_pdf(data)
    return [PageText(page=None, text=_decode_text(data))]


def _decode_text(data: bytes) -> str:
    text = data.decode("utf-8", errors="strict")
    if text.startswith("﻿"):
        text = text[1:]
    return normalize_newlines(text)


def _extract_pdf(data: bytes) -> list[PageText]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise IngestionError(
                "O PDF está protegido por palavra-passe e não pode ser lido.",
                code="pdf_unreadable",
                status_code=422,
            )
        pages = [
            PageText(page=index, text=normalize_newlines(str(page.extract_text() or "")))
            for index, page in enumerate(reader.pages, start=1)
        ]
    except IngestionError:
        raise
    except Exception as exc:  # pypdf levanta muitos tipos de erro para ficheiros corrompidos
        raise IngestionError(
            "Não foi possível ler o PDF. O ficheiro pode estar corrompido.",
            code="pdf_unreadable",
            status_code=422,
        ) from exc

    if not any(page.text.strip() for page in pages):
        raise IngestionError(
            "O PDF não tem texto extraível. Documentos digitalizados precisam de OCR, "
            "que é uma extensão opcional (fora do âmbito actual).",
            code="pdf_no_text",
            status_code=422,
        )
    return pages
