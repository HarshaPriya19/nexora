"""In-memory description of one agent run before it is stored."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.routing.models import RoutingDecision


@dataclass
class AgentRunResult:
    run_id: str
    request_id: str
    status: str
    final_response: str | None
    error_code: str | None
    provider: str
    model: str
    policy: str
    decision: RoutingDecision
    step_count: int
    tool_call_count: int
    duration_ms: float
    prompt_tokens: int
    completion_tokens: int
    total_cost_micro_usd: int | None
    cost_kind: str
    token_source: str
    price_source: str | None
    trace: list[dict[str, object]] = field(default_factory=list)
    task_sha256: str = ""
    task_text: str | None = None
