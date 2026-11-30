"""Model price list.

Money is integer micro-USD (1 USD = 100,000,000 micro-USD) so totals do not
pick up binary floating-point error. Half-up rounding is used because it is
the rule most people expect when they check an example by hand.

A missing price stays unpriced. The code does not substitute zero, which would
look like a free call.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

MICRO_USD = Decimal(100_000_000)


@dataclass(frozen=True)
class ModelPrice:
    model: str
    input_per_million: Decimal | None
    output_per_million: Decimal | None
    price_source: str
    notes: str


@dataclass(frozen=True)
class CostQuote:
    input_micro_usd: int | None
    output_micro_usd: int | None
    total_micro_usd: int | None
    cost_kind: str
    price_source: str


class PricingRegistry:
    def __init__(self, prices: dict[str, ModelPrice]) -> None:
        self._prices = prices

    def get(self, model: str) -> ModelPrice | None:
        return self._prices.get(model)

    def quote(
        self,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        token_source: str,
        *,
        cache_hit: bool = False,
        success: bool = True,
    ) -> CostQuote:
        price = self._prices.get(model)
        source = "unset" if price is None else price.price_source
        if not success:
            return CostQuote(0, 0, 0, "not_charged", source)
        if cache_hit:
            return CostQuote(0, 0, 0, "cache_hit", source)
        if price is None or price.input_per_million is None or price.output_per_million is None:
            return CostQuote(None, None, None, "unpriced", source)
        input_micro = _to_micro(Decimal(prompt_tokens) * price.input_per_million / Decimal(1_000_000))
        output_micro = _to_micro(Decimal(completion_tokens) * price.output_per_million / Decimal(1_000_000))
        kind = "computed_from_provider_tokens" if token_source == "actual" else "computed_from_estimated_tokens"
        return CostQuote(
            input_micro,
            output_micro,
            input_micro + output_micro,
            kind,
            price.price_source,
        )


def load_pricing(path: Path) -> PricingRegistry:
    payload = json.loads(path.read_text(encoding="utf-8"))
    prices: dict[str, ModelPrice] = {}
    for model, item in payload["models"].items():
        prices[model] = ModelPrice(
            model=model,
            input_per_million=_optional_decimal(item.get("input_per_million")),
            output_per_million=_optional_decimal(item.get("output_per_million")),
            price_source=str(item.get("price_source") or "unset"),
            notes=str(item.get("notes") or ""),
        )
    return PricingRegistry(prices)


def micro_to_usd_string(micro: int | None) -> str | None:
    if micro is None:
        return None
    return format(Decimal(micro) / MICRO_USD, "f")


def _optional_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value))


def _to_micro(amount: Decimal) -> int:
    return int((amount * MICRO_USD).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
