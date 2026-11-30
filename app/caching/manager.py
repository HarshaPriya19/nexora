"""Cache backend selection."""

from __future__ import annotations

from typing import Protocol

from app.caching.memory import MemoryCache
from app.caching.redis_backend import RedisCache
from app.core.config import Settings


class Cache(Protocol):
    async def get(self, key: str) -> str | None: ...

    async def set(self, key: str, value: str, ttl_seconds: int) -> None: ...

    async def delete_prefix(self, prefix: str) -> int: ...

    async def clear(self) -> int: ...

    async def ping(self) -> bool: ...

    async def close(self) -> None: ...


def build_cache(settings: Settings) -> Cache:
    backend = settings.resolved_cache_backend()
    if backend == "memory":
        return MemoryCache()
    if backend == "redis":
        if not settings.redis_url:
            raise ValueError("CACHE_BACKEND=redis requires REDIS_URL")
        return RedisCache(settings.redis_url)
    raise ValueError(f"Unknown cache backend '{backend}'")
