"""Fixtures partilhadas. Os testes passam sempre Settings explícitos (nunca lêem o ambiente)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import DEFAULT_MAX_UPLOAD_BYTES, Settings
from app.main import create_app
from tests.fake_llm_server import scripted_llm  # noqa: F401  (fixture partilhada)

TEST_JWT_SECRET = "segredo-de-teste-com-mais-de-trinta-e-dois-caracteres"


def make_settings(tmp_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "demo_mode": True,
        "jwt_secret": TEST_JWT_SECRET,
        "data_dir": tmp_path / "runtime",
        "chunk_size": 1000,
        "chunk_overlap": 150,
        "max_upload_bytes": DEFAULT_MAX_UPLOAD_BYTES,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def client(settings: Settings) -> TestClient:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def auth_headers(client: TestClient, email: str) -> dict[str, str]:
    response = client.post("/auth/demo-login", json={"email": email})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
