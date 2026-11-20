"""Identidade do utilizador autenticado (tenant, grupos e papel)."""

from dataclasses import dataclass
from typing import Literal

Role = Literal["member", "admin"]
VALID_ROLES: frozenset[str] = frozenset({"member", "admin"})


@dataclass(frozen=True)
class Principal:
    sub: str
    tenant_id: str
    groups: frozenset[str]
    role: Role
