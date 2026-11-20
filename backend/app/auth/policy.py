"""Política de autorização como funções puras.

Regras (ver openspec/.../specs/access-control):
- Nenhuma operação atravessa tenants.
- Ler CONTEÚDO (chunks, respostas, citações) exige partilhar pelo menos um grupo com
  `acl_groups`. O papel admin NÃO dá acesso ao conteúdo: é esta regra que alimenta a
  pesquisa e o modelo, e um admin sem o grupo não pode receber o texto.
- GERIR (ver metadados na listagem, carregar, eliminar) exige papel `admin` no mesmo tenant.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.auth.principal import Principal


@dataclass(frozen=True)
class DocumentAcl:
    tenant_id: str
    acl_groups: frozenset[str]


def is_admin(principal: Principal) -> bool:
    return principal.role == "admin"


def same_tenant(principal: Principal, tenant_id: str) -> bool:
    return principal.tenant_id == tenant_id


def shares_group(principal: Principal, acl_groups: Iterable[str]) -> bool:
    return not principal.groups.isdisjoint(acl_groups)


def can_read_document(principal: Principal, document: DocumentAcl) -> bool:
    """Pode receber o conteúdo do documento (e portanto enviá-lo ao modelo)."""
    return same_tenant(principal, document.tenant_id) and shares_group(
        principal, document.acl_groups
    )


def can_manage_document(principal: Principal, document: DocumentAcl) -> bool:
    """Pode ver os metadados e eliminar o documento, sem com isso ler o conteúdo."""
    return same_tenant(principal, document.tenant_id) and is_admin(principal)


def can_list_document(principal: Principal, document: DocumentAcl) -> bool:
    return can_read_document(principal, document) or can_manage_document(principal, document)
