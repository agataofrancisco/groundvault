"""Dependência `get_current_user`: única ligação entre HTTP e a identidade.

Trocar o mecanismo de autenticação (ex.: OIDC) implica alterar só este módulo e `tokens.py`.
"""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import SettingsDep
from app.auth.policy import is_admin
from app.auth.principal import Principal
from app.auth.tokens import ExpiredTokenError, InvalidTokenError, decode_access_token
from app.errors import AuthenticationError, ForbiddenError

_bearer = HTTPBearer(auto_error=False)
BearerDep = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


def get_current_user(settings: SettingsDep, credentials: BearerDep) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("É necessário um token Bearer.", code="missing_token")
    try:
        return decode_access_token(credentials.credentials, settings)
    except ExpiredTokenError as exc:
        raise AuthenticationError("O token expirou.", code="token_expired") from exc
    except InvalidTokenError as exc:
        raise AuthenticationError("Token inválido.", code="invalid_token") from exc


CurrentUserDep = Annotated[Principal, Depends(get_current_user)]


def require_admin(principal: Principal) -> Principal:
    if not is_admin(principal):
        raise ForbiddenError("Esta operação exige papel de administrador.", code="admin_required")
    return principal
