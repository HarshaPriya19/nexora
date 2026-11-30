from datetime import UTC, datetime

from app.agents.traces import AgentRunResult
from app.evaluation.evaluators import score_task
from app.evaluation.metrics import cost_reduction, nearest_rank, ratio
from app.routing.models import RoutingDecision


def _run(**overrides: object) -> AgentRunResult:
    decision = RoutingDecision(
        provider="mock",
        model="mock-small",
        tier="cheap",
        policy="cost",
        task_category="mathematical_reasoning",
        complexity="low",
        rationale="test",
        decided_at=datetime.now(UTC),
        signals=(),
    )
    values: dict[str, object] = {
        "run_id": "run",
        "request_id": "req",
        "status": "completed",
        "final_response": "42",
        "error_code": None,
        "provider": "mock",
        "model": "mock-small",
        "policy": "cost",
        "decision": decision,
        "step_count": 2,
        "tool_call_count": 1,
        "duration_ms": 1.5,
        "prompt_tokens": 10,
        "completion_tokens": 4,
        "total_cost_micro_usd": 100,
        "cost_kind": "computed_from_estimated_tokens",
        "token_source": "estimated",
        "price_source": "synthetic",
        "trace": [
            {
                "type": "tool_call",
                "name": "calculator",
                "arguments": {"expression": "6*7"},
                "ok": True,
                "error_code": None,
                "content": "{}",
            }
        ],
    }
    values.update(overrides)
    return AgentRunResult(**values)  # type: ignore[arg-type]


def test_exact_answer_and_tool_pass() -> None:
    task = {
        "id": "math-01",
        "category": "mathematical_reasoning",
        "difficulty": "easy",
        "expected_answer": "42",
        "expected_tools": ["calculator"],
        "expected_arguments": [{"name": "calculator", "arguments": {"expression": "6*7"}}],
        "answer_match": "numeric",
    }
    score = score_task(task, _run())
    assert score.passed is True
    assert score.failure_category is None


def test_wrong_tool_fails_even_if_the_answer_is_right() -> None:
    task = {
        "id": "distract-01",
        "category": "wrong_tool",
        "difficulty": "hard",
        "expected_answer": "56",
        "expected_tools": ["calculator"],
        "expected_arguments": [{"name": "calculator", "arguments": {"expression": "8*7"}}],
        "answer_match": "numeric",
    }
    score = score_task(
        task,
        _run(
            final_response="56",
            trace=[
                {
                    "type": "tool_call",
                    "name": "knowledge_lookup",
                    "arguments": {"key": "gold_symbol"},
                    "ok": True,
                    "error_code": None,
                    "content": "{}",
                }
            ],
        ),
    )
    assert score.passed is False
    assert score.answer_correct is True
    assert score.tool_selection_correct is False
    assert score.failure_category == "wrong_tool"


def test_execution_limit_is_its_own_failure_category() -> None:
    task = {
        "id": "limit",
        "category": "multi_step",
        "difficulty": "hard",
        "expected_answer": "1",
        "expected_tools": [],
        "expected_arguments": [],
        "answer_match": "numeric",
    }
    score = score_task(task, _run(status="failed", error_code="max_steps", final_response=None, trace=[]))
    assert score.failure_category == "execution_limit"
    assert score.execution_reliable is False


def test_nearest_rank_and_cost_reduction() -> None:
    assert nearest_rank([float(value) for value in range(1, 101)], 95) == 95
    assert nearest_rank([3.0], 95) == 3
    assert ratio(1, 2) == "0.500000"
    assert cost_reduction(100, 40) == "0.600000"
    assert cost_reduction(0, 0) is None
