"""FastAPI application factory."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import __version__
from app.api.dependencies import require_api_key
from app.api.routes import agents, analytics, cache, chat, evaluation, health, models, usage
from app.core.config import Settings, get_settings
from app.core.exceptions import GatewayError
from app.core.logging import configure_logging, request_id_var
from app.services.wiring import build_container

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, **overrides: object) -> FastAPI:
    active_settings = settings or get_settings()
    configure_logging(active_settings)
    app = FastAPI(
        title=active_settings.app_name,
        version=__version__,
        summary="Route, protect, price, and evaluate LLM calls without giving clients provider keys.",
        description=(
            "The default provider is a deterministic mock. Groq, Gemini, and Ollama "
            "stay disabled until ENABLED_PROVIDERS includes them and any required key is set. "
            "Chat prompts are not stored."
        ),
        lifespan=_lifespan,
    )
    app.state.settings = active_settings
    app.state.overrides = overrides

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or str(uuid4())
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        try:
            length = request.headers.get("content-length")
            limit = request.app.state.settings.max_request_body_bytes
            if length and length.isdigit() and int(length) > limit:
                return JSONResponse(
                    status_code=413,
                    content=_error(
                        request_id,
                        "Request body exceeds the configured limit",
                        "payload_too_large",
                        "invalid_request_error",
                    ),
                    headers={"X-Request-ID": request_id},
                )
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = request_id
        if hasattr(request.state, "cache_status"):
            response.headers["X-Cache"] = request.state.cache_status
        return response

    @app.exception_handler(GatewayError)
    async def gateway_error(request: Request, exc: GatewayError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error(_request_id(request), exc.message, exc.code, exc.error_type),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        parts: list[str] = []
        for item in exc.errors()[:5]:
            location = ".".join(str(piece) for piece in item.get("loc", []))
            parts.append(f"{location}: {item.get('msg')}")
        return JSONResponse(
            status_code=422,
            content=_error(
                _request_id(request),
                "; ".join(parts) or "Request validation failed",
                "validation_error",
                "invalid_request_error",
            ),
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "Request failed"
        return JSONResponse(
            status_code=exc.status_code,
            content=_error(_request_id(request), message, "http_error", "invalid_request_error"),
        )

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_error", extra={"request_id": _request_id(request)})
        return JSONResponse(
            status_code=500,
            content=_error(_request_id(request), "Internal server error", "internal_error", "internal_error"),
        )

    protected = APIRouter(dependencies=[Depends(require_api_key)])
    protected.include_router(chat.router)
    protected.include_router(models.router)
    protected.include_router(usage.router)
    protected.include_router(analytics.router)
    protected.include_router(cache.router)
    protected.include_router(agents.router)
    protected.include_router(evaluation.router)
    app.include_router(health.router)
    app.include_router(protected)
    return app


@asynccontextmanager
async def _lifespan(app: FastAPI):
    overrides = getattr(app.state, "overrides", {})
    container = await build_container(app.state.settings, **overrides)
    app.state.container = container
    try:
        yield
    finally:
        await container.close()


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or request_id_var.get()


def _error(request_id: str, message: str, code: str, error_type: str) -> dict[str, object]:
    return {
        "error": {
            "message": message,
            "type": error_type,
            "code": code,
            "request_id": request_id,
        }
    }


if os.environ.get("GATEWAY_LOAD_DOTENV", "1") == "1":
    load_dotenv()

# Tests set GATEWAY_SKIP_APP so importing this module does not build a second app
# from whatever environment variables happen to be present.
app = None if os.environ.get("GATEWAY_SKIP_APP") == "1" else create_app()
