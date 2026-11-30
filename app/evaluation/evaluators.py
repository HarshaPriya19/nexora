"""Deterministic scoring for one agent run.

Pass means every dimension is true: the answer matches, the tool sequence
matches, the arguments match, the task objective is therefore complete, and
the run finished inside its limits. A wrong tool is not rescued by a lucky
final answer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from app.agents.traces import AgentRunResult

_LIMITS = {"max_steps", "max_tool_calls", "timeout", "repeated_tool_call"}


@dataclass(frozen=True)
class TaskScore:
    task_id: str
    category: str
    difficulty: str
    passed: bool
    failure_category: str | None
    answer_correct: bool
    tool_selection_correct: bool
    tool_arguments_correct: bool
    task_completed: bool
    execution_reliable: bool
    provider: str
    model: str
    latency_ms: float
    total_cost_micro_usd: int | None
    prompt_tokens: int
    completion_tokens: int
    actual_answer: str | None
    actual_tools: list[str]
    tool_calls: int
    tool_successes: int
    error_code: str | None


def score_task(task: dict[str, object], run: AgentRunResult) -> TaskScore:
    tool_steps = [step for step in run.trace if step.get("type") == "tool_call"]
    actual_tools = [str(step.get("name")) for step in tool_steps]
    expected_tools = [str(name) for name in task["expected_tools"]]  # type: ignore[index]
    tool_selection = actual_tools == expected_tools
    arguments_ok = _arguments_match(task["expected_arguments"], tool_steps)  # type: ignore[arg-type]
    answer_ok = answers_match(
        str(task["expected_answer"]),
        run.final_response,
        str(task["answer_match"]),
    )
    reliable = run.status == "completed" and run.error_code is None
    completed = answer_ok and tool_selection and arguments_ok
    passed = completed and reliable
    successes = sum(1 for step in tool_steps if step.get("ok") is True)
    return TaskScore(
        task_id=str(task["id"]),
        category=str(task["category"]),
        difficulty=str(task["difficulty"]),
        passed=passed,
        failure_category=None
        if passed
        else _failure(reliable, tool_selection, arguments_ok, answer_ok, run.error_code),
        answer_correct=answer_ok,
        tool_selection_correct=tool_selection,
        tool_arguments_correct=arguments_ok,
        task_completed=completed,
        execution_reliable=reliable,
        provider=run.provider,
        model=run.model,
        latency_ms=run.duration_ms,
        total_cost_micro_usd=run.total_cost_micro_usd,
        prompt_tokens=run.prompt_tokens,
        completion_tokens=run.completion_tokens,
        actual_answer=run.final_response,
        actual_tools=actual_tools,
        tool_calls=len(tool_steps),
        tool_successes=successes,
        error_code=run.error_code,
    )


def answers_match(expected: str, actual: str | None, mode: str) -> bool:
    if actual is None:
        return False
    if mode == "numeric":
        try:
            return _decimal(expected) == _decimal(actual)
        except (InvalidOperation, ValueError):
            return False
    return _text(expected) == _text(actual)


def _decimal(value: str) -> Decimal:
    return Decimal(value.strip().rstrip("."))


def _text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().rstrip(".")


def _arguments_match(expected: object, tool_steps: list[dict[str, object]]) -> bool:
    if not isinstance(expected, list):
        return False
    if len(expected) != len(tool_steps):
        return len(expected) == 0 and len(tool_steps) == 0
    for item, step in zip(expected, tool_steps, strict=True):
        if not isinstance(item, dict):
            return False
        if item.get("name") != step.get("name"):
            return False
        if item.get("arguments") != step.get("arguments"):
            return False
    return True


def _failure(
    reliable: bool,
    tool_selection: bool,
    arguments_ok: bool,
    answer_ok: bool,
    error_code: str | None,
) -> str:
    if not reliable:
        if error_code in _LIMITS:
            return "execution_limit"
        return "error"
    if not tool_selection:
        return "wrong_tool"
    if not arguments_ok:
        return "wrong_arguments"
    if not answer_ok:
        return "wrong_answer"
    return "error"
