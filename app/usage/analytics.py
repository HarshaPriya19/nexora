"""Aggregate usage rows.

Rates use explicit denominators:

- failure rate = failed rows / all rows
- fallback rate = rows with fallback / all rows
- cache hit rate = hits / (hits + misses). Bypassed requests are not in the denominator.
- cost sums only billable rows, so cache hits and failures do not look like spend
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import UsageRecord
from app.usage.pricing import micro_to_usd_string


@dataclass(frozen=True)
class Summary:
    requests: int
    successful_requests: int
    failed_requests: int
    failure_rate: str | None
    fallback_requests: int
    fallback_rate: str | None
    cache_hits: int
    cache_misses: int
    cache_bypasses: int
    cache_hit_rate: str | None
    billable_prompt_tokens: int
    billable_completion_tokens: int
    cached_prompt_tokens: int
    cached_completion_tokens: int
    total_estimated_cost_usd: str
    unpriced_requests: int
    average_latency_ms: float


@dataclass(frozen=True)
class GroupUsage:
    name: str
    requests: int
    billable_tokens: int
    estimated_cost_usd: str
    average_latency_ms: float
    failures: int


async def summarize(session: AsyncSession) -> Summary:
    statement = select(
        func.count(UsageRecord.id),
        func.coalesce(func.sum(case((UsageRecord.success.is_(True), 1), else_=0)), 0),
        func.coalesce(func.sum(case((UsageRecord.success.is_(False), 1), else_=0)), 0),
        func.coalesce(func.sum(case((UsageRecord.fallback_used.is_(True), 1), else_=0)), 0),
        func.coalesce(func.sum(case((UsageRecord.cache_status == "hit", 1), else_=0)), 0),
        func.coalesce(func.sum(case((UsageRecord.cache_status == "miss", 1), else_=0)), 0),
        func.coalesce(func.sum(case((UsageRecord.cache_status == "bypass", 1), else_=0)), 0),
        func.coalesce(
            func.sum(case((UsageRecord.billable.is_(True), UsageRecord.prompt_tokens), else_=0)),
            0,
        ),
        func.coalesce(
            func.sum(case((UsageRecord.billable.is_(True), UsageRecord.completion_tokens), else_=0)),
            0,
        ),
        func.coalesce(
            func.sum(case((UsageRecord.cache_status == "hit", UsageRecord.prompt_tokens), else_=0)),
            0,
        ),
        func.coalesce(
            func.sum(case((UsageRecord.cache_status == "hit", UsageRecord.completion_tokens), else_=0)),
            0,
        ),
        func.coalesce(
            func.sum(case((UsageRecord.billable.is_(True), UsageRecord.total_cost_micro_usd), else_=0)),
            0,
        ),
        func.coalesce(func.sum(case((UsageRecord.cost_kind == "unpriced", 1), else_=0)), 0),
        func.coalesce(func.avg(UsageRecord.latency_ms), 0),
    )
    row = (await session.execute(statement)).one()
    requests = int(row[0])
    hits = int(row[4])
    misses = int(row[5])
    eligible = hits + misses
    return Summary(
        requests=requests,
        successful_requests=int(row[1]),
        failed_requests=int(row[2]),
        failure_rate=_rate(int(row[2]), requests),
        fallback_requests=int(row[3]),
        fallback_rate=_rate(int(row[3]), requests),
        cache_hits=hits,
        cache_misses=misses,
        cache_bypasses=int(row[6]),
        cache_hit_rate=_rate(hits, eligible),
        billable_prompt_tokens=int(row[7]),
        billable_completion_tokens=int(row[8]),
        cached_prompt_tokens=int(row[9]),
        cached_completion_tokens=int(row[10]),
        total_estimated_cost_usd=micro_to_usd_string(int(row[11])) or "0",
        unpriced_requests=int(row[12]),
        average_latency_ms=round(float(row[13]), 3),
    )


async def grouped(session: AsyncSession, column: str) -> list[GroupUsage]:
    target = UsageRecord.model if column == "model" else UsageRecord.provider
    statement = (
        select(
            target,
            func.count(UsageRecord.id),
            func.coalesce(
                func.sum(
                    case(
                        (
                            UsageRecord.billable.is_(True),
                            UsageRecord.prompt_tokens + UsageRecord.completion_tokens,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(case((UsageRecord.billable.is_(True), UsageRecord.total_cost_micro_usd), else_=0)),
                0,
            ),
            func.coalesce(func.avg(UsageRecord.latency_ms), 0),
            func.coalesce(func.sum(case((UsageRecord.success.is_(False), 1), else_=0)), 0),
        )
        .group_by(target)
        .order_by(target)
    )
    rows = (await session.execute(statement)).all()
    return [
        GroupUsage(
            name=str(row[0]),
            requests=int(row[1]),
            billable_tokens=int(row[2]),
            estimated_cost_usd=micro_to_usd_string(int(row[3])) or "0",
            average_latency_ms=round(float(row[4]), 3),
            failures=int(row[5]),
        )
        for row in rows
    ]


def _rate(numerator: int, denominator: int) -> str | None:
    if denominator == 0:
        return None
    value = (Decimal(numerator) / Decimal(denominator)).quantize(
        Decimal("0.000001"),
        rounding=ROUND_HALF_UP,
    )
    return format(value, "f")
