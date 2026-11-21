"""GET /health: sem autenticação, sem segredos e sem conteúdos."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import RetrievalDep, SettingsDep

router = APIRouter(tags=["health"])


class HealthOut(BaseModel):
    status: str
    demo_mode: bool
    llm_provider: str
    embedding_backend: str
    reranker_status: str


@router.get("/health", response_model=HealthOut)
def health(settings: SettingsDep, retrieval: RetrievalDep) -> HealthOut:
    return HealthOut(
        status="ok",
        demo_mode=settings.demo_mode,
        llm_provider=settings.llm_provider,
        embedding_backend=retrieval.embedding_backend,
        reranker_status=retrieval.reranker_status,
    )
