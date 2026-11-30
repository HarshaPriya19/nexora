"""Shared helpers for route modules."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthenticationError, NotReadyError
from app.core.security import bearer_matches
from app.services.wiring import AppContainer


def container_from(request: Request) -> AppContainer:
    container = getattr(request.app.state, "container", None)
    if container is None:
        raise NotReadyError("Application container is not ready")
    return container


def require_api_key(request: Request) -> None:
    settings = request.app.state.settings
    expected = settings.gateway_api_key
    if not expected:
        return
    if not bearer_matches(request.headers.get("authorization", ""), expected):
        raise AuthenticationError()


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = container_from(request).session_factory
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
