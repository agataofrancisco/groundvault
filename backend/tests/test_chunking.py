"""Grupo 3 (3.3): chunking estrutural. Offsets reproduzem o texto; secções longas mantêm título."""

import pytest

from app.ingestion.chunking import ChunkDraft, chunk_pages, detect_heading
from app.ingestion.extraction import PageText, extract_pages
from app.ingestion.validation import FileKind
from tests.pdf_factory import make_text_pdf

MD_SAMPLE = """# Política de Teletrabalho

## 1. Âmbito
Esta política aplica-se a todos os colaboradores que trabalhem remotamente.

## 2. Prazos
O pedido deve ser apresentado com 15 dias de antecedência.

Os pedidos urgentes podem ser aprovados pela direção em 48 horas.
"""


def _long_section(paragraphs: int = 12, words: int = 40) -> str:
    body = "\n\n".join(" ".join(f"palavra{p}_{w}" for w in range(words)) for p in range(paragraphs))
    return "# Secção longa\n\n" + body + "\n"


@pytest.mark.parametrize(
    ("line", "title"),
    [
        ("# Política de Teletrabalho", "Política de Teletrabalho"),
        ("### 2.3 Sub-secção", "2.3 Sub-secção"),
        ("1. Objeto", "1. Objeto"),
        ("1.1 Âmbito pessoal", "1.1 Âmbito pessoal"),
        ("Artigo 3.º Prazos", "Artigo 3.º Prazos"),
        ("ARTIGO 12.º", "ARTIGO 12.º"),
    ],
)
def test_headings_are_detected(line: str, title: str) -> None:
    assert detect_heading(line) == title


@pytest.mark.parametrize(
    "line",
    [
        "",
        "texto corrido sem título",
        "2024 foi um ano difícil",
        "#sem-espaco",
        "x" * 130,
    ],
)
def test_ordinary_lines_are_not_headings(line: str) -> None:
    assert detect_heading(line) is None


def test_markdown_sections_become_chunk_titles() -> None:
    drafts = chunk_pages([PageText(None, MD_SAMPLE)], size=1000, overlap=150)
    sections = [d.section for d in drafts]
    assert sections == ["Política de Teletrabalho", "1. Âmbito", "2. Prazos"]


def test_offsets_reproduce_chunk_text_exactly_for_markdown() -> None:
    pages = [PageText(None, MD_SAMPLE)]
    for draft in chunk_pages(pages, size=120, overlap=30):
        assert pages[0].text[draft.start_offset : draft.end_offset] == draft.text


def test_offsets_reproduce_chunk_text_exactly_for_pdf_pages() -> None:
    data = make_text_pdf(
        [
            ["1. Objeto", "A política regula o teletrabalho dos colaboradores."],
            ["Continuação da secção 1 na página dois.", "Mais uma frase de apoio."],
            ["2. Prazos", "O pedido tem 15 dias de antecedência."],
        ]
    )
    pages = extract_pages(FileKind.PDF, data)
    drafts = chunk_pages(pages, size=200, overlap=40)

    assert drafts, "o PDF de teste tem de produzir chunks"
    for draft in drafts:
        page_text = pages[draft.page - 1].text  # type: ignore[operator]
        assert page_text[draft.start_offset : draft.end_offset] == draft.text


@pytest.mark.parametrize(("size", "overlap"), [(50, 0), (120, 30), (400, 80), (1000, 150)])
def test_invariants_hold_for_several_configurations(size: int, overlap: int) -> None:
    for page in (PageText(None, _long_section()), PageText(None, MD_SAMPLE)):
        drafts = chunk_pages([page], size=size, overlap=overlap)

        assert drafts
        for draft in drafts:
            assert 0 < len(draft.text) <= size
            assert draft.text == draft.text.strip()
            assert page.text[draft.start_offset : draft.end_offset] == draft.text
        assert [d.ordinal for d in drafts] == list(range(len(drafts)))


def test_long_section_is_split_keeping_its_title_and_overlap() -> None:
    pages = [PageText(None, _long_section())]
    drafts = chunk_pages(pages, size=500, overlap=80)

    assert len(drafts) > 2
    assert {d.section for d in drafts} == {"Secção longa"}
    for previous, current in zip(drafts, drafts[1:], strict=False):
        assert current.start_offset < previous.end_offset, "deve haver sobreposição"


def test_chunks_never_cross_page_boundaries() -> None:
    pages = [
        PageText(1, "1. Objeto\n\nTexto da página um."),
        PageText(2, "Texto da página dois sem título."),
    ]
    drafts = chunk_pages(pages, size=1000, overlap=100)

    assert [d.page for d in drafts] == [1, 2]
    assert drafts[1].section == "1. Objeto", "a secção transporta-se para a página seguinte"


def test_empty_or_whitespace_pages_produce_no_chunks() -> None:
    assert chunk_pages([PageText(None, "")], size=100, overlap=10) == []
    assert chunk_pages([PageText(1, "\n\n   \n")], size=100, overlap=10) == []


def test_invalid_parameters_are_rejected() -> None:
    with pytest.raises(ValueError):
        chunk_pages([PageText(None, "x")], size=10, overlap=10)


def test_chunk_draft_is_immutable() -> None:
    draft = ChunkDraft(0, None, None, 0, 1, "x")
    with pytest.raises(AttributeError):
        draft.text = "y"  # type: ignore[misc]
