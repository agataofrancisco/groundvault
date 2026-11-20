"""Utilizadores sintéticos do modo demo (tenants fictícios do corpus)."""

from app.auth.principal import Principal

VM = "vm-advogados"
NORTE = "norte-compliance"

DEMO_USERS: dict[str, Principal] = {
    "ana@vm": Principal(sub="ana@vm", tenant_id=VM, groups=frozenset({"laboral"}), role="member"),
    "rui@vm": Principal(sub="rui@vm", tenant_id=VM, groups=frozenset({"fiscal"}), role="member"),
    "admin@vm": Principal(
        sub="admin@vm",
        tenant_id=VM,
        groups=frozenset({"laboral", "fiscal", "societario", "compliance"}),
        role="admin",
    ),
    "ines@norte": Principal(
        sub="ines@norte", tenant_id=NORTE, groups=frozenset({"compliance"}), role="member"
    ),
    "admin@norte": Principal(
        sub="admin@norte", tenant_id=NORTE, groups=frozenset({"compliance"}), role="admin"
    ),
}


def find_demo_user(email: str) -> Principal | None:
    key = email.strip().lower()
    return DEMO_USERS.get(key)
