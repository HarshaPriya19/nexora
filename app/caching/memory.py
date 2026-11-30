"""Process-local cache.

Used when Redis is not configured. Entries disappear when the process exits,
and they are not shared by multiple workers.
"""

from __future__ import annotations

import time
from collections.abc import Callable


class MemoryCache:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._values: dict[str, tuple[float, str]] = {}

    async def get(self, key: str) -> str | None:
        item = self._values.get(key)
        if item is None:
            return None
        expires_at, value = item
        if expires_at <= self._clock():
            self._values.pop(key, None)
            return None
        return value

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._values[key] = (self._clock() + ttl_seconds, value)

    async def delete_prefix(self, prefix: str) -> int:
        keys = [key for key in self._values if key.startswith(prefix)]
        for key in keys:
            del self._values[key]
        return len(keys)

    async def clear(self) -> int:
        count = len(self._values)
        self._values.clear()
        return count

    async def ping(self) -> bool:
        return True

    async def close(self) -> None:
        return None
