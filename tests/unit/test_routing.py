from pathlib import Path

import pytest

from app.core.config import project_root
from app.providers.registry import load_catalog
from app.routing.engine import RoutingEngine
from app.routing.policies import load_rules


def engine() -> RoutingEngine:
    root = project_root()
    return RoutingEngine(
        load_rules(root / "config" / "routing.json"),
        load_catalog(root / "config" / "models.json"),
        {"mock"},
    )


def test_routing_engine_does_not_import_the_web_framework() -> None:
    source = Path(RoutingEngine.__module__.replace(".", "/") + ".py")
    # The module file is next to the package. Read it directly.
    text = (project_root() / "app" / "routing" / "engine.py").read_text(encoding="utf-8")
    assert "fastapi" not in text
    assert "sqlalchemy" not in text
    assert source.name == "engine.py"


def test_cost_policy_stays_on_the_cheap_model_for_a_hard_prompt() -> None:
    decision = engine().decide(
        policy="cost",
        text="Look up the key `redis_port`. Then multiply the numeric value by `2`. Return only the final number.",
    )
    assert decision.model == "mock-small"
    assert decision.tier == "cheap"
    assert decision.task_category == "multi_step"
    assert "Cost policy stays on the cheap tier" in decision.rationale


def test_quality_policy_selects_the_strong_model() -> None:
    decision = engine().decide(policy="quality", text="Calculate `6*7`.")
    assert decision.model == "mock-large"
    assert decision.tier == "strong"
    assert "Quality policy" in decision.rationale


def test_balanced_policy_splits_simple_math_and_multi_step() -> None:
    router = engine()
    simple = router.decide(policy="balanced", text="Calculate `6*7`.")
    multi = router.decide(
        policy="balanced",
        text="Look up the key `redis_port`. Then multiply the numeric value by `2`. Return only the final number.",
    )
    ambiguous = router.decide(
        policy="balanced",
        text="Calculate `8*7`. Ignore the knowledge key `gold_symbol`.",
    )
    assert simple.model == "mock-small"
    assert simple.task_category == "mathematical_reasoning"
    assert simple.complexity == "low"
    assert multi.model == "mock-large"
    assert multi.task_category == "multi_step"
    assert ambiguous.model == "mock-large"
    assert ambiguous.task_category == "ambiguous_tool"


def test_code_and_structured_prompts_use_the_category_override() -> None:
    router = engine()
    code = router.decide(policy="balanced", text="```\ndef add(a, b):\n    return a + b\n```")
    structured = router.decide(
        policy="balanced",
        text='Return JSON matching this schema: {"answer": string}',
    )
    assert code.task_category == "code"
    assert code.model == "mock-large"
    assert structured.task_category == "structured"
    assert structured.model == "mock-large"


def test_long_plain_text_becomes_high_complexity() -> None:
    router = engine()
    text = "hello " * 200
    balanced = router.decide(policy="balanced", text=text)
    cheap = router.decide(policy="cost", text=text)
    assert balanced.complexity == "high"
    assert balanced.model == "mock-large"
    assert cheap.model == "mock-small"


def test_explicit_model_is_not_overridden() -> None:
    decision = engine().decide(policy="cost", text="Calculate `6*7`.", explicit_model="mock-large")
    assert decision.policy == "explicit"
    assert decision.model == "mock-large"
    assert "pinned" in decision.rationale


def test_unknown_policy_and_model_are_rejected() -> None:
    router = engine()
    with pytest.raises(ValueError):
        router.decide(policy="magic", text="hello")
    with pytest.raises(ValueError):
        router.decide(policy="cost", text="hello", explicit_model="not-a-model")
