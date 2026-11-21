"""GET /health: sem autenticação, sem segredos e sem conteúdos.

Devolve 200 com `status: ok` quando a base de dados e o índice denso respondem, e 503 com
`status: degraded` quando algum deles falha. Os componentes indicam o modo activo, por exemplo
`hash-fallback` (embeddings sem modelo real) ou `mock` (provider de LLM simulado).
"""

import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.api.deps import RetrievalDep, SettingsDep

router = APIRouter(tags=["health"])


class HealthOut(BaseModel):
    status: str
    demo_mode: bool
    llm_provider: str
    embedding_backend: str
    reranker_status: str
    components: dict[str, str]


@router.get("/health", response_model=HealthOut)
def health(settings: SettingsDep, retrieval: RetrievalDep) -> HealthOut | JSONResponse:
    database_ok = _database_ok(settings.database_path)
    dense_ok = retrieval.dense.ping()
    ready = database_ok and dense_ok
    body = HealthOut(
        status="ok" if ready else "degraded",
        demo_mode=settings.demo_mode,
        llm_provider=settings.llm_provider,
        embedding_backend=retrieval.embedding_backend,
        reranker_status=retrieval.reranker_status,
        components={
            "database": "ok" if database_ok else "error",
            "dense_index": "ok" if dense_ok else "error",
            "bm25_index": "on-demand",  # construído por permissão a partir do SQLite
            "embeddings": retrieval.embedding_backend,
            "reranker": retrieval.reranker_status,
            "llm_provider": settings.llm_provider,
        },
    )
    if ready:
        return body
    return JSONResponse(status_code=503, content=body.model_dump())


def _database_ok(path: Path) -> bool:
    try:
        uri = f"{path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.5)) as conn:
            conn.execute(
                """SELECT id, tenant_id, logical_id, title, version, checksum, status,
                   acl_groups, mime, created_at FROM documents LIMIT 0"""
            )
            conn.execute(
                """SELECT id, document_id, tenant_id, ordinal, text, section, page,
                   start_offset, end_offset, acl_groups, checksum, version FROM chunks LIMIT 0"""
            )
    except (sqlite3.Error, OSError, RuntimeError, ValueError):
        return False
    return True
