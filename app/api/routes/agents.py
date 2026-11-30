"""Agent runs. The task text is stored only when STORE_AGENT_TASKS is true."""

from __future__ import annotations

import json
from datetime import UTC

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.api.routes.chat import _routing
from app.api.schemas.models import AgentRunRequest, AgentRunResponse
from app.core.exceptions import NotFoundError
from app.database.repositories import AgentRunRepository
from app.usage.pricing import micro_to_usd_string

router = APIRouter(prefix="/v1/agents", tags=["agents"])


@router.post("/run", response_model=AgentRunResponse)
async def run_agent(
    body: AgentRunRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> AgentRunResponse:
    container = request.app.state.container
    policy = body.routing_policy or container.settings.default_routing_policy
    result = await container.agent.run(
        session=session,
        task=body.task,
        policy=policy,
        model=body.model,
        request_id=request.state.request_id,
    )
    return _response(result)


@router.get("/{run_id}", response_model=AgentRunResponse)
async def get_agent_run(
    run_id: str,
    session: AsyncSession = Depends(get_session),
) -> AgentRunResponse:
    row = await AgentRunRepository(session).get(run_id)
    if row is None:
        raise NotFoundError(f"Agent run '{run_id}' was not found")
    trace = json.loads(row.trace_json)
    return AgentRunResponse(
        run_id=row.run_id,
        request_id=row.request_id,
        status=row.status,
        final_response=row.final_response,
        error_code=row.error_code,
        provider=row.provider,
        model=row.model,
        policy=row.policy,
        routing=_routing_from_policy(row.policy, row.provider, row.model),
        step_count=row.step_count,
        tool_call_count=row.tool_call_count,
        duration_ms=row.duration_ms,
        prompt_tokens=row.prompt_tokens,
        completion_tokens=row.completion_tokens,
        estimated_cost_usd=micro_to_usd_string(row.total_cost_micro_usd),
        cost_kind=row.cost_kind,
        token_source=row.token_source,
        price_source=row.price_source,
        trace=trace if isinstance(trace, list) else [],
    )


def _response(result) -> AgentRunResponse:
    return AgentRunResponse(
        run_id=result.run_id,
        request_id=result.request_id,
        status=result.status,
        final_response=result.final_response,
        error_code=result.error_code,
        provider=result.provider,
        model=result.model,
        policy=result.policy,
        routing=_routing(result.decision),
        step_count=result.step_count,
        tool_call_count=result.tool_call_count,
        duration_ms=result.duration_ms,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        estimated_cost_usd=micro_to_usd_string(result.total_cost_micro_usd),
        cost_kind=result.cost_kind,
        token_source=result.token_source,
        price_source=result.price_source,
        trace=result.trace,
    )


def _routing_from_policy(policy: str, provider: str, model: str):
    """Stored runs keep the routing rationale on usage rows, not a second copy here.

    The GET view still names the model that was pinned for the run.
    """

    from datetime import datetime

    from app.api.schemas.models import RoutingMeta

    return RoutingMeta(
        provider=provider,
        model=model,
        tier="unknown",
        policy=policy,
        task_category="stored_run",
        complexity="unknown",
        rationale="Stored agent run. The original rationale is on the usage rows for this request id.",
        decided_at=datetime.now(UTC),
        signals=[],
    )
