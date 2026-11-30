"""Run the fixed dataset under more than one routing policy.

Each task is routed once from its original text. The runner does not mix a
mock arm with a live arm in the same report.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.executor import AgentExecutor
from app.database.models import EvaluationResultRecord, EvaluationRunRecord, utcnow
from app.database.repositories import EvaluationRepository
from app.evaluation.dataset import Dataset
from app.evaluation.evaluators import TaskScore, score_task
from app.evaluation.metrics import cost_reduction, nearest_rank, ratio
from app.usage.pricing import micro_to_usd_string

MOCK_WARNING = (
    "Results were produced by the mock provider fixture. Pass rates measure that "
    "fixture and this router's rules, not a live LLM. Do not combine these numbers "
    "with a live-provider run."
)
LIVE_WARNING = (
    "Results were produced by configured live or local providers. Token prices come "
    "from the pricing file. A null price stays unpriced and is not treated as zero."
)


@dataclass
class PolicyReport:
    policy: str
    tasks: int
    passed: int
    pass_rate: str | None
    total_cost_micro_usd: int | None
    total_cost_usd: str | None
    average_cost_usd: str | None
    average_latency_ms: float
    p95_latency_ms: float
    tool_selection_accuracy: str | None
    tool_execution_success_rate: str | None
    failure_rate: str | None
    failed_task_ids: list[str]
    failure_categories: dict[str, int]
    category_pass_rates: dict[str, dict[str, object]]
    model_usage: dict[str, int]
    scores: list[TaskScore] = field(default_factory=list)

    def to_dict(self, *, include_tasks: bool) -> dict[str, object]:
        payload: dict[str, object] = {
            "policy": self.policy,
            "tasks": self.tasks,
            "passed": self.passed,
            "pass_rate": self.pass_rate,
            "total_cost_micro_usd": self.total_cost_micro_usd,
            "total_cost_usd": self.total_cost_usd,
            "average_cost_usd": self.average_cost_usd,
            "average_latency_ms": self.average_latency_ms,
            "p95_latency_ms": self.p95_latency_ms,
            "tool_selection_accuracy": self.tool_selection_accuracy,
            "tool_execution_success_rate": self.tool_execution_success_rate,
            "failure_rate": self.failure_rate,
            "failed_task_ids": self.failed_task_ids,
            "failure_categories": self.failure_categories,
            "category_pass_rates": self.category_pass_rates,
            "model_usage": self.model_usage,
        }
        if include_tasks:
            payload["task_results"] = [_score_dict(score) for score in self.scores]
        return payload


@dataclass
class Comparison:
    run_id: str
    dataset_name: str
    dataset_version: str
    dataset_sha256: str
    provider_mode: str
    warning: str
    policies: list[PolicyReport]
    cost_reduction_vs_strong: str | None
    pass_rate_delta_vs_cheap: str | None

    def to_dict(self, *, include_tasks: bool = True) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "dataset_name": self.dataset_name,
            "dataset_version": self.dataset_version,
            "dataset_sha256": self.dataset_sha256,
            "provider_mode": self.provider_mode,
            "warning": self.warning,
            "measurement": {
                "quality": "deterministic checks against the fixed dataset",
                "cost": "sum of per-task ledger costs for that policy",
                "latency": "wall-clock duration of each agent run on this process",
                "latency_percentile": "nearest-rank p95",
            },
            "policies": [policy.to_dict(include_tasks=include_tasks) for policy in self.policies],
            "comparison": {
                "intelligent_policy": "balanced",
                "quality_baseline_policy": "quality",
                "cost_baseline_policy": "cost",
                "cost_reduction_vs_strong": self.cost_reduction_vs_strong,
                "pass_rate_delta_vs_cheap": self.pass_rate_delta_vs_cheap,
            },
        }


async def run_comparison(
    *,
    agent: AgentExecutor,
    session: AsyncSession,
    dataset: Dataset,
    policies: list[str],
    limit: int | None = None,
    require_mock: bool = True,
) -> Comparison:
    if not policies:
        raise ValueError("At least one routing policy is required")
    tasks = dataset.tasks if limit is None else dataset.tasks[:limit]
    if not tasks:
        raise ValueError("The dataset selection is empty")
    reports = []
    for policy in policies:
        scores: list[TaskScore] = []
        for task in tasks:
            run = await agent.run(
                session=session,
                task=str(task["input"]),
                policy=policy,
                model=None,
                request_id=str(uuid4()),
            )
            scores.append(score_task(task, run))
        reports.append(_summarize(policy, scores))
    mode = _provider_mode(reports)
    if mode == "mixed":
        raise ValueError("Refusing to publish a report that mixes mock and live providers")
    if require_mock and mode != "mock":
        raise ValueError("This run was not mock-only. Re-run with live comparison explicitly enabled.")
    return Comparison(
        run_id=str(uuid4()),
        dataset_name=dataset.name,
        dataset_version=dataset.version,
        dataset_sha256=dataset.sha256,
        provider_mode=mode,
        warning=MOCK_WARNING if mode == "mock" else LIVE_WARNING,
        policies=reports,
        cost_reduction_vs_strong=_reduction(reports, "quality", "balanced"),
        pass_rate_delta_vs_cheap=_pass_delta(reports),
    )


async def persist_comparison(session: AsyncSession, comparison: Comparison) -> None:
    repository = EvaluationRepository(session)
    await repository.add_run(
        EvaluationRunRecord(
            run_id=comparison.run_id,
            created_at=utcnow(),
            dataset_name=comparison.dataset_name,
            dataset_version=comparison.dataset_version,
            dataset_sha256=comparison.dataset_sha256,
            provider_mode=comparison.provider_mode,
            policies_json=json.dumps([policy.policy for policy in comparison.policies]),
            summary_json=json.dumps(comparison.to_dict(include_tasks=False), sort_keys=True),
        )
    )
    rows: list[EvaluationResultRecord] = []
    for policy in comparison.policies:
        for score in policy.scores:
            rows.append(
                EvaluationResultRecord(
                    run_id=comparison.run_id,
                    policy=policy.policy,
                    task_id=score.task_id,
                    category=score.category,
                    difficulty=score.difficulty,
                    passed=score.passed,
                    failure_category=score.failure_category,
                    answer_correct=score.answer_correct,
                    tool_selection_correct=score.tool_selection_correct,
                    tool_arguments_correct=score.tool_arguments_correct,
                    task_completed=score.task_completed,
                    execution_reliable=score.execution_reliable,
                    provider=score.provider,
                    model=score.model,
                    latency_ms=score.latency_ms,
                    total_cost_micro_usd=score.total_cost_micro_usd,
                    prompt_tokens=score.prompt_tokens,
                    completion_tokens=score.completion_tokens,
                    details_json=json.dumps(
                        {
                            "actual_answer": score.actual_answer,
                            "actual_tools": score.actual_tools,
                            "error_code": score.error_code,
                        },
                        sort_keys=True,
                    ),
                )
            )
    await repository.add_results(rows)
    await repository.commit()


def _summarize(policy: str, scores: list[TaskScore]) -> PolicyReport:
    passed = sum(1 for score in scores if score.passed)
    failures = len(scores) - passed
    costs = [score.total_cost_micro_usd for score in scores]
    total_cost = None if any(cost is None for cost in costs) else sum(cost or 0 for cost in costs)
    latencies = [score.latency_ms for score in scores]
    tool_hits = sum(1 for score in scores if score.tool_selection_correct)
    tool_calls = sum(score.tool_calls for score in scores)
    tool_successes = sum(score.tool_successes for score in scores)
    categories: dict[str, list[int]] = {}
    for score in scores:
        bucket = categories.setdefault(score.category, [0, 0])
        bucket[1] += 1
        bucket[0] += int(score.passed)
    failure_categories = Counter(score.failure_category for score in scores if score.failure_category)
    return PolicyReport(
        policy=policy,
        tasks=len(scores),
        passed=passed,
        pass_rate=ratio(passed, len(scores)),
        total_cost_micro_usd=total_cost,
        total_cost_usd=micro_to_usd_string(total_cost),
        average_cost_usd=_average_cost(total_cost, len(scores)),
        average_latency_ms=round(sum(latencies) / len(latencies), 3),
        p95_latency_ms=round(nearest_rank(latencies, 95), 3),
        tool_selection_accuracy=ratio(tool_hits, len(scores)),
        tool_execution_success_rate=ratio(tool_successes, tool_calls),
        failure_rate=ratio(failures, len(scores)),
        failed_task_ids=[score.task_id for score in scores if not score.passed],
        failure_categories=dict(sorted(failure_categories.items())),
        category_pass_rates={
            name: {
                "passed": counts[0],
                "tasks": counts[1],
                "pass_rate": ratio(counts[0], counts[1]),
            }
            for name, counts in sorted(categories.items())
        },
        model_usage=dict(sorted(Counter(score.model for score in scores).items())),
        scores=scores,
    )


def _average_cost(total_micro: int | None, tasks: int) -> str | None:
    if total_micro is None or tasks == 0:
        return None
    average_micro = (Decimal(total_micro) / Decimal(tasks)).quantize(
        Decimal("1"),
        rounding=ROUND_HALF_UP,
    )
    return micro_to_usd_string(int(average_micro))


def _provider_mode(reports: list[PolicyReport]) -> str:
    providers = {score.provider for report in reports for score in report.scores}
    if not providers:
        return "unknown"
    if providers == {"mock"}:
        return "mock"
    if "mock" in providers:
        return "mixed"
    return "live"


def _reduction(reports: list[PolicyReport], baseline: str, other: str) -> str | None:
    found = {report.policy: report for report in reports}
    if baseline not in found or other not in found:
        return None
    base_cost = found[baseline].total_cost_micro_usd
    other_cost = found[other].total_cost_micro_usd
    if base_cost is None or other_cost is None:
        return None
    return cost_reduction(base_cost, other_cost)


def _pass_delta(reports: list[PolicyReport]) -> str | None:
    found = {report.policy: report for report in reports}
    if "balanced" not in found or "cost" not in found:
        return None
    return ratio(found["balanced"].passed - found["cost"].passed, found["balanced"].tasks)


def _score_dict(score: TaskScore) -> dict[str, object]:
    return {
        "task_id": score.task_id,
        "category": score.category,
        "passed": score.passed,
        "failure_category": score.failure_category,
        "model": score.model,
        "provider": score.provider,
        "answer_correct": score.answer_correct,
        "tool_selection_correct": score.tool_selection_correct,
        "tool_arguments_correct": score.tool_arguments_correct,
        "execution_reliable": score.execution_reliable,
        "latency_ms": score.latency_ms,
        "total_cost_micro_usd": score.total_cost_micro_usd,
        "actual_tools": score.actual_tools,
        "actual_answer": score.actual_answer,
        "error_code": score.error_code,
    }
