"""HTTP schemas.

Money is a decimal string. JSON numbers are binary floats, and these amounts
are too small for that to be a safe wire format.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    message: str
    type: str
    code: str
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str = Field(min_length=1, max_length=32_000)


class ChatCompletionRequest(BaseModel):
    model: str | None = None
    messages: list[ChatMessage] = Field(min_length=1, max_length=100)
    temperature: float = Field(default=0, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1, le=8192)
    stream: bool = False
    routing_policy: Literal["cost", "quality", "balanced"] | None = None
    cache: bool | None = None


class RouteRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=100)
    routing_policy: Literal["cost", "quality", "balanced"] | None = None
    model: str | None = None


class ReliabilityEventModel(BaseModel):
    event: str
    provider: str | None = None
    model: str | None = None
    attempt: int | None = None
    status_code: int | None = None
    detail: str | None = None


class RoutingMeta(BaseModel):
    provider: str
    model: str
    tier: str
    policy: str
    task_category: str
    complexity: str
    rationale: str
    decided_at: datetime
    signals: list[str]


class UsageInfo(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class GatewayMeta(BaseModel):
    request_id: str
    served_provider: str
    served_model: str
    cache_status: str
    cache_reason: str
    retry_count: int
    fallback_used: bool
    latency_ms: float
    token_source: str
    price_source: str | None
    cost_kind: str
    estimated_cost_usd: str | None
    input_cost_usd: str | None
    output_cost_usd: str | None
    accounting_status: str
    routing: RoutingMeta
    reliability_events: list[ReliabilityEventModel]


class Choice(BaseModel):
    index: int = 0
    message: ChatMessage
    finish_reason: str = "stop"


class ChatCompletionResponse(BaseModel):
    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    choices: list[Choice]
    usage: UsageInfo
    gateway: GatewayMeta


class RouteResponse(BaseModel):
    routing: RoutingMeta


class ModelCard(BaseModel):
    id: str
    provider: str
    tier: str
    enabled: bool
    configured: bool
    context_window: int
    supports_tools: bool
    price_source: str | None = None
    unavailable_reason: str | None = None


class UsageRecordModel(BaseModel):
    request_id: str
    created_at: datetime
    endpoint: str
    provider: str
    model: str
    routed_model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    token_source: str
    price_source: str | None
    input_cost_usd: str | None
    output_cost_usd: str | None
    estimated_cost_usd: str | None
    cost_kind: str
    latency_ms: float
    cache_status: str
    retry_count: int
    fallback_used: bool
    success: bool
    error_code: str | None
    routing_policy: str | None
    routing_reason: str | None
    task_category: str | None
    complexity: str | None
    billable: bool


class UsageListResponse(BaseModel):
    requests: list[UsageRecordModel]
    count: int


class AgentRunRequest(BaseModel):
    task: str = Field(min_length=1, max_length=4_000)
    routing_policy: Literal["cost", "quality", "balanced"] | None = None
    model: str | None = None


class AgentRunResponse(BaseModel):
    run_id: str
    request_id: str
    status: str
    final_response: str | None
    error_code: str | None
    provider: str
    model: str
    policy: str
    routing: RoutingMeta
    step_count: int
    tool_call_count: int
    duration_ms: float
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: str | None
    cost_kind: str
    token_source: str
    price_source: str | None
    trace: list[dict[str, object]]


class EvaluationRequest(BaseModel):
    policies: list[Literal["cost", "quality", "balanced"]] = Field(
        default_factory=lambda: ["cost", "quality", "balanced"]
    )
    limit: int | None = Field(default=None, ge=1, le=100)
    require_mock: bool = True
