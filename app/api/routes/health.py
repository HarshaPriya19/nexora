"""Liveness and readiness.

`/health` means the process can answer. `/ready` means the database accepts a
query and the configured cache answers a ping. Chat traffic is still refused
by the handlers when they cannot record usage.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from sqlalchemy import text

from app.api.dependencies import container_from
from app.core.exceptions import NotReadyError

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request) -> dict[str, str]:
    container = container_from(request)
    try:
        async with container.session_factory() as session:
            await session.execute(text("SELECT 1"))
        if not await container.cache.ping():
            raise NotReadyError("cache ping failed")
    except NotReadyError:
        raise
    except Exception as exc:
        raise NotReadyError("database or cache is unavailable") from exc
    return {"status": "ready"}
