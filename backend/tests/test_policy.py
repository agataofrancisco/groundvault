"""Grupo 2 (2.2): política de autorização como funções puras."""

from app.auth.policy import (
    DocumentAcl,
    can_list_document,
    can_manage_document,
    can_read_document,
    is_admin,
    shares_group,
)
from app.auth.principal import Principal


def _user(
    tenant: str = "vm-advogados", groups: set[str] | None = None, role: str = "member"
) -> Principal:
    return Principal(
        sub="u@x",
        tenant_id=tenant,
        groups=frozenset(groups or set()),
        role="admin" if role == "admin" else "member",
    )


def test_shared_group_allows_read() -> None:
    user = _user(groups={"laboral"})
    doc = DocumentAcl("vm-advogados", frozenset({"laboral", "fiscal"}))
    assert shares_group(user, doc.acl_groups)
    assert can_read_document(user, doc)


def test_disjoint_groups_deny_read_for_member() -> None:
    user = _user(groups={"laboral"})
    doc = DocumentAcl("vm-advogados", frozenset({"fiscal"}))
    assert not shares_group(user, doc.acl_groups)
    assert not can_read_document(user, doc)


def test_cross_tenant_denies_read_even_with_same_group() -> None:
    user = _user(tenant="norte-compliance", groups={"compliance"})
    doc = DocumentAcl("vm-advogados", frozenset({"compliance"}))
    assert not can_read_document(user, doc)


def test_cross_tenant_denies_read_even_for_admin() -> None:
    admin = _user(tenant="norte-compliance", groups={"compliance"}, role="admin")
    doc = DocumentAcl("vm-advogados", frozenset({"laboral"}))
    assert not can_read_document(admin, doc)


def test_admin_without_group_manages_but_cannot_read_content() -> None:
    admin = _user(groups={"compliance"}, role="admin")
    doc = DocumentAcl("vm-advogados", frozenset({"laboral"}))
    assert is_admin(admin)
    assert can_manage_document(admin, doc)
    assert can_list_document(admin, doc)
    assert not can_read_document(admin, doc)


def test_admin_with_group_reads_content() -> None:
    admin = _user(groups={"laboral"}, role="admin")
    doc = DocumentAcl("vm-advogados", frozenset({"laboral"}))
    assert can_read_document(admin, doc)


def test_admin_of_other_tenant_cannot_manage() -> None:
    admin = _user(tenant="norte-compliance", groups={"laboral"}, role="admin")
    doc = DocumentAcl("vm-advogados", frozenset({"laboral"}))
    assert not can_manage_document(admin, doc)
    assert not can_list_document(admin, doc)


def test_member_cannot_manage() -> None:
    member = _user(groups={"laboral"})
    doc = DocumentAcl("vm-advogados", frozenset({"laboral"}))
    assert not can_manage_document(member, doc)


def test_member_without_groups_reads_nothing() -> None:
    user = _user(groups=set())
    doc = DocumentAcl("vm-advogados", frozenset({"laboral"}))
    assert not can_read_document(user, doc)


def test_document_without_groups_is_readable_by_nobody_but_manageable_by_admin() -> None:
    member = _user(groups={"laboral"})
    admin = _user(groups={"laboral"}, role="admin")
    doc = DocumentAcl("vm-advogados", frozenset())
    assert not can_read_document(member, doc)
    assert not can_read_document(admin, doc)
    assert can_manage_document(admin, doc)
