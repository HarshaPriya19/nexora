"""Cache invalidation. This does not delete usage history."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

router = APIRouter(prefix="/v1", tags=["cache"])


@router.delete("/cache")
async def invalidate_cache(
    request: Request,
    model: str | None = Query(default=None, max_length=128),
) -> dict[str, int | str]:
    cache = request.app.state.container.cache
    if model:
        deleted = await cache.delete_prefix(f"gw:v1:{model}:")
        return {"scope": "model", "model": model, "deleted": deleted}
    deleted = await cache.clear()
    return {"scope": "all", "deleted": deleted}
