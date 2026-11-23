"""Grupo 10.6: testes de regressão da revisão de segurança (ver docs/security-review.md)."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import make_settings


def test_api_docs_are_published_only_in_demo_mode(tmp_path: Path) -> None:
    with TestClient(create_app(make_settings(tmp_path))) as demo:
        assert demo.get("/openapi.json").status_code == 200
        assert demo.get("/docs").status_code == 200


def test_api_docs_and_demo_login_are_absent_outside_demo_mode(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, demo_mode=False, llm_api_key="sk-teste-local-0123456789")
    with TestClient(create_app(settings)) as real:
        assert real.get("/openapi.json").status_code == 404
        assert real.get("/docs").status_code == 404
        assert real.post("/auth/demo-login", json={"email": "ana@vm"}).status_code == 404
        assert real.get("/health").status_code == 200  # a sonda continua pública


def test_retrieval_logs_use_the_redacting_formatter() -> None:
    """Os módulos de recuperação têm de usar o logger da aplicação, não o raiz."""
    from app.retrieval import embeddings, reranking, search

    for module in (embeddings, reranking, search):
        assert module.logger.name.startswith("groundvault")
