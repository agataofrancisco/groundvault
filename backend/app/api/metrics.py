"""GET /metrics: formato Prometheus, só para administradores (não expõe conteúdo)."""

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from app.api.deps import MetricsDep
from app.auth.dependencies import CurrentUserDep, require_admin

router = APIRouter(tags=["operations"])


@router.get("/metrics", response_class=PlainTextResponse)
def metrics(principal: CurrentUserDep, registry: MetricsDep) -> PlainTextResponse:
    require_admin(principal)
    return PlainTextResponse(
        registry.render(), media_type="text/plain; version=0.0.4; charset=utf-8"
    )
