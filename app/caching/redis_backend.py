"""Redis cache.

Cache failures are raised as CacheError. The gateway catches that and serves
the request without a cache rather than failing a chat call because Redis blinked.
"""

from __future__ import annotations

from redis.asyncio import Redis
from redis.exceptions import RedisError


class CacheError(Exception):
    pass


class RedisCache:
    def __init__(self, url: str) -> None:
        self._redis = Redis.from_url(url, decode_responses=True)

    async def get(self, key: str) -> str | None:
        try:
            return await self._redis.get(key)
        except RedisError as exc:
            raise CacheError("redis get failed") from exc

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        try:
            await self._redis.set(key, value, ex=ttl_seconds)
        except RedisError as exc:
            raise CacheError("redis set failed") from exc

    async def delete_prefix(self, prefix: str) -> int:
        try:
            deleted = 0
            async for key in self._redis.scan_iter(match=f"{prefix}*"):
                deleted += await self._redis.delete(key)
            return deleted
        except RedisError as exc:
            raise CacheError("redis delete failed") from exc

    async def clear(self) -> int:
        return await self.delete_prefix("gw:v1:")

    async def ping(self) -> bool:
        try:
            return bool(await self._redis.ping())
        except RedisError as exc:
            raise CacheError("redis ping failed") from exc

    async def close(self) -> None:
        await self._redis.aclose()
