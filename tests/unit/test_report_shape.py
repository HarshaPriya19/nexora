from app.evaluation.benchmark import PolicyReport
from app.evaluation.evaluators import TaskScore
from app.evaluation.reports import render_svg


def test_task_details_do_not_overwrite_the_task_count() -> None:
    score = TaskScore(
        task_id="math-01",
        category="mathematical_reasoning",
        difficulty="easy",
        passed=True,
        failure_category=None,
        answer_correct=True,
        tool_selection_correct=True,
        tool_arguments_correct=True,
        task_completed=True,
        execution_reliable=True,
        provider="mock",
        model="mock-small",
        latency_ms=1.0,
        total_cost_micro_usd=5,
        prompt_tokens=1,
        completion_tokens=1,
        actual_answer="42",
        actual_tools=["calculator"],
        tool_calls=1,
        tool_successes=1,
        error_code=None,
    )
    report = PolicyReport(
        policy="cost",
        tasks=1,
        passed=1,
        pass_rate="1.000000",
        total_cost_micro_usd=5,
        total_cost_usd="0.00000005",
        average_cost_usd="0.00000005",
        average_latency_ms=1.0,
        p95_latency_ms=1.0,
        tool_selection_accuracy="1.000000",
        tool_execution_success_rate="1.000000",
        failure_rate="0.000000",
        failed_task_ids=[],
        failure_categories={},
        category_pass_rates={},
        model_usage={"mock-small": 1},
        scores=[score],
    )
    payload = report.to_dict(include_tasks=True)
    assert payload["tasks"] == 1
    assert payload["task_results"][0]["task_id"] == "math-01"
    svg = render_svg(
        {
            "provider_mode": "mock",
            "policies": [payload],
        }
    )
    assert "1/1 pass" in svg
