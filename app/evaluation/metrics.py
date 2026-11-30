"""Shared numeric summaries used by the benchmark report."""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal


def nearest_rank(values: list[float], percentile: float) -> float:
    if not values:
        raise ValueError("nearest_rank requires at least one value")
    if percentile <= 0 or percentile > 100:
        raise ValueError("percentile must be in (0, 100]")
    ordered = sorted(values)
    rank = math.ceil(percentile / 100 * len(ordered))
    index = min(len(ordered), max(1, rank)) - 1
    return ordered[index]


def ratio(numerator: int, denominator: int) -> str | None:
    if denominator == 0:
        return None
    value = (Decimal(numerator) / Decimal(denominator)).quantize(
        Decimal("0.000001"),
        rounding=ROUND_HALF_UP,
    )
    return format(value, "f")


def cost_reduction(baseline_micro_usd: int, other_micro_usd: int) -> str | None:
    """Fraction of baseline spend avoided. Negative means the other arm cost more."""

    if baseline_micro_usd == 0:
        return None
    value = (Decimal(baseline_micro_usd - other_micro_usd) / Decimal(baseline_micro_usd)).quantize(
        Decimal("0.000001"), rounding=ROUND_HALF_UP
    )
    return format(value, "f")
