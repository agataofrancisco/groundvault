"""Validador do golden set (eval/golden.jsonl).

Para cada linha:
- valida o schema (Pydantic, campos extra proibidos);
- valida as regras da categoria (ex.: `missing` não tem chaves; `multi_hop` tem pelo menos 2);
- confirma que o utilizador existe no modo demo;
- confirma que cada chave existe no corpus, calculada com o mesmo chunker da ingestão;
- confirma que as chaves relevantes são legíveis pelo utilizador e que as proibidas não são;
- confirma que uma chave só presente em versões superseded exige include_superseded=true.

Falha com o número exacto da linha. Uso:
    .venv/Scripts/python eval/validate_golden.py [--golden eval/golden.jsonl]
        [--manifest data/demo/corpus.yaml]
"""

import argparse
import json
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.auth.policy import DocumentAcl, can_read_document  # noqa: E402
from app.auth.principal import Principal  # noqa: E402
from app.auth.users import find_demo_user  # noqa: E402
from app.config import Settings  # noqa: E402
from app.errors import AppError  # noqa: E402
from app.ingestion.corpus import CorpusError, CorpusSection, compute_sections, load_manifest  # noqa: E402
from app.store.models import DOCUMENT_STATUS_SUPERSEDED  # noqa: E402

Category = Literal["exact", "multi_hop", "missing", "ambiguous", "old_version", "unauthorized"]
Behavior = Literal["answer", "abstain"]

DEFAULT_GOLDEN = ROOT / "eval" / "golden.jsonl"
DEFAULT_MANIFEST = ROOT / "data" / "demo" / "corpus.yaml"

# categoria -> (comportamento esperado, mínimo de chaves relevantes, máximo, mínimo de proibidas)
_RULES: dict[str, tuple[str, int, int, int]] = {
    "exact": ("answer", 1, 10, 0),
    "ambiguous": ("answer", 1, 10, 0),
    "old_version": ("answer", 1, 10, 0),
    "multi_hop": ("answer", 2, 10, 0),
    "missing": ("abstain", 0, 0, 0),
    "unauthorized": ("abstain", 0, 0, 1),
}


class GoldenItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, Field(min_length=1, max_length=40)]
    user: Annotated[str, Field(min_length=3, max_length=254)]
    question: Annotated[str, Field(min_length=5, max_length=500)]
    category: Category
    relevant_chunk_keys: list[str] = Field(default_factory=list)
    forbidden_chunk_keys: list[str] = Field(default_factory=list)
    expected_behavior: Behavior
    include_superseded: bool = False


@dataclass(frozen=True)
class GoldenError:
    line: int
    message: str

    def __str__(self) -> str:
        return f"linha {self.line}: {self.message}"


def validate_lines(
    lines: Iterable[str], sections: Sequence[CorpusSection]
) -> tuple[list[GoldenItem], list[GoldenError]]:
    index: dict[str, list[CorpusSection]] = {}
    for section in sections:
        index.setdefault(section.key, []).append(section)

    items: list[GoldenItem] = []
    errors: list[GoldenError] = []
    seen_ids: set[str] = set()
    for line_no, raw in enumerate(lines, start=1):
        text = raw.strip()
        if not text:
            continue
        item, line_errors = _validate_line(line_no, text, index, seen_ids)
        errors.extend(line_errors)
        if item is not None and not line_errors:
            items.append(item)
            seen_ids.add(item.id)
    return items, errors


