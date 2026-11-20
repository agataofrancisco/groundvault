"""Validação de uploads: extensão E assinatura do conteúdo, tamanho e grupos ACL.

Funções puras e defensivas: recebem `object` vindo do formulário e nunca chamam métodos
de string sobre valores não verificados.
"""

import re
import unicodedata
from enum import StrEnum
from pathlib import PurePath

from app.errors import IngestionError

PDF_SIGNATURE = b"%PDF-"
MAX_ACL_GROUPS = 20
MAX_LOGICAL_ID_LENGTH = 80
_GROUP_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
_ACCEPTED_LABEL = ".pdf (com texto extraível), .txt, .md"


class FileKind(StrEnum):
    PDF = "pdf"
    TXT = "txt"
    MD = "md"


MIME_BY_KIND: dict[FileKind, str] = {
    FileKind.PDF: "application/pdf",
    FileKind.TXT: "text/plain",
    FileKind.MD: "text/markdown",
}

_KIND_BY_SUFFIX: dict[str, FileKind] = {
    ".pdf": FileKind.PDF,
    ".txt": FileKind.TXT,
    ".md": FileKind.MD,
}


def kind_from_filename(filename: object) -> FileKind:
    name = filename if isinstance(filename, str) else ""
    suffix = PurePath(name).suffix.lower()
    kind = _KIND_BY_SUFFIX.get(suffix)
    if kind is None:
        raise IngestionError(
            f"Tipo de ficheiro não suportado. Formatos aceites: {_ACCEPTED_LABEL}.",
            code="unsupported_media_type",
            status_code=415,
        )
    return kind


def check_size(size: int, max_bytes: int) -> None:
    if size > max_bytes:
        raise IngestionError(
            f"O ficheiro excede o tamanho máximo de {max_bytes} bytes.",
            code="file_too_large",
            status_code=413,
        )


def check_signature(kind: FileKind, data: bytes) -> None:
    """Confirma que o conteúdo corresponde à extensão (um .exe renomeado para .txt falha aqui)."""
    if _matches_signature(kind, data):
        return
    raise IngestionError(
        f"O conteúdo do ficheiro não corresponde ao formato {kind.value}.",
        code="unsupported_media_type",
        status_code=415,
    )


def _matches_signature(kind: FileKind, data: bytes) -> bool:
    if kind is FileKind.PDF:
        return data.startswith(PDF_SIGNATURE)
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def parse_acl_groups(raw: object) -> tuple[str, ...]:
    """Lê a lista separada por vírgulas enviada no formulário, ex.: 'laboral, fiscal'."""
    text = raw if isinstance(raw, str) else ""
    items = [part.strip().lower() for part in text.split(",")]
    groups = tuple(dict.fromkeys(item for item in items if item))
    if not groups:
        raise IngestionError(
            "Indique pelo menos um grupo em acl_groups.",
            code="invalid_acl_groups",
            status_code=422,
        )
    if len(groups) > MAX_ACL_GROUPS or not all(_GROUP_PATTERN.match(g) for g in groups):
        raise IngestionError(
            "Grupos inválidos: use até 20 nomes com letras, dígitos, '-' ou '_'.",
            code="invalid_acl_groups",
            status_code=422,
        )
    return groups


def slugify(value: object) -> str:
    """Identificador estável para `logical_id`: ASCII minúsculo, separado por hífenes."""
    text = value if isinstance(value, str) else ""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = decomposed.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_only.lower()).strip("-")
    slug = slug[:MAX_LOGICAL_ID_LENGTH].rstrip("-")
    return slug or "documento"
