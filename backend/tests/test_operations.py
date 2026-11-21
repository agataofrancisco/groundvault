"""Grupo 7: logs JSON sem conteúdo sensível, request_id, /metrics (admin) e /health completo."""

import io
import json
import logging
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.operations.logging import APP_LOGGER_NAME, JsonFormatter, redact_fields, redact_text
from tests.conftest import auth_headers
from tests.test_answering_api import _seed_small_corpus

QUESTION_MARKER = "PERGUNTA-SECRETA-4711"


@pytest.fixture
def ops_client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        _seed_small_corpus(test_client, settings)
        yield test_client


@pytest.fixture
def captured_logs() -> Iterator[io.StringIO]:
    """Liga o formatador JSON real ao logger da aplicação e guarda a saída."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger(APP_LOGGER_NAME)
    logger.addHandler(handler)
    try:
        yield stream
    finally:
        logger.removeHandler(handler)


def _events(stream: io.StringIO) -> list[dict[str, object]]:
    lines = [line for line in stream.getvalue().splitlines() if line.strip()]
    return [json.loads(line) for line in lines]


def test_ask_logs_have_request_id_and_never_the_question(
    ops_client: TestClient, captured_logs: io.StringIO
) -> None:
    response = ops_client.post(
        "/ask",
        json={"query": f"Quantos dias de teletrabalho {QUESTION_MARKER}?"},
        headers=auth_headers(ops_client, "ana@vm"),
    )
    assert response.status_code == 200
    raw_logs = captured_logs.getvalue()
    assert QUESTION_MARKER not in raw_logs
    assert QUESTION_MARKER not in response.headers.get("x-request-id", "")

    events = _events(captured_logs)
    ask_event = next(event for event in events if event["event"] == "ask_completed")
    assert ask_event["request_id"] == response.headers["x-request-id"]
    assert ask_event["tenant_id"] == "vm-advogados"
    assert "latency_ms" in ask_event
    assert "retrieved_chunks" in ask_event
    assert "question" not in ask_event and "query" not in ask_event


def test_every_request_gets_a_request_id_and_valid_client_ids_are_kept(
    ops_client: TestClient,
) -> None:
    generated = ops_client.get("/health").headers["x-request-id"]
    assert uuid.UUID(generated).version == 4
    client_id = "0f8fad5b-d9cb-469f-a165-8c6cc8b9e9a1"
    kept = ops_client.get("/health", headers={"x-request-id": client_id})
    assert kept.headers["x-request-id"] == client_id
    replaced = ops_client.get("/health", headers={"x-request-id": "bad id\nwith newline"})
    assert replaced.headers["x-request-id"] != "bad id\nwith newline"


def test_redaction_removes_sensitive_fields_and_secret_shapes() -> None:
    safe = redact_fields(
        {
            "question": "texto da pergunta",
            "excerpt": "trecho do documento",
            "Authorization": "Bearer abc.def.ghi",
            "latency_ms": 12.5,
            "tenant_id": "vm-advogados",
        }
    )
    assert safe == {"latency_ms": 12.5, "tenant_id": "vm-advogados"}
    assert redact_text("chave sk-abcdef123456 e Bearer xyz.uvw") == "chave [redacted] e [redacted]"
    assert redact_text("eyJhbGciOi.eyJzdWIi.signature123") == "[redacted]"


def test_metrics_count_three_questions_exactly(ops_client: TestClient) -> None:
    for query in [
        "Quantos dias de teletrabalho por semana?",
        "Qual é a capital de França?",
        "Teletrabalho acordo escrito?",
    ]:
        assert (
            ops_client.post(
                "/ask", json={"query": query}, headers=auth_headers(ops_client, "ana@vm")
            ).status_code
            == 200
        )
    text = ops_client.get("/metrics", headers=auth_headers(ops_client, "admin@vm")).text
    assert "\nask_requests_total 3\n" in text
    assert "# TYPE ask_stage_duration_seconds histogram" in text
    assert 'ask_stage_duration_seconds_count{stage="retrieval"} 3' in text
    assert (
        'ask_answers_total{status="answered"}' in text
        or 'ask_answers_total{status="insufficient_evidence"}' in text
    )


def test_metrics_are_admin_only(ops_client: TestClient) -> None:
    assert ops_client.get("/metrics").status_code == 401
    assert ops_client.get("/metrics", headers=auth_headers(ops_client, "ana@vm")).status_code == 403


def test_metrics_never_contain_question_text(ops_client: TestClient) -> None:
    ops_client.post(
        "/ask",
        json={"query": f"Teletrabalho {QUESTION_MARKER}"},
        headers=auth_headers(ops_client, "ana@vm"),
    )
    text = ops_client.get("/metrics", headers=auth_headers(ops_client, "admin@vm")).text
    assert QUESTION_MARKER not in text


def test_health_reports_degraded_with_503_when_the_dense_index_is_down(
    ops_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ops_client.app.state.retrieval.dense, "ping", lambda: False)
    response = ops_client.get("/health")
    assert response.status_code == 503
    assert response.json()["status"] == "degraded"
    assert response.json()["components"]["dense_index"] == "error"
