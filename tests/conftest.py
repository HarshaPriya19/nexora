import os

os.environ["GATEWAY_LOAD_DOTENV"] = "0"
os.environ["GATEWAY_SKIP_APP"] = "1"

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from app.core.config import Settings
from app.main import create_app


def make_settings(tmp_path: Path, **overrides: object) -> Settings:
    database = tmp_path / "gateway.db"
    values: dict[str, object] = {
        "database_url": f"sqlite+aiosqlite:///{database.as_posix()}",
        "cache_backend": "memory",
        "cache_enabled": True,
        "enabled_providers": "mock",
        "gateway_api_key": None,
        "groq_api_key": None,
        "gemini_api_key": None,
        "auto_create_schema": True,
        "retry_backoff_seconds": 0,
        "retry_backoff_max_seconds": 0,
        "retry_jitter_seconds": 0,
        "log_json": False,
        "log_level": "WARNING",
        "agent_timeout_seconds": 10,
        "request_timeout_seconds": 5,
        "results_dir": str((tmp_path / "results").as_posix()),
        "store_agent_tasks": True,
        "max_retries": 2,
    }
    values.update(overrides)
    return Settings(**values)


@asynccontextmanager
async def http_client(application: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Drive the ASGI app after its lifespan has opened the database and providers.

    The installed httpx release does not accept a lifespan argument on
    ASGITransport, so the FastAPI lifespan is entered explicitly.
    """
    transport = httpx.ASGITransport(app=application)
    async with application.router.lifespan_context(application):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http


@pytest.fixture
async def client(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    application = create_app(make_settings(tmp_path))
    async with http_client(application) as http:
        yield http
