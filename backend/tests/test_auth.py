"""Grupo 2 (2.1): JWT demo, 401 para token ausente, inválido ou expirado, e rota só em demo."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
from fastapi.testclient import TestClient

from app.auth.principal import Principal
from app.auth.tokens import ALGORITHM, create_access_token
from app.config import Settings
from tests.conftest import TEST_JWT_SECRET, auth_headers, make_settings

ANA = Principal(
    sub="ana@vm", tenant_id="vm-advogados", groups=frozenset({"laboral"}), role="member"
)


def test_demo_login_issues_token_with_expected_claims(client: TestClient) -> None:
    response = client.post("/auth/demo-login", json={"email": "ana@vm"})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 3600
    assert body["user"] == {
        "sub": "ana@vm",
        "tenant_id": "vm-advogados",
        "groups": ["laboral"],
        "role": "member",
    }
    claims = jwt.decode(body["access_token"], TEST_JWT_SECRET, algorithms=[ALGORITHM])
    assert set(claims) >= {"sub", "tenant_id", "groups", "role", "exp"}
    assert claims["groups"] == ["laboral"]


def test_demo_login_accepts_case_and_spaces(client: TestClient) -> None:
    response = client.post("/auth/demo-login", json={"email": "  ADMIN@VM "})
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "admin"


def test_demo_login_unknown_user_is_rejected(client: TestClient) -> None:
    response = client.post("/auth/demo-login", json={"email": "intruso@fora"})
    assert response.status_code == 401
    assert response.json()["error"] == "unknown_user"


def test_demo_login_rejects_invalid_body(client: TestClient) -> None:
    response = client.post("/auth/demo-login", json={"email": "x"})
    assert response.status_code == 422


def test_demo_login_route_does_not_exist_outside_demo_mode(tmp_path: Path) -> None:
    from app.main import create_app

    settings = make_settings(tmp_path, demo_mode=False, llm_api_key="sk-teste-local")
    with TestClient(create_app(settings)) as client:
        response = client.post("/auth/demo-login", json={"email": "ana@vm"})
    assert response.status_code == 404


def test_request_without_token_gets_401(client: TestClient) -> None:
    response = client.get("/documents")
    assert response.status_code == 401
    assert response.json()["error"] == "missing_token"


def test_request_with_garbage_token_gets_401(client: TestClient) -> None:
    response = client.get("/documents", headers={"Authorization": "Bearer nao-e-um-jwt"})
    assert response.status_code == 401
    assert response.json()["error"] == "invalid_token"


def test_token_signed_with_other_secret_gets_401(client: TestClient, settings: Settings) -> None:
    other = make_settings(settings.data_dir.parent, jwt_secret="outro-segredo-" + "x" * 30)
    token, _ = create_access_token(ANA, other)
    response = client.get("/documents", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"] == "invalid_token"


def test_expired_token_gets_401_token_expired(client: TestClient, settings: Settings) -> None:
    two_hours_ago = datetime.now(UTC) - timedelta(hours=2)
    token, _ = create_access_token(ANA, settings, now=two_hours_ago)
    response = client.get("/documents", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"] == "token_expired"


def test_valid_token_is_accepted(client: TestClient) -> None:
    headers = auth_headers(client, "ana@vm")
    response = client.get("/documents", headers=headers)
    assert response.status_code == 200


def test_token_with_malformed_claims_is_rejected(client: TestClient) -> None:
    payload = {
        "sub": "x@vm",
        "tenant_id": "vm-advogados",
        "groups": "laboral",  # deve ser lista
        "role": "member",
        "exp": int((datetime.now(UTC) + timedelta(minutes=5)).timestamp()),
    }
    token = jwt.encode(payload, TEST_JWT_SECRET, algorithm=ALGORITHM)
    response = client.get("/documents", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"] == "invalid_token"
