"""Utilitários de texto do pipeline de resposta: termos de conteúdo, frases e números.

Funções puras e defensivas: um valor que não seja string dá resultado vazio.
Reutilizam o tokenizador partilhado (`app.retrieval.tokenizer`) para que a normalização
seja a mesma em todo o pipeline.
"""

import re
from datetime import date
from fractions import Fraction

from app.retrieval.tokenizer import normalize_text, tokenize

_SENTENCE_PATTERN = re.compile(r"[^.!?…]+[.!?…]*")
_ISO_DATE_PATTERN = re.compile(r"(?<!\d)(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?!\d)")
_DMY_DATE_PATTERN = re.compile(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(?!\d)")
_MIXED_FRACTION_PATTERN = re.compile(
    r"(?<![\w/])([+-]?\d+)\s+(\d+)\s*/\s*(\d+)(\s?[%‰])?(?![\w/])"
)
_FRACTION_PATTERN = re.compile(r"(?<![\w/])([+-]?\d+)\s*/\s*(\d+)(\s?[%‰])?(?![\w/])")
_NUMBER_PATTERN = re.compile(r"(?<![\w/])([+-]?\d+(?:[.,]\d+)*)(\s?[%‰])?(?![\w/])")
_THOUSANDS_PATTERN = re.compile(r"\d{1,3}(?:\.\d{3})+")
_NEGATION_TOKENS = frozenset(
    {"nao", "nunca", "jamais", "sem", "not", "never", "without", "cannot", "neither"}
)
_NEGATIVE_NO_PATTERN = re.compile(
    r"\bthere\s+(?:is|are|was|were|has\s+been|have\s+been)\s+no\b|\bno\s+(?:one|longer)\b"
)
_NEGATED_CONTRACTION_PATTERN = re.compile(
    r"\b(?:isn|aren|wasn|weren|hasn|haven|hadn|doesn|don|didn|won|wouldn|shouldn|couldn|mustn|needn|can)['’]t\b"
)
_STOPWORDS = frozenset(
    """
    a ao aos as o os um uma uns umas de da das do dos e ou mas nem que se si
    em no nos na nas num numa nuns numas por para pelo pela pelos pelas com sem sob
    sobre entre ate apos perante desde contra como quando onde porque pois portanto
    ja ainda tambem muito mais menos qual quais quem cujo cuja cujos cujas isto isso
    este esta estes estas esse essa esses essas aquele aquela aqueles aquelas ele ela
    eles elas vos me te lhe lhes meu minha meus minhas teu tua seus suas nosso
    nossa nossos nossas ser estar ter haver sao fui foi fomos foram era eram sendo
    sido tem tinha tinham ha houve havia sim nao
    the an and or but if then than of to in on for with from by at into about over
    under is are was were be been being do does did have has had this that these
    those it its he she they them we you your yours our ours their theirs who whom
    which what when where why how can could may might must shall should will would
    yes very more most less some any all each every both few many much such
    too also just only own same so because while although through during before
    after above below between again further once here there am get gets got use uses
    used using
    """.split()
)


def content_terms(value: object) -> set[str]:
    """Termos de conteúdo: tokens com mais de um caracter que não são stopwords."""
    return {token for token in tokenize(value) if len(token) > 1 and token not in _STOPWORDS}


def has_negation(value: object) -> bool:
    """Detecta marcadores de negação sem os confundir com evidência afirmativa."""
    if not isinstance(value, str):
        return False
    normalized = normalize_text(value)
    return bool(set(tokenize(normalized)) & _NEGATION_TOKENS) or bool(
        _NEGATED_CONTRACTION_PATTERN.search(normalized)
    ) or bool(_NEGATIVE_NO_PATTERN.search(normalized))


def sentences(value: object) -> list[str]:
    """Segmentos de frase por linha, incluindo o segmento final sem pontuação."""
    text = value if isinstance(value, str) else ""
    found: list[str] = []
    for line in text.splitlines():
        for match in _SENTENCE_PATTERN.finditer(line):
            segment = match.group().strip()
            if segment:
                found.append(segment)
    return found


def numbers(value: object) -> set[str]:
    """Valores numéricos e datas atómicos, preservando sinal, percentagem e ordem da data.

    Datas europeias ambíguas, como `01/02/2025`, mantêm a ordem original. Datas DMY
    inequívocas e datas ISO válidas são normalizadas para a mesma forma ISO.
    """
    text = value if isinstance(value, str) else ""
    found: set[str] = set()
    occupied: list[tuple[int, int]] = []

    for match in _ISO_DATE_PATTERN.finditer(text):
        year, month, day = (int(part) for part in match.groups())
        token = _canonical_date(year, month, day)
        found.add(token or f"date:{match.group().replace('/', '-')}")
        occupied.append(match.span())

    for match in _DMY_DATE_PATTERN.finditer(text):
        if any(match.start() < end and match.end() > start for start, end in occupied):
            continue
        day, month, year = (int(part) for part in match.groups())
        # Só se converte quando a ordem DMY é inequívoca; 01/02/2025 conserva-se.
        token = (
            _canonical_date(year, month, day)
            if day > 12 and month <= 12
            else None
        )
        found.add(token or f"date:{day:02d}/{month:02d}/{year:04d}")
        occupied.append(match.span())

    for match in _MIXED_FRACTION_PATTERN.finditer(text):
        if any(match.start() < end and match.end() > start for start, end in occupied):
            continue
        whole_text, numerator_text, denominator_text = match.groups()[:3]
        whole = int(whole_text)
        numerator = int(numerator_text)
        denominator = int(denominator_text)
        unit = (match.group(4) or "").strip()
        if denominator == 0:
            found.add(f"fraction-invalid:{match.group().replace(' ', '')}")
            occupied.append(match.span())
            continue
        sign = -1 if whole_text.startswith("-") else 1
        fraction = Fraction(abs(whole) * denominator + numerator, denominator)
        found.add(f"fraction:{sign * fraction.numerator}/{fraction.denominator}{unit}")
        occupied.append(match.span())

    for match in _FRACTION_PATTERN.finditer(text):
        if any(match.start() < end and match.end() > start for start, end in occupied):
            continue
        numerator, denominator = (int(part) for part in match.groups()[:2])
        unit = (match.group(3) or "").strip()
        fraction = Fraction(numerator, denominator) if denominator else None
        found.add(
            f"fraction:{fraction.numerator}/{fraction.denominator}{unit}"
            if fraction is not None
            else f"fraction-invalid:{match.group().replace(' ', '')}"
        )
        occupied.append(match.span())

    for match in _NUMBER_PATTERN.finditer(text):
        if any(match.start() < end and match.end() > start for start, end in occupied):
            continue
        number, unit = match.groups()
        sign = number[0] if number.startswith(("+", "-")) else ""
        unsigned = number[1:] if sign else number
        found.add(f"number:{sign}{_canonical_number(unsigned)}{(unit or '').strip()}")
    return found


def _canonical_date(year: int, month: int, day: int) -> str | None:
    try:
        return f"date:{date(year, month, day).isoformat()}"
    except ValueError:
        return None


def _canonical_number(token: str) -> str:
    if _THOUSANDS_PATTERN.fullmatch(token):
        return token.replace(".", "")
    return token.replace(",", ".")
