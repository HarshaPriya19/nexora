"""OpenAI-shaped chat endpoint and a routing dry-run."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.api.schemas.models import (
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatMessage,
    Choice,
    GatewayMeta,
    ReliabilityEventModel,
    RouteRequest,
    RouteResponse,
    RoutingMeta,
    UsageInfo,
)
from app.core.exceptions import BadRequestError
from app.routing.models import RoutingDecision
from app.services.gateway import GatewayResult
from app.usage.pricing import micro_to_usd_string

router = APIRouter(prefix="/v1", tags=["chat"])


@router.post("/chat/completions", response_model=ChatCompletionResponse)
async def chat_completions(
    body: ChatCompletionRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> ChatCompletionResponse:
    if body.stream:
        raise BadRequestError("Streaming is not implemented", code="streaming_not_supported")
    container = request.app.state.container
    result = await container.gateway.complete(
        session=session,
        messages=[message.model_dump() for message in body.messages],
        policy=body.routing_policy,
        model=body.model,
        temperature=body.temperature,
        max_tokens=body.max_tokens,
        cache=body.cache,
        endpoint="chat",
        request_id=request.state.request_id,
    )
    request.state.cache_status = result.cache_status
    return _chat_response(result)


@router.post("/route", response_model=RouteResponse)
async def route_request(body: RouteRequest, request: Request) -> RouteResponse:
    container = request.app.state.container
    policy = body.routing_policy or container.settings.default_routing_policy
    try:
        decision = container.router.decide(
            policy=policy,
            messages=[message.model_dump() for message in body.messages],
            explicit_model=body.model,
        )
    except ValueError as exc:
        raise BadRequestError(str(exc), code="routing_error") from exc
    return RouteResponse(routing=_routing(decision))


def _chat_response(result: GatewayResult) -> ChatCompletionResponse:
    return ChatCompletionResponse(
        id=result.request_id,
        created=int(time.time()),
        model=result.served_model,
        choices=[
            Choice(
                message=ChatMessage(role="assistant", content=result.text or " "),
                finish_reason="stop",
            )
        ],
        usage=UsageInfo(
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            total_tokens=result.prompt_tokens + result.completion_tokens,
        ),
        gateway=GatewayMeta(
            request_id=result.request_id,
            served_provider=result.served_provider,
            served_model=result.served_model,
            cache_status=result.cache_status,
            cache_reason=result.cache_reason,
            retry_count=result.retry_count,
            fallback_used=result.fallback_used,
            latency_ms=result.latency_ms,
            token_source=result.token_source,
            price_source=result.quote.price_source,
            cost_kind=result.quote.cost_kind,
            estimated_cost_usd=micro_to_usd_string(result.quote.total_micro_usd),
            input_cost_usd=micro_to_usd_string(result.quote.input_micro_usd),
            output_cost_usd=micro_to_usd_string(result.quote.output_micro_usd),
            accounting_status=result.accounting_status,
            routing=_routing(result.decision),
            reliability_events=[
                ReliabilityEventModel(
                    event=event.event,
                    provider=event.provider,
                    model=event.model,
                    attempt=event.attempt,
                    status_code=event.status_code,
                    detail=event.detail,
                )
                for event in result.events
            ],
        ),
    )


def _routing(decision: RoutingDecision) -> RoutingMeta:
    return RoutingMeta(
        provider=decision.provider,
        model=decision.model,
        tier=decision.tier,
        policy=decision.policy,
        task_category=decision.task_category,
        complexity=decision.complexity,
        rationale=decision.rationale,
        decided_at=decision.decided_at,
        signals=list(decision.signals),
    )
