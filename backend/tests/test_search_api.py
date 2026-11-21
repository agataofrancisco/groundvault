"""Grupo 5.5: POST /search e GET /health sobre o corpus demo semeado. Autorização e versões."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth.principal import Principal
from app.auth.tokens import create_access_token
from app.ingestion.corpus import load_manifest
from app.main import create_app
from app.retrieval.dense import DenseHit
from app.retrieval.search import RERANKER_UNAVAILABLE_WARNING
from app.scripts.seed import seed_corpus
from app.store.db import connect
from tests.conftest import auth_headers, make_settings
from tests.retrieval_helpers import DEMO_MANIFEST

FISCAL_TITLES = {
    "Procedimento de Faturação",
    "Prazos das Declarações Periódicas",
    "Parecer sobre Retenção na Fonte",
}
SOCIETARIO_ONLY_TITLES = {"Acordo de Sócios (modelo)", "Convocatória de Assembleia Geral"}
SEARCH_MODES = ("dense", "bm25", "hybrid")


@pytest.fixture
def seeded(tmp_path: Path) -> TestClient:
    settings = make_settings(tmp_path)
    app = create_app(settings)
    client = TestClient(app)
    client.__enter__()
    seed_corpus(settings, app.state.retrieval, load_manifest(DEMO_MANIFEST), DEMO_MANIFEST.parent)
    yield client
    client.__exit__(None, None, None)


def _search(client: TestClient, headers: dict[str, str], **body: object):  # type: ignore[no-untyped-def]
    return client.post("/search", headers=headers, json=body)


def _titles(response) -> set[str]:  # type: ignore[no-untyped-def]
    return {item["title"] for item in response.json()["items"]}


def test_search_requires_authentication(seeded: TestClient) -> None:
    response = seeded.post("/search", json={"query": "teletrabalho"})
    assert response.status_code == 401


@pytest.mark.parametrize("mode", SEARCH_MODES)
def test_each_mode_returns_scored_items_with_metadata(seeded: TestClient, mode: str) -> None:
    headers = auth_headers(seeded, "ana@vm")
    response = _search(seeded, headers, query="teletrabalho dias por semana", mode=mode, top_k=3)
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == mode
    assert 1 <= len(body["items"]) <= 3
    item = body["items"][0]
    assert {
        "chunk_id",
        "document_id",
        "title",
        "section",
        "page",
        "excerpt",
        "score",
        "status",
        "version",
    } <= set(item)
    if mode != "dense":  # o embedding de fallback (hash) não é semântico; ver docs/learn/02
        assert item["title"] == "Política de Teletrabalho"


def test_default_mode_is_hybrid(seeded: TestClient) -> None:
    response = _search(seeded, auth_headers(seeded, "ana@vm"), query="férias")
    assert response.json()["mode"] == "hybrid"


def test_reranker_absence_is_reported_as_warning_not_error(seeded: TestClient) -> None:
    response = _search(seeded, auth_headers(seeded, "ana@vm"), query="férias")
    body = response.json()
    assert response.status_code == 200
    assert body["reranked"] is False
    assert RERANKER_UNAVAILABLE_WARNING in body["warnings"]


def test_invalid_mode_is_422_and_lists_allowed_values(seeded: TestClient) -> None:
    response = _search(seeded, auth_headers(seeded, "ana@vm"), query="férias", mode="magic")
    assert response.status_code == 422
    assert "'dense', 'bm25' or 'hybrid'" in response.text


@pytest.mark.parametrize("top_k", [0, 51])
def test_top_k_outside_bounds_is_rejected(seeded: TestClient, top_k: int) -> None:
    response = _search(seeded, auth_headers(seeded, "ana@vm"), query="férias", top_k=top_k)
    assert response.status_code == 422


def test_blank_query_is_rejected(seeded: TestClient) -> None:
    response = _search(seeded, auth_headers(seeded, "ana@vm"), query="   ")
    assert response.status_code == 422


def test_top_k_limits_the_number_of_items(seeded: TestClient) -> None:
    response = _search(seeded, auth_headers(seeded, "admin@vm"), query="dias", top_k=2)
    assert len(response.json()["items"]) <= 2


def test_default_search_excludes_superseded_versions(seeded: TestClient) -> None:
    headers = auth_headers(seeded, "ana@vm")
    for mode in SEARCH_MODES:
        items = _search(seeded, headers, query="teletrabalho dias por semana", mode=mode).json()[
            "items"
        ]
        assert all(item["status"] == "indexed" for item in items), mode
        teletrabalho = [item for item in items if item["title"] == "Política de Teletrabalho"]
        assert all(item["version"] == 2 for item in teletrabalho), mode
    lexical = _search(seeded, headers, query="teletrabalho dias por semana", mode="bm25").json()
    assert any(item["title"] == "Política de Teletrabalho" for item in lexical["items"])


def test_include_superseded_returns_old_version_marked_as_superseded(seeded: TestClient) -> None:
    headers = auth_headers(seeded, "ana@vm")
    response = _search(
        seeded, headers, query="teletrabalho dias por semana", mode="bm25", include_superseded=True
    )
    items = response.json()["items"]
    versions = {(item["version"], item["status"]) for item in items}
    assert (1, "superseded") in versions
    assert (2, "indexed") in versions


def test_member_of_laboral_never_gets_fiscal_chunks(seeded: TestClient) -> None:
    headers = auth_headers(seeded, "ana@vm")
    queries = [
        "retenção na fonte honorários prestadores independentes",
        "declaração periódica prazo entrega",
        "procedimento de faturação fatura série",
    ]
    for mode in SEARCH_MODES:
        for query in queries:
            titles = _titles(_search(seeded, headers, query=query, mode=mode, top_k=50))
            assert titles.isdisjoint(FISCAL_TITLES), (mode, query, titles & FISCAL_TITLES)


def test_admin_with_all_groups_can_read_fiscal_content(seeded: TestClient) -> None:
    headers = auth_headers(seeded, "admin@vm")
    titles = _titles(_search(seeded, headers, query="retenção na fonte honorários", mode="bm25"))
    assert "Parecer sobre Retenção na Fonte" in titles


def test_admin_without_the_group_gets_no_content_from_that_group(seeded: TestClient) -> None:
    # Papel admin NÃO dá acesso ao conteúdo: este admin só tem o grupo laboral.
    principal = Principal(
        sub="admin-lab@vm", tenant_id="vm-advogados", groups=frozenset({"laboral"}), role="admin"
    )
    token, _ = create_access_token(principal, seeded.app.state.settings)
    headers = {"Authorization": f"Bearer {token}"}
    for mode in SEARCH_MODES:
        fiscal = _titles(_search(seeded, headers, query="retenção na fonte honorários", mode=mode))
        societario = _titles(
            _search(seeded, headers, query="assembleia convocatória sócios", mode=mode)
        )
        assert fiscal.isdisjoint(FISCAL_TITLES), mode
        assert societario.isdisjoint(SOCIETARIO_ONLY_TITLES), mode


def test_cross_tenant_search_only_reaches_own_tenant(seeded: TestClient) -> None:
    ines = auth_headers(seeded, "ines@norte")
    documents = seeded.get("/documents", headers=ines).json()["documents"]
    own_ids = {doc["id"] for doc in documents}
    for mode in SEARCH_MODES:
        items = _search(seeded, ines, query="teletrabalho dias por semana", mode=mode).json()[
            "items"
        ]
        assert items, mode
        assert {item["document_id"] for item in items} <= own_ids
        assert "Vasconcelos" not in " ".join(item["excerpt"] for item in items)


def test_search_without_filter_still_cannot_leak_forbidden_chunks(
    seeded: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Simula um filtro do índice que deixou de funcionar: o Chroma devolve TODOS os chunks.
    retrieval = seeded.app.state.retrieval
    settings = seeded.app.state.settings

    def unfiltered_search(tenant_id, groups, query_vector, limit, include_superseded):  # type: ignore[no-untyped-def]
        conn = connect(settings.database_path)
        try:
            ids = [row["id"] for row in conn.execute("SELECT id FROM chunks").fetchall()]
        finally:
            conn.close()
        return [DenseHit(chunk_id=chunk_id, score=0.5) for chunk_id in ids]

    monkeypatch.setattr(retrieval.dense, "search", unfiltered_search)
    titles = _titles(
        _search(
            seeded,
            auth_headers(seeded, "ana@vm"),
            query="retenção na fonte",
            mode="dense",
            top_k=50,
        )
    )
    assert titles.isdisjoint(FISCAL_TITLES)


def test_uploaded_document_becomes_searchable_and_delete_removes_it(seeded: TestClient) -> None:
    admin = auth_headers(seeded, "admin@vm")
    member = auth_headers(seeded, "ana@vm")
    assert _titles(_search(seeded, member, query="quokka", mode="bm25")) == set()

    upload = seeded.post(
        "/documents",
        headers=admin,
        files={
            "file": ("nota.txt", b"Termo de teste: quokka aprovado pela direcao.", "text/plain")
        },
        data={"acl_groups": "laboral", "title": "Nota de teste"},
    )
    assert upload.status_code == 201
    document_id = upload.json()["document_id"]

    for mode in SEARCH_MODES:
        assert "Nota de teste" in _titles(_search(seeded, member, query="quokka", mode=mode)), mode

    assert seeded.delete(f"/documents/{document_id}", headers=admin).status_code == 204
    for mode in SEARCH_MODES:
        assert "Nota de teste" not in _titles(_search(seeded, member, query="quokka", mode=mode))


def test_health_reports_embedding_and_reranker_status(seeded: TestClient) -> None:
    body = seeded.get("/health").json()
    assert body["embedding_backend"] == "hash-fallback"
    assert body["reranker_status"] == "unavailable"
