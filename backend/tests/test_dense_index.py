"""Grupo 5.2: índice Chroma real (directório temporário). Filtro, revalidação, versões e remoção."""

from pathlib import Path

from app.auth.principal import Principal
from app.retrieval.access import allowed_chunk_ids
from app.retrieval.container import Retrieval, build_retrieval
from app.retrieval.dense import build_where, collection_name_for_tenant
from app.retrieval.indexing import forget_document, index_ingested_document
from app.store.models import DOCUMENT_STATUS_SUPERSEDED
from tests.conftest import make_settings
from tests.retrieval_helpers import ingest_text, open_db

TENANT = "vm-advogados"
LABORAL = Principal(sub="ana@vm", tenant_id=TENANT, groups=frozenset({"laboral"}), role="member")
FISCAL = Principal(sub="rui@vm", tenant_id=TENANT, groups=frozenset({"fiscal"}), role="member")


def _setup(tmp_path: Path):  # type: ignore[no-untyped-def]
    settings = make_settings(tmp_path)
    retrieval: Retrieval = build_retrieval(settings)
    conn = open_db(settings)
    return settings, retrieval, conn


def _ingest_indexed(settings, retrieval, conn, *, tenant=TENANT, text, title, logical, groups):  # type: ignore[no-untyped-def]
    result = ingest_text(
        conn, settings, tenant_id=tenant, text=text, title=title, logical_id=logical, groups=groups
    )
    index_ingested_document(conn, retrieval, tenant, result)
    return result


def _query(retrieval, principal, text, *, include_superseded=False):  # type: ignore[no-untyped-def]
    vector = retrieval.embedder.embed_query(text)
    return retrieval.dense.search(
        principal.tenant_id, principal.groups, vector, 10, include_superseded
    )


def test_collection_names_are_valid_and_per_tenant() -> None:
    name = collection_name_for_tenant("vm-advogados")
    assert 3 <= len(name) <= 63
    assert name != collection_name_for_tenant("norte-compliance")


def test_where_filter_has_tenant_status_and_group_clauses() -> None:
    assert build_where("t", ["laboral"], include_superseded=False) == {
        "$and": [
            {"tenant_id": {"$eq": "t"}},
            {"status": {"$eq": "indexed"}},
            {"grp_laboral": {"$eq": True}},
        ]
    }
    assert build_where("t", ["laboral", "fiscal"], include_superseded=True) == {
        "$and": [
            {"tenant_id": {"$eq": "t"}},
            {"$or": [{"grp_fiscal": {"$eq": True}}, {"grp_laboral": {"$eq": True}}]},
        ]
    }


def test_search_only_returns_chunks_whose_group_the_user_has(tmp_path: Path) -> None:
    settings, retrieval, conn = _setup(tmp_path)
    labor = _ingest_indexed(
        settings,
        retrieval,
        conn,
        text="Férias: 22 dias úteis por ano.",
        title="Férias",
        logical="ferias",
        groups="laboral",
    )
    _ingest_indexed(
        settings,
        retrieval,
        conn,
        text="Faturas: emitir no prazo de 5 dias úteis.",
        title="Faturação",
        logical="faturacao",
        groups="fiscal",
    )
    hits = _query(retrieval, FISCAL, "dias úteis")
    assert hits, "o utilizador fiscal devia encontrar o seu documento"
    assert all(not hit.chunk_id.startswith(labor.document_id) for hit in hits)


def test_other_tenant_never_sees_chunks(tmp_path: Path) -> None:
    settings, retrieval, conn = _setup(tmp_path)
    _ingest_indexed(
        settings,
        retrieval,
        conn,
        tenant="norte-compliance",
        text="Auditoria anual em março.",
        title="Plano",
        logical="plano",
        groups="compliance",
    )
    hits = _query(retrieval, LABORAL, "auditoria anual")
    assert hits == []


def test_revalidation_rejects_forbidden_candidate_even_if_index_returned_it(tmp_path: Path) -> None:
    # Simula um filtro do Chroma que falhou: a revalidação contra o SQLite tem de travar o chunk.
    settings, retrieval, conn = _setup(tmp_path)
    labor = _ingest_indexed(
        settings,
        retrieval,
        conn,
        text="Férias: 22 dias úteis por ano.",
        title="Férias",
        logical="ferias",
        groups="laboral",
    )
    forbidden = f"{labor.document_id}-0000"
    assert allowed_chunk_ids(conn, FISCAL, [forbidden], include_superseded=False) == set()
    assert allowed_chunk_ids(conn, LABORAL, [forbidden], include_superseded=False) == {forbidden}


def test_new_version_marks_previous_chunks_superseded(tmp_path: Path) -> None:
    settings, retrieval, conn = _setup(tmp_path)
    v1 = _ingest_indexed(
        settings,
        retrieval,
        conn,
        text="Teletrabalho: até 2 dias por semana.",
        title="Teletrabalho",
        logical="teletrabalho",
        groups="laboral",
    )
    v2 = _ingest_indexed(
        settings,
        retrieval,
        conn,
        text="Teletrabalho: até 3 dias por semana.",
        title="Teletrabalho",
        logical="teletrabalho",
        groups="laboral",
    )
    current_only = {hit.chunk_id for hit in _query(retrieval, LABORAL, "teletrabalho dias")}
    assert current_only == {f"{v2.document_id}-0000"}

    with_old = {
        hit.chunk_id
        for hit in _query(retrieval, LABORAL, "teletrabalho dias", include_superseded=True)
    }
    assert with_old == {f"{v1.document_id}-0000", f"{v2.document_id}-0000"}
    stored = retrieval.dense._collection(TENANT).get(ids=[f"{v1.document_id}-0000"])
    assert stored["metadatas"][0]["status"] == DOCUMENT_STATUS_SUPERSEDED


def test_forgetting_a_document_removes_its_vectors(tmp_path: Path) -> None:
    settings, retrieval, conn = _setup(tmp_path)
    result = _ingest_indexed(
        settings,
        retrieval,
        conn,
        text="Férias: 22 dias úteis por ano.",
        title="Férias",
        logical="ferias",
        groups="laboral",
    )
    assert retrieval.dense.count(TENANT) == 1
    forget_document(retrieval, TENANT, result.document_id)
    assert retrieval.dense.count(TENANT) == 0
    assert _query(retrieval, LABORAL, "férias") == []
