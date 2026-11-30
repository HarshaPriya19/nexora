"""Build a usage row from a finished gateway call."""

from __future__ import annotations

from app.database.models import UsageRecord, utcnow
from app.routing.models import RoutingDecision
from app.usage.pricing import CostQuote


def build_usage_record(
    *,
    request_id: str,
    endpoint: str,
    decision: RoutingDecision,
    served_provider: str,
    served_model: str,
    prompt_tokens: int,
    completion_tokens: int,
    token_source: str,
    quote: CostQuote,
    latency_ms: float,
    cache_status: str,
    retry_count: int,
    fallback_used: bool,
    success: bool,
    error_code: str | None,
) -> UsageRecord:
    billable = success and cache_status != "hit" and quote.cost_kind.startswith("computed_")
    return UsageRecord(
        request_id=request_id,
        created_at=utcnow(),
        endpoint=endpoint,
        provider=served_provider,
        model=served_model,
        routed_model=decision.model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
        token_source=token_source,
        price_source=quote.price_source,
        input_cost_micro_usd=quote.input_micro_usd,
        output_cost_micro_usd=quote.output_micro_usd,
        total_cost_micro_usd=quote.total_micro_usd,
        cost_kind=quote.cost_kind,
        latency_ms=latency_ms,
        cache_status=cache_status,
        retry_count=retry_count,
        fallback_used=fallback_used,
        success=success,
        error_code=error_code,
        routing_policy=decision.policy,
        routing_reason=decision.rationale,
        task_category=decision.task_category,
        complexity=decision.complexity,
        billable=billable,
    )
