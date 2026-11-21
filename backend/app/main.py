"""Composição da aplicação FastAPI.

Arranque local: `uvicorn app.main:create_app --factory --app-dir backend`.
"""

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from starlette.requests import Request

from app.api.auth_routes import router as auth_router
from app.api.documents import router as documents_router
from app.api.health import router as health_router
from app.api.search import router as search_router
from app.config import Settings, get_settings
from app.errors import AppError
from app.retrieval.container import build_retrieval
from app.store.db import init_schema


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    init_schema(settings.database_path)

    app = FastAPI(title="GroundVault", version="0.1.0")
    app.state.settings = settings
    app.state.retrieval = build_retrieval(settings)
    app.add_exception_handler(AppError, _app_error_handler)

    app.include_router(health_router)
    if settings.demo_mode:
        app.include_router(auth_router)
    app.include_router(documents_router)
    app.include_router(search_router)
    return app


async def _app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):
        raise exc
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.code, "message": exc.message},
    )
