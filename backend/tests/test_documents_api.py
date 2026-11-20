"""Grupo 3 (3.5): API de documentos com autorização. Códigos 201, 401, 403, 404, 413, 415, 422."""

from pathlib import Path

from fastapi.testclient import TestClient
from httpx import Response

from app.main import create_app
from tests.conftest import auth_headers, make_settings
from tests.pdf_factory import make_blank_pdf, make_text_pdf

POLICY_MD = (
    "# Política de Teletrabalho\n\n"
    "## 1. Objeto\n"
    "A política regula o teletrabalho dos colaboradores.\n\n"
    "## 2. Prazos\n"
    "O pedido deve ser apresentado com 15 dias de antecedência.\n"
)
FISCAL_MD = "# Obrigações fiscais\n\n1. IVA\nO IVA trimestral é entregue até ao dia 20.\n"


def _upload(
    client: TestClient,
    headers: dict[str, str],
    filename: str,
    content: bytes,
    acl_groups: str | None = "laboral",
    **fields: str,
) -> Response:
    data = dict(fields)
    if acl_groups is not None:
        data["acl_groups"] = acl_groups
    return client.post(
        "/documents",
        headers=headers,
        files={"file": (filename, content, "application/octet-stream")},
        data=data,
    )


def test_admin_uploads_markdown_and_gets_201(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    response = _upload(client, admin, "politica.md", POLICY_MD.encode(), title="Política")

    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == {"document_id", "chunks", "status", "duplicate"}
    assert body["chunks"] >= 2
    assert body["status"] == "indexed"
    assert body["duplicate"] is False


def test_repeated_upload_reports_duplicate_with_same_id(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    first = _upload(client, admin, "politica.md", POLICY_MD.encode()).json()
    second = _upload(client, admin, "outra-copia.md", POLICY_MD.encode()).json()

    assert second["duplicate"] is True
    assert second["document_id"] == first["document_id"]
    assert second["chunks"] == first["chunks"]


def test_member_upload_gets_403(client: TestClient) -> None:
    member = auth_headers(client, "ana@vm")
    response = _upload(client, member, "politica.md", POLICY_MD.encode())
    assert response.status_code == 403
    assert response.json()["error"] == "admin_required"


def test_upload_without_token_gets_401(client: TestClient) -> None:
    response = client.post(
        "/documents",
        files={"file": ("politica.md", POLICY_MD.encode(), "text/markdown")},
        data={"acl_groups": "laboral"},
    )
    assert response.status_code == 401


def test_unsupported_extension_gets_415(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    response = _upload(client, admin, "contrato.docx", b"PK\x03\x04conteudo")
    assert response.status_code == 415
    assert response.json()["error"] == "unsupported_media_type"
    assert ".pdf" in response.json()["message"]


def test_executable_renamed_to_text_gets_415(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    response = _upload(client, admin, "notas.txt", b"MZ\x90\x00\x03\x00\x00\x00\x00\x00")
    assert response.status_code == 415


def test_pdf_extension_with_text_content_gets_415(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    response = _upload(client, admin, "parecer.pdf", POLICY_MD.encode())
    assert response.status_code == 415


def test_oversized_upload_gets_413(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, max_upload_bytes=64)
    with TestClient(create_app(settings)) as small_client:
        admin = auth_headers(small_client, "admin@vm")
        response = _upload(small_client, admin, "politica.md", POLICY_MD.encode())
    assert response.status_code == 413
    assert response.json()["error"] == "file_too_large"


def test_blank_pdf_gets_422_pdf_no_text(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    response = _upload(client, admin, "digitalizado.pdf", make_blank_pdf())
    assert response.status_code == 422
    assert response.json()["error"] == "pdf_no_text"


def test_text_pdf_is_indexed_with_page_metadata(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    pdf = make_text_pdf(
        [["1. Objeto", "A política regula o teletrabalho."], ["2. Prazos", "15 dias de aviso."]]
    )
    response = _upload(client, admin, "politica.pdf", pdf, title="Política PDF")
    assert response.status_code == 201, response.text
    assert response.json()["chunks"] >= 2


def test_missing_acl_groups_gets_422(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    response = _upload(client, admin, "politica.md", POLICY_MD.encode(), acl_groups=None)
    assert response.status_code == 422
    assert response.json()["error"] == "invalid_acl_groups"


def test_member_lists_only_documents_sharing_a_group(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    _upload(
        client,
        admin,
        "politica.md",
        POLICY_MD.encode(),
        acl_groups="laboral",
        title="Política de Teletrabalho",
    )
    _upload(
        client,
        admin,
        "fiscal.md",
        FISCAL_MD.encode(),
        acl_groups="fiscal",
        title="Obrigações fiscais",
    )

    ana = client.get("/documents", headers=auth_headers(client, "ana@vm")).json()
    rui = client.get("/documents", headers=auth_headers(client, "rui@vm")).json()

    assert [d["title"] for d in ana["documents"]] == ["Política de Teletrabalho"]
    assert [d["title"] for d in rui["documents"]] == ["Obrigações fiscais"]


def test_admin_lists_every_document_of_own_tenant(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    _upload(client, admin, "politica.md", POLICY_MD.encode(), acl_groups="laboral")
    _upload(client, admin, "fiscal.md", FISCAL_MD.encode(), acl_groups="fiscal")

    listed = client.get("/documents", headers=admin).json()["documents"]
    assert len(listed) == 2
    assert {d["status"] for d in listed} == {"indexed"}


def test_other_tenant_sees_nothing_from_vm(client: TestClient) -> None:
    admin_vm = auth_headers(client, "admin@vm")
    _upload(client, admin_vm, "politica.md", POLICY_MD.encode(), acl_groups="laboral")

    norte_admin = auth_headers(client, "admin@norte")
    response = client.get("/documents", headers=norte_admin)
    assert response.status_code == 200
    assert response.json() == {"documents": []}


def test_list_response_shape(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    _upload(client, admin, "politica.md", POLICY_MD.encode(), logical_id="politica-teletrabalho")
    (item,) = client.get("/documents", headers=admin).json()["documents"]
    assert set(item) == {
        "id",
        "title",
        "logical_id",
        "version",
        "status",
        "acl_groups",
        "mime",
        "chunks",
        "created_at",
    }
    assert item["logical_id"] == "politica-teletrabalho"
    assert item["acl_groups"] == ["laboral"]
    assert item["mime"] == "text/markdown"
    assert item["version"] == 1


def test_new_version_marks_previous_as_superseded(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    v1 = _upload(
        client, admin, "politica.md", POLICY_MD.encode(), logical_id="politica-tele"
    ).json()
    v2_text = POLICY_MD.replace("15 dias", "30 dias")
    v2 = _upload(client, admin, "politica-v2.md", v2_text.encode(), logical_id="politica-tele")

    assert v2.status_code == 201
    listed = {d["id"]: d for d in client.get("/documents", headers=admin).json()["documents"]}
    assert listed[v1["document_id"]]["status"] == "superseded"
    assert listed[v2.json()["document_id"]]["status"] == "indexed"
    assert listed[v2.json()["document_id"]]["version"] == 2


def test_admin_deletes_document_then_second_delete_is_404(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    doc = _upload(client, admin, "politica.md", POLICY_MD.encode()).json()

    first = client.delete(f"/documents/{doc['document_id']}", headers=admin)
    second = client.delete(f"/documents/{doc['document_id']}", headers=admin)

    assert first.status_code == 204
    assert second.status_code == 404
    assert second.json()["error"] == "document_not_found"
    assert client.get("/documents", headers=admin).json()["documents"] == []


def test_member_delete_gets_403(client: TestClient) -> None:
    admin = auth_headers(client, "admin@vm")
    doc = _upload(client, admin, "politica.md", POLICY_MD.encode()).json()
    response = client.delete(
        f"/documents/{doc['document_id']}", headers=auth_headers(client, "ana@vm")
    )
    assert response.status_code == 403


def test_admin_of_other_tenant_gets_404_and_document_survives(client: TestClient) -> None:
    admin_vm = auth_headers(client, "admin@vm")
    doc = _upload(client, admin_vm, "politica.md", POLICY_MD.encode()).json()

    response = client.delete(
        f"/documents/{doc['document_id']}", headers=auth_headers(client, "admin@norte")
    )
    assert response.status_code == 404
    still_there = client.get("/documents", headers=admin_vm).json()["documents"]
    assert [d["id"] for d in still_there] == [doc["document_id"]]
