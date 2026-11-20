"""POST /auth/demo-login: registada só com DEMO_MODE=true (fora disso a rota não existe)."""

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import SettingsDep
from app.auth.principal import Principal
from app.auth.tokens import create_access_token
from app.auth.users import find_demo_user
from app.errors import AuthenticationError

router = APIRouter(prefix="/auth", tags=["auth"])


class DemoLoginIn(BaseModel):
    email: Annotated[str, Field(min_length=3, max_length=254)]


class PrincipalOut(BaseModel):
    sub: str
    tenant_id: str
    groups: list[str]
    role: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: PrincipalOut


@router.post("/demo-login", response_model=TokenOut)
def demo_login(body: DemoLoginIn, settings: SettingsDep) -> TokenOut:
    principal = find_demo_user(body.email)
    if principal is None:
        raise AuthenticationError("Utilizador de demonstração desconhecido.", code="unknown_user")
    token, expires_in = create_access_token(principal, settings)
    return TokenOut(access_token=token, expires_in=expires_in, user=_out(principal))


def _out(principal: Principal) -> PrincipalOut:
    return PrincipalOut(
        sub=principal.sub,
        tenant_id=principal.tenant_id,
        groups=sorted(principal.groups),
        role=principal.role,
    )
