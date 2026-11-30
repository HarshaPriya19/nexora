"""Aggregates computed from usage rows."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.usage.analytics import grouped, summarize

router = APIRouter(prefix="/v1/analytics", tags=["analytics"])


@router.get("/summary")
async def summary(session: AsyncSession = Depends(get_session)) -> dict[str, object]:
    return asdict(await summarize(session))


@router.get("/models")
async def models(session: AsyncSession = Depends(get_session)) -> dict[str, object]:
    return {
        "models": [asdict(item) for item in await grouped(session, "model")],
        "providers": [asdict(item) for item in await grouped(session, "provider")],
    }


@router.get("/costs")
async def costs(session: AsyncSession = Depends(get_session)) -> dict[str, object]:
    overview = await summarize(session)
    by_model = await grouped(session, "model")
    return {
        "total_estimated_cost_usd": overview.total_estimated_cost_usd,
        "unpriced_requests": overview.unpriced_requests,
        "billable_prompt_tokens": overview.billable_prompt_tokens,
        "billable_completion_tokens": overview.billable_completion_tokens,
        "models": [
            {
                "model": item.name,
                "requests": item.requests,
                "billable_tokens": item.billable_tokens,
                "estimated_cost_usd": item.estimated_cost_usd,
            }
            for item in by_model
        ],
    }
