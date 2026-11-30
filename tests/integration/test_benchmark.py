import pytest
from tests.conftest import make_settings

from app.evaluation.benchmark import run_comparison
from app.main import create_app


def _by_policy(comparison):
    return {policy.policy: policy for policy in comparison.policies}


def _score(policy, task_id: str):
    return next(score for score in policy.scores if score.task_id == task_id)


@pytest.mark.asyncio
async def test_three_policy_benchmark_is_measured_and_repeatable(tmp_path) -> None:
    application = create_app(make_settings(tmp_path))
    async with application.router.lifespan_context(application):
        container = application.state.container
        dataset = container.load_dataset()
        async with container.session_factory() as session:
            first = await run_comparison(
                agent=container.agent,
                session=session,
                dataset=dataset,
                policies=["cost", "quality", "balanced"],
                require_mock=True,
            )
            second = await run_comparison(
                agent=container.agent,
                session=session,
                dataset=dataset,
                policies=["cost", "quality", "balanced"],
                require_mock=True,
            )
    assert first.provider_mode == "mock"
    assert "mock provider fixture" in first.warning
    reports = _by_policy(first)
    assert reports["quality"].passed == reports["quality"].tasks
    assert reports["balanced"].passed == reports["quality"].passed
    assert reports["cost"].passed < reports["balanced"].passed
    assert reports["cost"].total_cost_micro_usd < reports["balanced"].total_cost_micro_usd
    assert reports["balanced"].total_cost_micro_usd < reports["quality"].total_cost_micro_usd
    assert _score(reports["balanced"], "math-01").model == "mock-small"
    assert _score(reports["balanced"], "math-01").passed is True
    assert _score(reports["cost"], "multi-01").passed is False
    assert _score(reports["balanced"], "multi-01").model == "mock-large"
    assert _score(reports["balanced"], "multi-01").passed is True
    assert _score(reports["cost"], "distract-01").passed is False
    assert _score(reports["quality"], "distract-01").passed is True
    assert first.cost_reduction_vs_strong is not None
    assert float(first.cost_reduction_vs_strong) > 0
    again = _by_policy(second)
    for name in ("cost", "quality", "balanced"):
        assert reports[name].passed == again[name].passed
        assert reports[name].total_cost_micro_usd == again[name].total_cost_micro_usd
        assert reports[name].model_usage == again[name].model_usage
        assert [score.passed for score in reports[name].scores] == [score.passed for score in again[name].scores]