def _validate_line(
    line_no: int, text: str, index: dict[str, list[CorpusSection]], seen_ids: set[str]
) -> tuple[GoldenItem | None, list[GoldenError]]:
    try:
        payload = json.loads(text)
    except ValueError:
        return None, [GoldenError(line_no, "JSON inválido")]
    try:
        item = GoldenItem.model_validate(payload)
    except ValidationError as exc:
        first = exc.errors()[0]
        location = ".".join(str(part) for part in first["loc"]) or "linha"
        return None, [GoldenError(line_no, f"schema: '{location}' {first['msg']}")]

    errors: list[GoldenError] = []
    if item.id in seen_ids:
        errors.append(GoldenError(line_no, f"id duplicado '{item.id}'"))

    principal = find_demo_user(item.user)
    if principal is None:
        errors.append(GoldenError(line_no, f"utilizador '{item.user}' não existe no modo demo"))

    errors.extend(_check_category(line_no, item))
    for key in item.relevant_chunk_keys:
        errors.extend(_check_key(line_no, item, key, index, principal, must_read=True))
    for key in item.forbidden_chunk_keys:
        errors.extend(_check_key(line_no, item, key, index, principal, must_read=False))
    return (None if errors else item), errors


def _check_category(line_no: int, item: GoldenItem) -> list[GoldenError]:
    behavior, min_relevant, max_relevant, min_forbidden = _RULES[item.category]
    errors: list[GoldenError] = []
    if item.expected_behavior != behavior:
        errors.append(
            GoldenError(
                line_no, f"categoria '{item.category}' exige expected_behavior='{behavior}'"
            )
        )
    relevant = len(item.relevant_chunk_keys)
    if not min_relevant <= relevant <= max_relevant or (min_relevant == 0 and relevant != 0):
        errors.append(
            GoldenError(
                line_no,
                f"categoria '{item.category}' exige {min_relevant} a {max_relevant} "
                f"relevant_chunk_keys (tem {relevant})",
            )
        )
    if len(item.forbidden_chunk_keys) < min_forbidden or (
        min_forbidden == 0 and item.forbidden_chunk_keys
    ):
        errors.append(
            GoldenError(
                line_no,
                f"categoria '{item.category}' exige forbidden_chunk_keys "
                f"{'>= 1' if min_forbidden else 'vazio'}",
            )
        )
    return errors


def _check_key(
    line_no: int,
    item: GoldenItem,
    key: str,
    index: dict[str, list[CorpusSection]],
    principal: Principal | None,
    *,
    must_read: bool,
) -> list[GoldenError]:
    matches = index.get(key)
    if not matches:
        return [GoldenError(line_no, f"a chave '{key}' não existe no corpus")]
    if principal is None:
        return []
    readable = any(_readable(principal, match) for match in matches)
    if must_read and not readable:
        return [GoldenError(line_no, f"a chave '{key}' não é legível por '{item.user}'")]
    if not must_read and readable:
        return [
            GoldenError(
                line_no,
                f"a chave proibida '{key}' é legível por '{item.user}'; "
                "a linha não pode ser 'unauthorized'",
            )
        ]
    if must_read and not item.include_superseded:
        if all(match.status == DOCUMENT_STATUS_SUPERSEDED for match in matches):
            return [
                GoldenError(
                    line_no,
                    f"a chave '{key}' só existe em versões superseded; use include_superseded=true",
                )
            ]
    return []


def _readable(principal: Principal, section: CorpusSection) -> bool:
    entry = section.entry
    acl = DocumentAcl(tenant_id=entry.tenant_id, acl_groups=frozenset(entry.acl_groups))
    return can_read_document(principal, acl)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Valida o golden set contra o corpus demo.")
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args(argv)

    try:
        entries = load_manifest(args.manifest)
        sections = compute_sections(
            entries, args.manifest.parent, Settings(_env_file=None, demo_mode=True)
        )
    except (CorpusError, AppError, OSError) as exc:
        print(f"ERRO no corpus: {exc}", file=sys.stderr)
        return 2

    lines = args.golden.read_text(encoding="utf-8").splitlines()
    items, errors = validate_lines(lines, sections)
    for error in errors:
        print(f"ERRO {error}")
    if errors:
        print(f"FALHOU: {len(errors)} erro(s) em {args.golden.name}.")
        return 1
    print(f"OK: {len(items)} perguntas validadas em {args.golden.name}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
