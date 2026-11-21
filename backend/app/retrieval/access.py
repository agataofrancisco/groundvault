"""Revalidação pós-consulta contra o SQLite (defesa em profundidade).

Mesmo que o filtro do Chroma ou a cache BM25 falhem, nenhum chunk chega ao modelo sem
passar por `can_read_document` (mesmo tenant e grupo em comum) e, se necessário, pelo estado.
"""

from collections.abc import Sequence
from sqlite3 import Connection

from app.auth.policy import DocumentAcl, can_read_document
from app.auth.principal import Principal
from app.store.models import DOCUMENT_STATUS_INDEXED
from app.store.repository import get_chunk_details


def allowed_chunk_ids(
    conn: Connection,
    principal: Principal,
    chunk_ids: Sequence[str],
    *,
    include_superseded: bool,
) -> set[str]:
    allowed: set[str] = set()
    for chunk_id, detail in get_chunk_details(conn, chunk_ids).items():
        if not include_superseded and detail.status != DOCUMENT_STATUS_INDEXED:
            continue
        acl = DocumentAcl(tenant_id=detail.tenant_id, acl_groups=frozenset(detail.acl_groups))
        if can_read_document(principal, acl):
            allowed.add(chunk_id)
    return allowed
