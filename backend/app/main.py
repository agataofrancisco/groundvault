"""Composição da aplicação FastAPI.

Arranque local: `uvicorn app.main:create_app --factory --app-dir backend`.
"""

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from starlette.requests import Request
from starlette.responses import Response

from app.answering.providers import build_answer_provider
from app.answering.verifier import VerificationThresholds
from app.api.ask import router as ask_router
from app.api.auth_routes import router as auth_router
from app.api.documents import router as documents_router
from app.api.health import router as health_router
from app.api.metrics import router as metrics_router
from app.api.search import router as search_router
from app.config import Settings, get_settings
from app.errors import AppError
from app.operations.logging import REQUEST_ID, configure_logging, log_event
from app.operations.metrics import Metrics
from app.retrieval.container import build_retrieval
from app.store.db import init_schema

logger = logging.getLogger("groundvault.http")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    init_schema(settings.database_path)
    configure_logging(settings.log_level)
    answer_provider = build_answer_provider(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            # A aplicação é dona deste provider; o provider decide se também é dona do cliente.
            close = getattr(answer_provider, "aclose", None)
            if callable(close):
                await close()

    # Fora do modo demo, a documentação interactiva e o esquema OpenAPI não são publicados:
    # expõem a superfície da API sem autenticação.
    docs_enabled = settings.demo_mode
    app = FastAPI(
        title="GroundVault",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.state.settings = settings
    app.state.retrieval = build_retrieval(settings)
    app.state.answer_provider = answer_provider
    app.state.verification_thresholds = VerificationThresholds(
        supported=settings.verifier_supported_threshold,
        uncertain=settings.verifier_uncertain_threshold,
        question_coverage=settings.verifier_question_coverage,
    )
    app.state.metrics = Metrics()
    app.add_exception_handler(AppError, _app_error_handler)
    app.middleware("http")(_request_context)

    app.include_router(health_router)
    if settings.demo_mode:
        app.include_router(auth_router)
    app.include_router(documents_router)
    app.include_router(search_router)
    app.include_router(ask_router)
    app.include_router(metrics_router)
    return app


async def _app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):
        raise exc
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.code, "message": exc.message, **exc.details},
    )


async def _request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Atribui `request_id` (ou aceita o do cliente se for seguro), regista o pedido e conta-o."""
    incoming = request.headers.get("x-request-id", "")
    try:
        request_id = str(uuid.UUID(incoming))
    except (AttributeError, ValueError):
        request_id = str(uuid.uuid4())
    token = REQUEST_ID.set(request_id)
    started = time.perf_counter()
    status = 500
    try:
        response: Response = await call_next(request)
        status = response.status_code
    except Exception as exc:
        # Só o tipo da excepção: a mensagem pode conter conteúdo do pedido.
        log_event(logger, "unhandled_error", error_type=type(exc).__name__, status=500)
        raise
    finally:
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        metrics: Metrics = request.app.state.metrics
        metrics.inc("http_requests_total", {"status": str(status)})
        route = request.scope.get("route")
        route_path = getattr(route, "path", "[unmatched]")
        if not isinstance(route_path, str):
            route_path = "[unmatched]"
        log_event(
            logger,
            "http_request",
            method=request.method,
            path=route_path,
            status=status,
            latency_ms=latency_ms,
        )
        REQUEST_ID.reset(token)
    response.headers["X-Request-ID"] = request_id
    return response
