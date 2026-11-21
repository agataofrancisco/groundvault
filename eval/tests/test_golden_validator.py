"""Grupo 4.2: validador do golden set. Linha exacta em erro, schema e regras de autorização."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from app.config import Settings
from app.ingestion.corpus import compute_sections, load_manifest
from validate_golden import DEFAULT_GOLDEN, DEFAULT_MANIFEST, main, validate_lines

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def sections():  # type: ignore[no-untyped-def]
    entries = load_manifest(DEFAULT_MANIFEST)
    return compute_sections(
        entries, DEFAULT_MANIFEST.parent, Settings(_env_file=None, demo_mode=True)
    )


@pytest.fixture(scope="module")
def golden_lines() -> list[str]:
    return [
        line for line in DEFAULT_GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def _with_change(line: str, **changes: object) -> str:
    payload = json.loads(line)
    payload.update(changes)
    return json.dumps(payload, ensure_ascii=False)


def _first_of(lines: list[str], category: str) -> Iterator[str]:
    return (line for line in lines if json.loads(line)["category"] == category)


def test_committed_golden_file_is_valid(sections, golden_lines) -> None:  # type: ignore[no-untyped-def]
    items, errors = validate_lines(golden_lines, sections)
    assert errors == []
    assert len(items) >= 60


def test_committed_golden_covers_all_six_categories(golden_lines) -> None:  # type: ignore[no-untyped-def]
    categories = {json.loads(line)["category"] for line in golden_lines}
    assert categories == {
        "exact",
        "multi_hop",
        "missing",
        "ambiguous",
        "old_version",
        "unauthorized",
    }


def test_wrong_key_is_reported_with_its_exact_line(sections, golden_lines) -> None:  # type: ignore[no-untyped-def]
    lines = golden_lines[:2]
    lines.append(
        _with_change(
            golden_lines[2], relevant_chunk_keys=["politica-teletrabalho#seccao-que-nao-existe"]
        )
    )
    _, errors = validate_lines(lines, sections)
    assert [error.line for error in errors] == [3]
    assert "seccao-que-nao-existe" in errors[0].message
    assert "não existe no corpus" in errors[0].message


def test_schema_error_names_the_line(sections, golden_lines) -> None:  # type: ignore[no-untyped-def]
    payload = json.loads(golden_lines[0])
    del payload["category"]
    _, errors = validate_lines([json.dumps(payload)], sections)
    assert [error.line for error in errors] == [1]
    assert "category" in errors[0].message


def test_invalid_json_is_reported(sections) -> None:  # type: ignore[no-untyped-def]
    _, errors = validate_lines(["{não é json"], sections)
    assert errors[0].line == 1
    assert "JSON" in errors[0].message


def test_extra_fields_are_rejected(sections, golden_lines) -> None:  # type: ignore[no-untyped-def]
    _, errors = validate_lines([_with_change(golden_lines[0], campo_inventado=1)], sections)
    assert errors and errors[0].line == 1


def test_unknown_user_is_rejected(sections, golden_lines) -> None:  # type: ignore[no-untyped-def]
    _, errors = validate_lines([_with_change(golden_lines[0], user="nobody@nowhere")], sections)
    assert any("não existe no modo demo" in error.message for error in errors)


def test_unauthorized_line_must_not_have_a_readable_forbidden_key(sections) -> None:  # type: ignore[no-untyped-def]
    line = json.dumps(
        {
            "id": "unauth-x",
            "user": "ana@vm",
            "question": "Quantos dias de férias há?",
            "category": "unauthorized",
            "relevant_chunk_keys": [],
            "forbidden_chunk_keys": ["regulamento-ferias#1-duracao"],  # ana PODE ler isto
            "expected_behavior": "abstain",
        }
    )
    _, errors = validate_lines([line], sections)
    assert errors and "é legível por 'ana@vm'" in errors[0].message


def test_relevant_key_must_be_readable_by_the_user(sections) -> None:  # type: ignore[no-untyped-def]
    line = json.dumps(
        {
            "id": "exact-x",
            "user": "rui@vm",
            "question": "Quantos dias de férias há?",
            "category": "exact",
            "relevant_chunk_keys": ["regulamento-ferias#1-duracao"],
            "expected_behavior": "answer",
        }
    )
    _, errors = validate_lines([line], sections)
    assert errors and "não é legível por 'rui@vm'" in errors[0].message


def test_missing_category_cannot_carry_keys(sections) -> None:  # type: ignore[no-untyped-def]
    line = json.dumps(
        {
            "id": "missing-x",
            "user": "ana@vm",
            "question": "Qual é a política de estacionamento?",
            "category": "missing",
            "relevant_chunk_keys": ["regulamento-ferias#1-duracao"],
            "expected_behavior": "abstain",
        }
    )
    _, errors = validate_lines([line], sections)
    assert errors and "exige 0 a 0" in errors[0].message


def test_superseded_only_key_requires_include_superseded(sections) -> None:  # type: ignore[no-untyped-def]
    line = json.dumps(
        {
            "id": "old-x",
            "user": "ana@vm",
            "question": "Quantos dias por semana eram permitidos?",
            "category": "old_version",
            "relevant_chunk_keys": ["politica-teletrabalho#2-dias-semanais-permitidos"],
            "expected_behavior": "answer",
            "include_superseded": False,
        }
    )
    _, errors = validate_lines([line], sections)
    assert errors and "include_superseded=true" in errors[0].message


def test_main_returns_nonzero_and_prints_line_for_bad_file(
    tmp_path: Path, golden_lines, capsys
) -> None:  # type: ignore[no-untyped-def]
    bad = tmp_path / "golden.jsonl"
    lines = golden_lines[:1] + [
        _with_change(golden_lines[1], forbidden_chunk_keys=[], relevant_chunk_keys=["nao#existe"])
    ]
    bad.write_text("\n".join(lines) + "\n", encoding="utf-8")
    code = main(["--golden", str(bad), "--manifest", str(DEFAULT_MANIFEST)])
    output = capsys.readouterr().out
    assert code == 1
    assert "linha 2" in output


def test_main_succeeds_on_committed_golden(capsys) -> None:  # type: ignore[no-untyped-def]
    assert main(["--golden", str(ROOT / "eval" / "golden.jsonl")]) == 0
    assert "OK:" in capsys.readouterr().out
