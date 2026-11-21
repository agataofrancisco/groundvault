"""Manifesto do corpus demo e chaves estáveis das secções.

Chave de secção: `<logical_id>#<slug da secção>` (ex.: `politica-teletrabalho#1-ambito`).
As chaves são calculadas com o mesmo chunker da ingestão, por isso o golden set e o validador
não dependem de ids aleatórios. Versões do mesmo `logical_id` partilham chaves quando o título
da secção é igual: as perguntas sobre versões usam secções com títulos diferentes.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.config import Settings
from app.ingestion.chunking import chunk_pages
from app.ingestion.extraction import extract_pages
from app.ingestion.validation import kind_from_filename, slugify
from app.store.models import DOCUMENT_STATUS_INDEXED, DOCUMENT_STATUS_SUPERSEDED

SEM_SECCAO = "sem-seccao"
_GROUP_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,39}$"
_LOGICAL_ID_PATTERN = r"^[a-z0-9][a-z0-9-]{0,79}$"


class CorpusError(ValueError):
    """Manifesto ou corpus inválido. A mensagem é para humanos."""


class CorpusEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: Annotated[str, Field(min_length=1, max_length=200)]
    file: Annotated[str, Field(min_length=1, max_length=260)]
    tenant_id: Annotated[str, Field(min_length=1, max_length=80)]
    acl_groups: Annotated[
        list[Annotated[str, Field(pattern=_GROUP_PATTERN)]], Field(min_length=1, max_length=20)
    ]
    logical_id: Annotated[str, Field(pattern=_LOGICAL_ID_PATTERN)]
    version: Annotated[int, Field(ge=1)]


class CorpusManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    documents: list[CorpusEntry] = Field(min_length=1)


@dataclass(frozen=True)
class CorpusSection:
    key: str
    entry: CorpusEntry
    status: str  # indexed (versão actual) ou superseded


def load_manifest(path: Path) -> list[CorpusEntry]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise CorpusError(f"Não foi possível ler o manifesto {path}.") from exc
    try:
        manifest = CorpusManifest.model_validate(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        location = ".".join(str(part) for part in first["loc"])
        raise CorpusError(f"Manifesto inválido em '{location}': {first['msg']}") from exc
    entries = list(manifest.documents)
    _check_version_order(entries)
    return entries


def current_statuses(entries: Sequence[CorpusEntry]) -> list[str]:
    """A última entrada de cada (tenant, logical_id) é a actual; as anteriores são superseded."""
    last_index: dict[tuple[str, str], int] = {}
    for index, entry in enumerate(entries):
        last_index[(entry.tenant_id, entry.logical_id)] = index
    return [
        DOCUMENT_STATUS_INDEXED
        if last_index[(entry.tenant_id, entry.logical_id)] == index
        else DOCUMENT_STATUS_SUPERSEDED
        for index, entry in enumerate(entries)
    ]


def section_key(logical_id: str, section: str | None) -> str:
    slug = slugify(section) if isinstance(section, str) and section.strip() else ""
    return f"{logical_id}#{slug or SEM_SECCAO}"


def compute_sections(
    entries: Sequence[CorpusEntry], base_dir: Path, settings: Settings
) -> list[CorpusSection]:
    """Lê cada ficheiro, chunka-o como a ingestão faz e devolve uma linha por chave e versão."""
    sections: list[CorpusSection] = []
    for entry, status in zip(entries, current_statuses(entries), strict=True):
        data = (base_dir / entry.file).read_bytes()
        drafts = chunk_pages(
            extract_pages(kind_from_filename(entry.file), data),
            size=settings.chunk_size,
            overlap=settings.chunk_overlap,
        )
        keys = sorted({section_key(entry.logical_id, draft.section) for draft in drafts})
        sections.extend(CorpusSection(key=key, entry=entry, status=status) for key in keys)
    return sections


def _check_version_order(entries: Sequence[CorpusEntry]) -> None:
    expected: dict[tuple[str, str], int] = {}
    for entry in entries:
        identity = (entry.tenant_id, entry.logical_id)
        expected[identity] = expected.get(identity, 0) + 1
        if entry.version != expected[identity]:
            raise CorpusError(
                f"Versões fora de ordem para '{entry.logical_id}': esperada {expected[identity]}, "
                f"encontrada {entry.version}. Liste as versões por ordem, começando em 1."
            )
