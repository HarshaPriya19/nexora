"""Bounded agent loop.

Routing happens once, on the original task. Later tool observations are not
sent back through the router. Re-routing would let the growing transcript
change the model in the middle of a task and would make the benchmark
impossible to explain.

The loop stops on a final answer, a repeated tool call, the tool-call limit,
the step limit, invalid protocol twice, or the task timeout.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.protocol import (
    FinalAction,
    ProtocolError,
    ToolCallAction,
    build_system_prompt,
    parse_action,
)
from app.agents.tools.base import ToolRegistry
from app.agents.traces import AgentRunResult
from app.core.config import Settings
from app.database.models import AgentRunRecord, utcnow
from app.database.repositories import AgentRunRepository
from app.routing.engine import RoutingEngine
from app.services.gateway import GatewayService


class AgentExecutor:
    def __init__(
        self,
        *,
        gateway: GatewayService,
        router: RoutingEngine,
        tools: ToolRegistry,
        settings: Settings,
    ) -> None:
        self.gateway = gateway
        self.router = router
        self.tools = tools
        self.settings = settings
        self.system_prompt = build_system_prompt(tools.instructions())

    async def run(
        self,
        *,
        session: AsyncSession,
        task: str,
        policy: str,
        model: str | None,
        request_id: str | None = None,
    ) -> AgentRunResult:
        started = time.perf_counter()
        request_id = request_id or str(uuid4())
        decision = self.router.decide(policy=policy, text=task, explicit_model=model)
        messages: list[dict[str, str]] = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": task},
        ]
        trace: list[dict[str, object]] = []
        seen: set[str] = set()
        tool_calls = 0
        invalid_replies = 0
        prompt_tokens = 0
        completion_tokens = 0
        cost_micro = 0
        cost_known = True
        token_sources: list[str] = []
        price_source: str | None = None
        status = "failed"
        final: str | None = None
        error_code: str | None = None
        steps = 0
        try:
            async with asyncio.timeout(self.settings.agent_timeout_seconds):
                for step in range(1, self.settings.agent_max_steps + 1):
                    steps = step
                    result = await self.gateway.complete(
                        session=session,
                        messages=messages,
                        policy=decision.policy,
                        model=decision.model,
                        temperature=0,
                        max_tokens=400,
                        cache=False,
                        endpoint="agent",
                        request_id=f"{request_id}-{step}",
                        pinned=decision,
                    )
                    prompt_tokens += result.prompt_tokens
                    completion_tokens += result.completion_tokens
                    token_sources.append(result.token_source)
                    price_source = result.quote.price_source
                    if result.quote.total_micro_usd is None:
                        cost_known = False
                    elif cost_known:
                        cost_micro += result.quote.total_micro_usd
                    trace.append(
                        {
                            "type": "model",
                            "provider": result.served_provider,
                            "model": result.served_model,
                            "text": result.text[:2000],
                        }
                    )
                    try:
                        action = parse_action(result.text)
                    except ProtocolError:
                        invalid_replies += 1
                        trace.append({"type": "invalid_protocol"})
                        if invalid_replies >= 2:
                            error_code = "invalid_protocol"
                            break
                        messages.append(
                            {
                                "role": "user",
                                "content": "Reply with one protocol JSON object.",
                            }
                        )
                        continue
                    if isinstance(action, FinalAction):
                        final = action.answer
                        status = "completed"
                        error_code = None
                        break
                    if isinstance(action, ToolCallAction):
                        signature = json.dumps(
                            {"name": action.name, "arguments": action.arguments},
                            sort_keys=True,
                            default=str,
                        )
                        if signature in seen:
                            error_code = "repeated_tool_call"
                            trace.append(_tool_trace(action.name, action.arguments, False, "repeated_tool_call", ""))
                            break
                        seen.add(signature)
                        if tool_calls + 1 > self.settings.agent_max_tool_calls:
                            error_code = "max_tool_calls"
                            break
                        tool_calls += 1
                        tool_result = self.tools.run(action.name, action.arguments)
                        trace.append(
                            _tool_trace(
                                action.name,
                                action.arguments,
                                tool_result.ok,
                                tool_result.error_code,
                                tool_result.content,
                            )
                        )
                        messages.append({"role": "assistant", "content": result.text})
                        messages.append({"role": "tool", "content": tool_result.content})
                        continue
                else:
                    error_code = "max_steps"
        except TimeoutError:
            error_code = "timeout"
            status = "failed"
        duration_ms = (time.perf_counter() - started) * 1000
        if cost_known and token_sources:
            total_cost: int | None = cost_micro
            if any(source != "actual" for source in token_sources):
                cost_kind = "computed_from_estimated_tokens"
            else:
                cost_kind = "computed_from_provider_tokens"
            token_source = "actual" if cost_kind.endswith("provider_tokens") else "estimated"
        elif not token_sources:
            total_cost = 0
            cost_kind = "not_charged"
            token_source = "none"
        else:
            total_cost = None
            cost_kind = "unpriced"
            token_source = "estimated" if "estimated" in token_sources else "actual"
        task_hash = hashlib.sha256(task.encode()).hexdigest()
        run = AgentRunResult(
            run_id=str(uuid4()),
            request_id=request_id,
            status=status,
            final_response=final,
            error_code=error_code,
            provider=decision.provider,
            model=decision.model,
            policy=decision.policy,
            decision=decision,
            step_count=steps,
            tool_call_count=tool_calls,
            duration_ms=round(duration_ms, 3),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_cost_micro_usd=total_cost,
            cost_kind=cost_kind,
            token_source=token_source,
            price_source=price_source,
            trace=trace,
            task_sha256=task_hash,
            task_text=task if self.settings.store_agent_tasks else None,
        )
        await AgentRunRepository(session).add(_record(run))
        return run


def _tool_trace(
    name: str,
    arguments: dict[str, object],
    ok: bool,
    error_code: str | None,
    content: str,
) -> dict[str, object]:
    return {
        "type": "tool_call",
        "name": name,
        "arguments": arguments,
        "ok": ok,
        "error_code": error_code,
        "content": content,
    }


def _record(run: AgentRunResult) -> AgentRunRecord:
    return AgentRunRecord(
        run_id=run.run_id,
        request_id=run.request_id,
        created_at=utcnow(),
        task_sha256=run.task_sha256,
        task_text=run.task_text,
        provider=run.provider,
        model=run.model,
        policy=run.policy,
        status=run.status,
        final_response=run.final_response,
        error_code=run.error_code,
        step_count=run.step_count,
        tool_call_count=run.tool_call_count,
        duration_ms=run.duration_ms,
        prompt_tokens=run.prompt_tokens,
        completion_tokens=run.completion_tokens,
        total_cost_micro_usd=run.total_cost_micro_usd,
        cost_kind=run.cost_kind,
        token_source=run.token_source,
        price_source=run.price_source,
        trace_json=json.dumps(run.trace, sort_keys=True, default=str),
    )
