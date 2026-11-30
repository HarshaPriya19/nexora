"""Recent usage rows. Prompt text is not stored and cannot be returned."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.api.schemas.models import UsageListResponse, UsageRecordModel
from app.database.repositories import UsageRepository
from app.usage.pricing import micro_to_usd_string

router = APIRouter(prefix="/v1", tags=["usage"])


@router.get("/usage", response_model=UsageListResponse)
async def list_usage(
    request: Request,
    session: AsyncSession = Depends(get_session),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> UsageListResponse:
    repository = UsageRepository(session)
    rows = await repository.list_recent(limit=limit, offset=offset)
    return UsageListResponse(
        count=await repository.count(),
        requests=[
            UsageRecordModel(
                request_id=row.request_id,
                created_at=row.created_at,
                endpoint=row.endpoint,
                provider=row.provider,
                model=row.model,
                routed_model=row.routed_model,
                prompt_tokens=row.prompt_tokens,
                completion_tokens=row.completion_tokens,
                total_tokens=row.total_tokens,
                token_source=row.token_source,
                price_source=row.price_source,
                input_cost_usd=micro_to_usd_string(row.input_cost_micro_usd),
                output_cost_usd=micro_to_usd_string(row.output_cost_micro_usd),
                estimated_cost_usd=micro_to_usd_string(row.total_cost_micro_usd),
                cost_kind=row.cost_kind,
                latency_ms=row.latency_ms,
                cache_status=row.cache_status,
                retry_count=row.retry_count,
                fallback_used=row.fallback_used,
                success=row.success,
                error_code=row.error_code,
                routing_policy=row.routing_policy,
                routing_reason=row.routing_reason,
                task_category=row.task_category,
                complexity=row.complexity,
                billable=row.billable,
            )
            for row in rows
        ],
    )
