"""POST /search: pesquisa autenticada sobre os chunks que o utilizador pode ler por grupo."""

from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.deps import DbDep, RetrievalDep
from app.auth.dependencies import CurrentUserDep
from app.retrieval.search import SearchHit, run_search

router = APIRouter(tags=["search"])


class SearchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, Field(min_length=1, max_length=500)]
    mode: Literal["dense", "bm25", "hybrid"] = "hybrid"
    top_k: Annotated[int, Field(ge=1, le=50)] = 5
    include_superseded: bool = False

    @field_validator("query")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A pesquisa não pode estar vazia.")
        return value


class SearchItemOut(BaseModel):
    chunk_id: str
    document_id: str
    title: str
    section: str | None
    page: int | None
    excerpt: str
    score: float
    status: str
    version: int


class SearchOut(BaseModel):
    items: list[SearchItemOut]
    mode: str
    reranked: bool
    warnings: list[str]


@router.post("/search", response_model=SearchOut)
def search(
    body: SearchIn,
    principal: CurrentUserDep,
    conn: DbDep,
    retrieval: RetrievalDep,
) -> SearchOut:
    outcome = run_search(
        conn,
        retrieval,
        principal,
        query=body.query,
        mode=body.mode,
        top_k=body.top_k,
        include_superseded=body.include_superseded,
    )
    return SearchOut(
        items=[_item_out(hit) for hit in outcome.hits],
        mode=outcome.mode,
        reranked=outcome.reranked,
        warnings=outcome.warnings,
    )


def _item_out(hit: SearchHit) -> SearchItemOut:
    return SearchItemOut(
        chunk_id=hit.chunk_id,
        document_id=hit.document_id,
        title=hit.title,
        section=hit.section,
        page=hit.page,
        excerpt=hit.excerpt,
        score=hit.score,
        status=hit.status,
        version=hit.version,
    )
