"""SQLAlchemy models.

Chat prompts are intentionally absent. Usage rows describe a request without
storing the text that was sent to a model.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class UsageRecord(Base):
    __tablename__ = "usage_records"
    __table_args__ = (
        Index("ix_usage_created", "created_at"),
        Index("ix_usage_model", "model"),
        Index("ix_usage_provider", "provider"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    endpoint: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(128))
    routed_model: Mapped[str] = mapped_column(String(128))
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    token_source: Mapped[str] = mapped_column(String(32), default="none")
    price_source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    input_cost_micro_usd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_cost_micro_usd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_cost_micro_usd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_kind: Mapped[str] = mapped_column(String(64))
    latency_ms: Mapped[float] = mapped_column(Float, default=0)
    cache_status: Mapped[str] = mapped_column(String(16))
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    fallback_used: Mapped[bool] = mapped_column(Boolean, default=False)
    success: Mapped[bool] = mapped_column(Boolean, default=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    routing_policy: Mapped[str | None] = mapped_column(String(32), nullable=True)
    routing_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    task_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    complexity: Mapped[str | None] = mapped_column(String(16), nullable=True)
    billable: Mapped[bool] = mapped_column(Boolean, default=False)


class AgentRunRecord(Base):
    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True)
    request_id: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    task_sha256: Mapped[str] = mapped_column(String(64))
    task_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(128))
    policy: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32))
    final_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    step_count: Mapped[int] = mapped_column(Integer, default=0)
    tool_call_count: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[float] = mapped_column(Float, default=0)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_cost_micro_usd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_kind: Mapped[str] = mapped_column(String(64))
    token_source: Mapped[str] = mapped_column(String(32))
    price_source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    trace_json: Mapped[str] = mapped_column(Text, default="[]")


class EvaluationRunRecord(Base):
    __tablename__ = "evaluation_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    dataset_name: Mapped[str] = mapped_column(String(128))
    dataset_version: Mapped[str] = mapped_column(String(32))
    dataset_sha256: Mapped[str] = mapped_column(String(64))
    provider_mode: Mapped[str] = mapped_column(String(32))
    policies_json: Mapped[str] = mapped_column(Text)
    summary_json: Mapped[str] = mapped_column(Text)


class EvaluationResultRecord(Base):
    __tablename__ = "evaluation_results"
    __table_args__ = (Index("ix_eval_results_run_policy", "run_id", "policy"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("evaluation_runs.run_id", ondelete="CASCADE"))
    policy: Mapped[str] = mapped_column(String(32))
    task_id: Mapped[str] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(64))
    difficulty: Mapped[str] = mapped_column(String(32))
    passed: Mapped[bool] = mapped_column(Boolean)
    failure_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    answer_correct: Mapped[bool] = mapped_column(Boolean)
    tool_selection_correct: Mapped[bool] = mapped_column(Boolean)
    tool_arguments_correct: Mapped[bool] = mapped_column(Boolean)
    task_completed: Mapped[bool] = mapped_column(Boolean)
    execution_reliable: Mapped[bool] = mapped_column(Boolean)
    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(128))
    latency_ms: Mapped[float] = mapped_column(Float, default=0)
    total_cost_micro_usd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    details_json: Mapped[str] = mapped_column(Text, default="{}")
