"""Emissão e validação de JWT HS256 (PyJWT). Os claims são sub, tenant_id, groups, role, exp."""

from datetime import UTC, datetime, timedelta

import jwt

from app.auth.principal import VALID_ROLES, Principal
from app.config import Settings

ALGORITHM = "HS256"


class InvalidTokenError(Exception):
    pass


class ExpiredTokenError(Exception):
    pass


def create_access_token(
    principal: Principal, settings: Settings, now: datetime | None = None
) -> tuple[str, int]:
    """Devolve (token, segundos de validade)."""
    issued_at = now or datetime.now(UTC)
    ttl = timedelta(minutes=settings.jwt_ttl_minutes)
    expires_at = issued_at + ttl
    payload = {
        "sub": principal.sub,
        "tenant_id": principal.tenant_id,
        "groups": sorted(principal.groups),
        "role": principal.role,
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, _secret(settings), algorithm=ALGORITHM)
    return token, int(ttl.total_seconds())


def decode_access_token(token: str, settings: Settings) -> Principal:
    try:
        claims = jwt.decode(
            token,
            _secret(settings),
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise ExpiredTokenError from exc
    except jwt.InvalidTokenError as exc:
        raise InvalidTokenError from exc
    return _principal_from_claims(claims)


def _secret(settings: Settings) -> str:
    if settings.jwt_secret is None:
        raise RuntimeError("JWT_SECRET não configurado")
    return settings.jwt_secret.get_secret_value()


def _principal_from_claims(claims: object) -> Principal:
    """Valida a forma dos claims: um token bem assinado mas mal formado é recusado."""
    if not isinstance(claims, dict):
        raise InvalidTokenError
    sub = claims.get("sub")
    tenant_id = claims.get("tenant_id")
    groups = claims.get("groups")
    role = claims.get("role")
    if not isinstance(sub, str) or not sub:
        raise InvalidTokenError
    if not isinstance(tenant_id, str) or not tenant_id:
        raise InvalidTokenError
    if not isinstance(groups, list) or not all(isinstance(g, str) for g in groups):
        raise InvalidTokenError
    if not isinstance(role, str) or role not in VALID_ROLES:
        raise InvalidTokenError
    return Principal(
        sub=sub,
        tenant_id=tenant_id,
        groups=frozenset(groups),
        role="admin" if role == "admin" else "member",
    )
