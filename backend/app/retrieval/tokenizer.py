"""Tokenizador partilhado pelos embeddings de fallback e pelo BM25.

Normaliza (sem acentos, minúsculas) e separa por sequências alfanuméricas ASCII.
Usar o mesmo tokenizador nos dois lados torna o comportamento explicável.
Funções puras e defensivas: um valor que não seja string devolve lista vazia.
"""

import re
import unicodedata

_TOKEN_PATTERN = re.compile(r"[a-z0-9]+")


def normalize_text(value: object) -> str:
    text = value if isinstance(value, str) else ""
    decomposed = unicodedata.normalize("NFKD", text)
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return without_marks.lower()


def tokenize(value: object) -> list[str]:
    return _TOKEN_PATTERN.findall(normalize_text(value))
