"""Grupo 1: configuração (DEMO_MODE, segredos, limites) e GET /health."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from tests.conftest import TEST_JWT_SECRET, make_settings


def test_real_mode_without_llm_key_refuses_to_start(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="LLM_API_KEY"):
        make_settings(tmp_path, demo_mode=False, llm_api_key=None)


def test_real_mode_with_blank_llm_key_refuses_to_start(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="LLM_API_KEY"):
        make_settings(tmp_path, demo_mode=False, llm_api_key="   ")


def test_create_app_fails_at_startup_without_llm_key_in_real_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Arranque real (Settings lidos do ambiente): sem LLM_API_KEY a app não chega a existir."""
    from app.config import get_settings
    from app.main import create_app

    monkeypatch.chdir(tmp_path)  # evita ler um .env local
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "runtime"))
    get_settings.cache_clear()
    try:
        with pytest.raises(ValidationError, match="LLM_API_KEY"):
            create_app()
    finally:
        get_settings.cache_clear()


def test_real_mode_with_llm_key_and_secret_starts(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, demo_mode=False, llm_api_key="sk-teste-local")
    assert settings.llm_provider == "openai-compatible"


def test_demo_mode_without_any_key_starts_with_mock_provider(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, demo_mode=True, data_dir=tmp_path)
    assert settings.llm_provider == "mock"
    assert settings.jwt_secret is not None
    assert len(settings.jwt_secret.get_secret_value()) >= 32


def test_real_mode_requires_jwt_secret(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(_env_file=None, demo_mode=False, llm_api_key="sk-x", data_dir=tmp_path)


def test_short_jwt_secret_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="32 caracteres"):
        make_settings(tmp_path, jwt_secret="curto")


def test_overlap_must_be_smaller_than_chunk_size(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="CHUNK_OVERLAP"):
        make_settings(tmp_path, chunk_size=100, chunk_overlap=100)


def test_secret_is_not_shown_in_repr(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    assert TEST_JWT_SECRET not in repr(settings)


def test_health_answers_without_authentication(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["demo_mode"] is True
    assert body["llm_provider"] == "mock"
    assert body["embedding_backend"] == "hash-fallback"
    assert body["reranker_status"] == "unavailable"
    assert body["components"]["database"] == "ok"
    assert body["components"]["dense_index"] == "ok"
    assert body["components"]["embeddings"] == "hash-fallback"
    assert body["components"]["llm_provider"] == "mock"
    assert "LLM_API_KEY" not in response.text
