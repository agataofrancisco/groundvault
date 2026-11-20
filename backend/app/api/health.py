"""GET /health: sem autenticação, sem segredos e sem conteúdos."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import SettingsDep

router = APIRouter(tags=["health"])


class HealthOut(BaseModel):
    status: str
    demo_mode: bool
    llm_provider: str


@router.get("/health", response_model=HealthOut)
def health(settings: SettingsDep) -> HealthOut:
    return HealthOut(status="ok", demo_mode=settings.demo_mode, llm_provider=settings.llm_provider)
