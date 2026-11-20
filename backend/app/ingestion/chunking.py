"""Chunking estrutural. Funções puras: texto de entrada, lista de chunks com offsets de saída.

Regras:
- Títulos (Markdown `#`, `1.`, `1.1`, `Artigo N.º`) iniciam uma nova secção. A secção
  transporta-se entre páginas do mesmo documento.
- Um parágrafo (bloco separado por linhas em branco) é a unidade mínima de agrupamento.
- Um chunk nunca atravessa uma fronteira de página nem de secção.
- Chunks acima de `size` são divididos por janelas com `overlap` de sobreposição.
- Invariante: `text == page_text[start_offset:end_offset]` para todo o chunk.
"""

import re
from dataclasses import dataclass

from app.ingestion.extraction import PageText

MAX_HEADING_LENGTH = 120
_MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+(?P<title>\S.*?)\s*#*$")
_NUMBERED_HEADING = re.compile(r"^\d+(?:\.\d+)+\.?\s+\S.*$|^\d+\.\s+\S.*$")
_ARTICLE_HEADING = re.compile(r"^artigo\s+\d+.*$", re.IGNORECASE)


@dataclass(frozen=True)
class ChunkDraft:
    ordinal: int
    page: int | None
    section: str | None
    start_offset: int
    end_offset: int
    text: str


@dataclass(frozen=True)
class _Block:
    start: int
    end: int
    section: str | None


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    section: str | None


def detect_heading(line: str) -> str | None:
    """Devolve o título se a linha for um cabeçalho de secção, senão None."""
    stripped = line.strip()
    if not stripped or len(stripped) > MAX_HEADING_LENGTH:
        return None
    markdown = _MARKDOWN_HEADING.match(stripped)
    if markdown is not None:
        return markdown.group("title")
    if _NUMBERED_HEADING.match(stripped) or _ARTICLE_HEADING.match(stripped):
        return stripped
    return None


def chunk_pages(pages: list[PageText], size: int, overlap: int) -> list[ChunkDraft]:
    if size < 1 or overlap < 0 or overlap >= size:
        raise ValueError("chunk_size tem de ser >= 1 e chunk_overlap < chunk_size")

    drafts: list[ChunkDraft] = []
    section: str | None = None
    for page in pages:
        blocks, section = _split_blocks(page.text, section)
        spans = _pack(page.text, blocks, size, overlap)
        for span in spans:
            trimmed = _trim(page.text, span.start, span.end)
            if trimmed is None:
                continue
            start, end = trimmed
            drafts.append(
                ChunkDraft(
                    ordinal=len(drafts),
                    page=page.page,
                    section=span.section,
                    start_offset=start,
                    end_offset=end,
                    text=page.text[start:end],
                )
            )
    return drafts


def _split_blocks(text: str, section: str | None) -> tuple[list[_Block], str | None]:
    blocks: list[_Block] = []
    paragraph_start: int | None = None
    paragraph_end = 0
    position = 0

    for line in text.split("\n"):
        line_start = position
        line_end = position + len(line)
        position = line_end + 1

        if not line.strip():
            if paragraph_start is not None:
                blocks.append(_Block(paragraph_start, paragraph_end, section))
                paragraph_start = None
            continue

        title = detect_heading(line)
        if title is not None:
            if paragraph_start is not None:
                blocks.append(_Block(paragraph_start, paragraph_end, section))
                paragraph_start = None
            section = title
            blocks.append(_Block(line_start, line_end, section))
            continue

        if paragraph_start is None:
            paragraph_start = line_start
        paragraph_end = line_end

    if paragraph_start is not None:
        blocks.append(_Block(paragraph_start, paragraph_end, section))
    return blocks, section


def _pack(text: str, blocks: list[_Block], size: int, overlap: int) -> list[_Span]:
    """Agrupa blocos em chunks. Um bloco que não cabe com a sobreposição é dividido em janelas.

    O último fragmento fica como chunk corrente, para que blocos seguintes da mesma secção
    possam ser agrupados com ele.
    """
    spans: list[_Span] = []
    current: _Span | None = None

    for block in blocks:
        fits = block.end - block.start <= size
        if current is not None and fits and current.section == block.section:
            if block.end - current.start <= size:
                current = _Span(current.start, block.end, current.section)
                continue

        previous = current
        if previous is not None:
            spans.append(previous)
            current = None

        start = block.start
        if previous is not None and previous.section == block.section:
            start = _overlap_start(text, previous.start, previous.end, overlap, block.start)

        if block.end - start <= size:
            current = _Span(start, block.end, block.section)
            continue

        windows = _split_long(text, start, block.end, size, overlap)
        spans.extend(_Span(s, e, block.section) for s, e in windows[:-1])
        last_start, last_end = windows[-1]
        current = _Span(last_start, last_end, block.section)

    if current is not None:
        spans.append(current)
    return spans


def _overlap_start(
    text: str, previous_start: int, previous_end: int, overlap: int, fallback: int
) -> int:
    """Início da sobreposição: até `overlap` caracteres do chunk anterior."""
    if overlap == 0:
        return fallback
    candidate = max(previous_end - overlap, previous_start)
    while candidate < previous_end and not text[candidate - 1 : candidate].isspace():
        candidate += 1
    if candidate >= previous_end or candidate <= previous_start:
        return fallback
    return candidate


def _split_long(text: str, start: int, end: int, size: int, overlap: int) -> list[tuple[int, int]]:
    """Divide um bloco maior que `size` em janelas, preferindo cortar em espaços."""
    windows: list[tuple[int, int]] = []
    position = start
    while position < end:
        window_end = min(position + size, end)
        if window_end < end:
            space = text.rfind(" ", position + size // 2, window_end)
            if space > position:
                window_end = space
        windows.append((position, window_end))
        if window_end >= end:
            break
        next_start = max(window_end - overlap, position + 1)
        while next_start < window_end and not text[next_start - 1 : next_start].isspace():
            next_start += 1
        position = next_start
    return windows


def _trim(text: str, start: int, end: int) -> tuple[int, int] | None:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    if end <= start:
        return None
    return start, end
