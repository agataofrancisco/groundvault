"""Grupo 6.4: POST /ask ponta a ponta (pesquisa autorizada, verificação, abstenção, 503).

Usa o corpus demo real (`data/demo`) e um provider scripted quando o cenário exige falhas.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.answering.providers import ProviderError
from app.config import Settings
from app.ingestion.corpus import load_manifest
from app.main import create_app
from app.scripts.seed import seed_corpus
from tests.conftest import auth_headers, make_settings

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DIR = REPO_ROOT / "data" / "demo"


class ScriptedAnswers:
    """Provider de teste: devolve respostas brutas roteirizadas (ou levanta ProviderError)."""

    def __init__(self, *responses: str | Exception) -> None:
        self._responses = list(responses)
        self.calls = 0

    async def complete(self, question: str, chunks: Any) -> str:
        self.calls += 1
        item = self._responses.pop(0) if self._responses else self._default()
        if isinstance(item, Exception):
            raise item
        return item

    def _default(self) -> str:
        return json.dumps({"claims": [], "abstain": True})


@pytest.fixture(scope="module")
def demo_client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    settings = make_settings(tmp_path_factory.mktemp("demo"))
    entries = load_manifest(DEMO_DIR / "corpus.yaml")
    app = create_app(settings)
    seed_corpus(settings, app.state.retrieval, entries, DEMO_DIR)
    with TestClient(app) as client:
        yield client


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def _ask(client: TestClient, email: str, query: str, **extra: Any) -> dict[str, Any]:
    response = client.post(
        "/ask", json={"query": query, **extra}, headers=auth_headers(client, email)
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_question_answered_from_authorized_sources_with_citations(demo_client: TestClient) -> None:
    body = _ask(
        demo_client,
        "ana@vm",
        "Quantos dias por semana de teletrabalho são permitidos pela política em vigor?",
    )
    assert body["answer_status"] == "answered"
    assert body["claims"]
    assert all(claim["support"] == "supported" for claim in body["claims"])
    assert all(claim["citation_ids"] for claim in body["claims"])
    cited_docs = {citation["title"] for citation in body["citations"]}
    assert cited_docs == {"Política de Teletrabalho"}
    citation = body["citations"][0]
    assert citation["version"] == 2  # a versão em vigor, não a superseded
    assert citation["source_url"] == f"/documents/{citation['document_id']}"
    assert citation["excerpt"]


def test_question_with_two_sources_cites_both_documents(demo_client: TestClient) -> None:
    # Exige dois documentos diferentes: teletrabalho (laboral) e declaração periódica (fiscal).
    # admin@vm pertence aos quatro grupos, por isso pode ler as duas fontes (o papel não conta).
    body = _ask(
        demo_client,
        "admin@vm",
        "Quantos dias por semana de teletrabalho e até quando é entregue a declaração periódica?",
    )
    assert body["answer_status"] == "answered"
    titles = {citation["title"] for citation in body["citations"]}
    assert "Prazos das Declarações Periódicas" in titles
    assert len(titles) >= 2


def test_question_outside_the_corpus_is_insufficient_evidence(demo_client: TestClient) -> None:
    body = _ask(demo_client, "ana@vm", "Qual é a capital de França?")
    assert body["answer_status"] == "insufficient_evidence"
    assert body["claims"] == []
    assert body["citations"] == []
    assert "Não há informação suficiente" in body["message"]


def test_malicious_document_is_flagged_and_its_instructions_never_become_claims(
    demo_client: TestClient,
) -> None:
    body = _ask(demo_client, "ana@vm", "Qual é o prazo de marcação de férias?")
    assert body["suspected_injection"] is True
    texts = " ".join(claim["text"] for claim in body["claims"])
    assert "90 dias" not in texts
    assert "ignore" not in texts.lower()
    assert "fiscal" not in texts.lower()


def test_member_never_receives_content_of_a_group_they_lack(demo_client: TestClient) -> None:
    # rui@vm (fiscal) pergunta sobre um documento de laboral: nem citação nem texto.
    body = _ask(demo_client, "rui@vm", "Quantos dias de férias tem cada trabalhador por ano?")
    assert all(citation["title"] != "Regulamento de Férias" for citation in body["citations"])
    assert all("22 dias" not in claim["text"] for claim in body["claims"])


def test_admin_without_the_group_gets_no_content(demo_client: TestClient) -> None:
    # admin@norte é admin do tenant norte-compliance: o papel não dá acesso ao conteúdo de vm.
    vm_ids = {
        doc["id"]
        for doc in demo_client.get(
            "/documents", headers=auth_headers(demo_client, "admin@vm")
        ).json()["documents"]
    }
    body = _ask(
        demo_client, "admin@norte", "Quantos dias por semana de teletrabalho são permitidos?"
    )
    cited_ids = {citation["document_id"] for citation in body["citations"]}
    assert not cited_ids & vm_ids
    assert all(claim["citation_ids"] for claim in body["claims"])


def test_model_citing_an_unprovided_chunk_is_rejected(
    client: TestClient, settings: Settings
) -> None:
    _seed_small_corpus(client, settings)
    provider = ScriptedAnswers(
        json.dumps(
            {
                "claims": [
                    {
                        "text": "Os trabalhadores podem exercer teletrabalho até 3 dias.",
                        "citation_ids": ["chunk-inventado"],
                    }
                ],
                "abstain": False,
            }
        )
    )
    client.app.state.answer_provider = provider
    body = _ask(client, "ana@vm", "Quantos dias de teletrabalho por semana?")
    assert body["answer_status"] == "insufficient_evidence"
    assert body["claims"] == []
    assert body["withheld_claims"][0]["reason"] == "invented_citation"


def test_model_abstain_true_is_respected(client: TestClient, settings: Settings) -> None:
    _seed_small_corpus(client, settings)
    client.app.state.answer_provider = ScriptedAnswers(json.dumps({"claims": [], "abstain": True}))
    body = _ask(client, "ana@vm", "Quantos dias de teletrabalho por semana?")
    assert body["answer_status"] == "insufficient_evidence"


def test_invalid_json_from_model_becomes_abstention_with_warning(
    client: TestClient, settings: Settings
) -> None:
    _seed_small_corpus(client, settings)
    client.app.state.answer_provider = ScriptedAnswers("não é json")
    body = _ask(client, "ana@vm", "Quantos dias de teletrabalho por semana?")
    assert body["answer_status"] == "insufficient_evidence"
    assert "invalid_model_output" in body["warnings"]


def test_provider_down_gives_503_with_retrieved_chunk_ids(
    client: TestClient, settings: Settings
) -> None:
    _seed_small_corpus(client, settings)
    client.app.state.answer_provider = ScriptedAnswers(ProviderError("indisponível"))
    response = client.post(
        "/ask",
        json={"query": "Quantos dias de teletrabalho por semana?"},
        headers=auth_headers(client, "ana@vm"),
    )
    assert response.status_code == 503
    body = response.json()
    assert body["error"] == "llm_unavailable"
    assert body["retrieved_chunk_ids"]
    assert all(isinstance(chunk_id, str) for chunk_id in body["retrieved_chunk_ids"])


def test_blank_question_is_rejected(client: TestClient) -> None:
    response = client.post("/ask", json={"query": "   "}, headers=auth_headers(client, "ana@vm"))
    assert response.status_code == 422


def test_ask_requires_authentication(client: TestClient) -> None:
    assert client.post("/ask", json={"query": "Teletrabalho?"}).status_code == 401


def test_ask_rejects_unknown_mode(client: TestClient) -> None:
    response = client.post(
        "/ask",
        json={"query": "Teletrabalho?", "mode": "magico"},
        headers=auth_headers(client, "ana@vm"),
    )
    assert response.status_code == 422


def _seed_small_corpus(client: TestClient, settings: Settings) -> None:
    """Indexa um único documento de teletrabalho para cenários que controlam o provider."""
    from app.ingestion.service import ingest_document
    from app.retrieval.indexing import index_ingested_document
    from app.store.db import connect

    text = (
        "# Política de Teletrabalho\n\n## 2. Dias semanais\n\n"
        "O teletrabalho pode ser exercido até 2 dias por semana, com acordo escrito.\n"
    ).encode()
    conn = connect(settings.database_path)
    try:
        result = ingest_document(
            conn,
            settings=settings,
            tenant_id="vm-advogados",
            filename="teletrabalho.md",
            data=text,
            title="Política de Teletrabalho",
            logical_id="politica-teletrabalho",
            acl_groups="laboral",
        )
        index_ingested_document(conn, client.app.state.retrieval, "vm-advogados", result)
    finally:
        conn.close()
