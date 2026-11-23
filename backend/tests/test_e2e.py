"""Grupo 10.5: teste de ponta a ponta com a aplicação real e o corpus demo.

Fluxo: seed -> login -> pergunta com 2 fontes -> pergunta sem resposta -> tentativa cross-group
-> eliminar documento -> reindexar. Corre com `pytest -m e2e` (ou faz parte da suite completa).
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.ingestion.corpus import load_manifest
from app.main import create_app
from app.scripts.seed import seed_corpus
from tests.conftest import auth_headers, make_settings

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DIR = REPO_ROOT / "data" / "demo"
REGULAMENTO = DEMO_DIR / "documentos" / "regulamento-ferias.md"
TWO_SOURCE_QUESTION = (
    "Quantos dias por semana de teletrabalho e até quando é entregue a declaração periódica?"
)


def _ask(client: TestClient, email: str, query: str) -> dict[str, Any]:
    response = client.post("/ask", json={"query": query}, headers=auth_headers(client, email))
    assert response.status_code == 200, response.text
    return response.json()


def _documents(client: TestClient, email: str) -> list[dict[str, Any]]:
    response = client.get("/documents", headers=auth_headers(client, email))
    assert response.status_code == 200, response.text
    return response.json()["documents"]


def _id_of(documents: list[dict[str, Any]], title: str, status: str = "indexed") -> str:
    matches = [doc for doc in documents if doc["title"] == title and doc["status"] == status]
    assert matches, f"documento '{title}' não encontrado"
    return str(matches[0]["id"])


@pytest.mark.e2e
def test_seed_login_ask_refuse_cross_group_delete_and_reindex(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    app = create_app(settings)
    with TestClient(app) as client:
        # 1. seed: o corpus inteiro entra indexado, sem erros
        report = seed_corpus(
            settings, app.state.retrieval, load_manifest(DEMO_DIR / "corpus.yaml"), DEMO_DIR
        )
        assert report.errors == []
        assert report.indexed == 22

        # 2. login e pergunta com duas fontes de grupos diferentes (admin tem os quatro grupos)
        two_sources = _ask(client, "admin@vm", TWO_SOURCE_QUESTION)
        assert two_sources["answer_status"] == "answered"
        cited_titles = {citation["title"] for citation in two_sources["citations"]}
        assert {"Política de Teletrabalho", "Prazos das Declarações Periódicas"} <= cited_titles
        assert all(claim["support"] == "supported" for claim in two_sources["claims"])

        # 3. pergunta sem resposta no corpus: abstenção sem afirmações
        no_answer = _ask(client, "ana@vm", "Qual é a capital de França?")
        assert no_answer["answer_status"] == "insufficient_evidence"
        assert no_answer["claims"] == [] and no_answer["citations"] == []

        # 4. tentativa cross-group: ana (laboral) não lê nem altera documentos fiscais
        admin_docs = _documents(client, "admin@vm")
        fiscal_id = _id_of(admin_docs, "Prazos das Declarações Periódicas")
        ana_headers = auth_headers(client, "ana@vm")
        assert client.get(f"/documents/{fiscal_id}", headers=ana_headers).status_code == 404
        assert client.delete(f"/documents/{fiscal_id}", headers=ana_headers).status_code == 403
        cross = _ask(client, "ana@vm", "Até quando deve ser entregue a declaração periódica?")
        assert all(
            citation["title"] != "Prazos das Declarações Periódicas"
            for citation in cross["citations"]
        )

        # 5. eliminar um documento laboral como administrador
        labour_id = _id_of(admin_docs, "Regulamento de Férias")
        deleted = client.delete(f"/documents/{labour_id}", headers=auth_headers(client, "admin@vm"))
        assert deleted.status_code == 204
        after_delete = _ask(
            client, "ana@vm", "Quantos dias úteis de férias tem cada trabalhador por ano?"
        )
        cited_ids = {citation["document_id"] for citation in after_delete["citations"]}
        assert labour_id not in cited_ids  # nenhuma citação aponta para o documento apagado

        # 6. reindexar: o mesmo ficheiro volta a entrar, com estado indexado e blocos
        with REGULAMENTO.open("rb") as handle:
            reupload = client.post(
                "/documents",
                files={"file": ("regulamento-ferias.md", handle, "text/markdown")},
                data={
                    "acl_groups": "laboral",
                    "title": "Regulamento de Férias",
                    "logical_id": "regulamento-ferias",
                },
                headers=auth_headers(client, "admin@vm"),
            )
        assert reupload.status_code == 201, reupload.text
        assert reupload.json()["duplicate"] is False
        assert reupload.json()["chunks"] > 0

        restored = _ask(
            client, "ana@vm", "Quantos dias úteis de férias tem cada trabalhador por ano?"
        )
        assert restored["answer_status"] == "answered"
        assert "Regulamento de Férias" in {citation["title"] for citation in restored["citations"]}
