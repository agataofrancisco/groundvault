"""Rotas de documentos. Autorização: papel admin para escrever, filtro por grupo para ler."""

from typing import Annotated

from fastapi import APIRouter, File, Form, Response, UploadFile
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.api.deps import DbDep, RetrievalDep, SettingsDep
from app.auth.dependencies import CurrentUserDep, require_admin
from app.auth.policy import DocumentAcl, can_list_document
from app.errors import NotFoundError
from app.ingestion.service import IngestResult, ingest_document
from app.retrieval.indexing import forget_document, index_ingested_document
from app.store.models import DocumentRecord
from app.store.repository import delete_document, get_document, list_documents

router = APIRouter(prefix="/documents", tags=["documents"])


class DocumentOut(BaseModel):
    id: str
    title: str
    logical_id: str
    version: int
    status: str
    acl_groups: list[str]
    mime: str
    chunks: int
    created_at: str


class DocumentListOut(BaseModel):
    documents: list[DocumentOut]


class UploadOut(BaseModel):
    document_id: str
    chunks: int
    status: str
    duplicate: bool


@router.get("", response_model=DocumentListOut)
def list_visible_documents(principal: CurrentUserDep, conn: DbDep) -> DocumentListOut:
    visible = [
        _document_out(doc)
        for doc in list_documents(conn, principal.tenant_id)
        if can_list_document(principal, DocumentAcl(doc.tenant_id, frozenset(doc.acl_groups)))
    ]
    return DocumentListOut(documents=visible)


@router.get("/{document_id}", response_model=DocumentOut)
def get_document_metadata(document_id: str, principal: CurrentUserDep, conn: DbDep) -> DocumentOut:
    """Metadados de um documento (sem conteúdo). Alvo dos links `source_url` das citações."""
    document = get_document(conn, principal.tenant_id, document_id)
    if document is None or not can_list_document(
        principal, DocumentAcl(document.tenant_id, frozenset(document.acl_groups))
    ):
        raise NotFoundError("Documento não encontrado.", code="document_not_found")
    return _document_out(document)


@router.post("", status_code=201, response_model=UploadOut)
async def upload_document(
    principal: CurrentUserDep,
    settings: SettingsDep,
    conn: DbDep,
    retrieval: RetrievalDep,
    file: Annotated[UploadFile, File()],
    acl_groups: Annotated[str | None, Form()] = None,
    title: Annotated[str | None, Form()] = None,
    logical_id: Annotated[str | None, Form()] = None,
) -> UploadOut:
    require_admin(principal)
    # Lê no máximo um byte além do limite: um ficheiro maior é detectado sem o carregar todo.
    data = await file.read(settings.max_upload_bytes + 1)

    def ingest_and_index() -> IngestResult:
        result = ingest_document(
            conn,
            settings=settings,
            tenant_id=principal.tenant_id,
            filename=file.filename,
            data=data,
            title=title,
            logical_id=logical_id,
            acl_groups=acl_groups,
        )
        index_ingested_document(conn, retrieval, principal.tenant_id, result)
        return result

    result = await run_in_threadpool(ingest_and_index)
    return UploadOut(
        document_id=result.document_id,
        chunks=result.chunks,
        status=result.status,
        duplicate=result.duplicate,
    )


@router.delete("/{document_id}", status_code=204)
def remove_document(
    document_id: str, principal: CurrentUserDep, conn: DbDep, retrieval: RetrievalDep
) -> Response:
    require_admin(principal)
    # Pesquisa filtrada por tenant: um id de outro tenant responde 404, nunca 403.
    with conn:  # commit só se a eliminação correr sem erro
        deleted = delete_document(conn, principal.tenant_id, document_id)
    if not deleted:
        raise NotFoundError("Documento não encontrado.", code="document_not_found")
    forget_document(retrieval, principal.tenant_id, document_id)
    return Response(status_code=204)


def _document_out(doc: DocumentRecord) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        title=doc.title,
        logical_id=doc.logical_id,
        version=doc.version,
        status=doc.status,
        acl_groups=list(doc.acl_groups),
        mime=doc.mime,
        chunks=doc.chunk_count,
        created_at=doc.created_at,
    )
