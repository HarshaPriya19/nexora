from decimal import Decimal

from app.core.config import project_root
from app.usage.pricing import ModelPrice, PricingRegistry, load_pricing, micro_to_usd_string


def test_synthetic_price_is_exact_for_one_hundred_tokens() -> None:
    registry = load_pricing(project_root() / "config" / "pricing.json")
    quote = registry.quote("mock-small", 100, 0, "estimated")
    assert quote.input_micro_usd == 500
    assert quote.output_micro_usd == 0
    assert quote.total_micro_usd == 500
    assert quote.cost_kind == "computed_from_estimated_tokens"
    assert quote.price_source == "synthetic"
    assert micro_to_usd_string(quote.total_micro_usd) == "0.000005"


def test_actual_tokens_change_the_cost_kind_not_the_formula() -> None:
    registry = load_pricing(project_root() / "config" / "pricing.json")
    estimated = registry.quote("mock-small", 100, 50, "estimated")
    actual = registry.quote("mock-small", 100, 50, "actual")
    assert estimated.total_micro_usd == actual.total_micro_usd
    assert actual.cost_kind == "computed_from_provider_tokens"
    assert estimated.cost_kind == "computed_from_estimated_tokens"


def test_missing_price_is_not_reported_as_zero() -> None:
    registry = load_pricing(project_root() / "config" / "pricing.json")
    quote = registry.quote("llama-3.1-8b-instant", 1000, 1000, "actual")
    assert quote.total_micro_usd is None
    assert quote.cost_kind == "unpriced"
    assert registry.quote("missing-model", 10, 10, "actual").cost_kind == "unpriced"


def test_cache_hit_and_failure_are_not_billed() -> None:
    registry = load_pricing(project_root() / "config" / "pricing.json")
    cached = registry.quote("mock-large", 100, 100, "estimated", cache_hit=True)
    failed = registry.quote("mock-large", 100, 100, "actual", success=False)
    assert cached.cost_kind == "cache_hit"
    assert cached.total_micro_usd == 0
    assert failed.cost_kind == "not_charged"
    assert failed.total_micro_usd == 0


def test_one_mock_small_input_token_is_five_micro_usd() -> None:
    registry = load_pricing(project_root() / "config" / "pricing.json")
    quote = registry.quote("mock-small", 1, 0, "estimated")
    # $0.05 per million tokens is $0.00000005, which is exactly 5 micro-USD.
    assert quote.input_micro_usd == 5


def test_amounts_below_half_a_micro_usd_round_half_up_to_zero() -> None:
    registry = PricingRegistry(
        {
            "tiny": ModelPrice(
                "tiny",
                Decimal("0.004"),
                Decimal("0"),
                "synthetic",
                "one token is 0.4 micro-USD",
            )
        }
    )
    quote = registry.quote("tiny", 1, 0, "estimated")
    assert quote.input_micro_usd == 0
    half = PricingRegistry(
        {
            "edge": ModelPrice(
                "edge",
                Decimal("0.005"),
                Decimal("0"),
                "synthetic",
                "one token is exactly 0.5 micro-USD",
            )
        }
    )
    assert half.quote("edge", 1, 0, "estimated").input_micro_usd == 1


def test_output_price_is_separate() -> None:
    registry = load_pricing(project_root() / "config" / "pricing.json")
    quote = registry.quote("mock-small", 0, 1_000_000, "actual")
    assert quote.output_micro_usd == int(Decimal("0.08") * Decimal(100_000_000))
