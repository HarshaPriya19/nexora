"""Routing policies.

Cost, quality, and balanced are data plus a short function. Changing
`config/routing.json` changes the decision without editing the branch logic.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from app.routing.models import RequestFeatures


@dataclass(frozen=True)
class RoutingRules:
    high_complexity_chars: int
    medium_complexity_chars: int
    cost_escalate_complexities: tuple[str, ...]
    quality_tier: str
    balanced_by_complexity: dict[str, str]
    category_overrides: dict[str, str]


def load_rules(path: Path) -> RoutingRules:
    payload = json.loads(path.read_text(encoding="utf-8"))
    balanced = payload["balanced"]
    return RoutingRules(
        high_complexity_chars=int(payload["high_complexity_chars"]),
        medium_complexity_chars=int(payload["medium_complexity_chars"]),
        cost_escalate_complexities=tuple(payload["cost"]["escalate_when_complexity_in"]),
        quality_tier=str(payload["quality"]["tier"]),
        balanced_by_complexity={str(key): str(value) for key, value in balanced["tiers_by_complexity"].items()},
        category_overrides={str(key): str(value) for key, value in balanced.get("category_overrides", {}).items()},
    )


def select_tier(policy: str, features: RequestFeatures, rules: RoutingRules) -> tuple[str, str]:
    """Return `(tier, because)` for a policy name."""

    if policy == "cost":
        if features.complexity in rules.cost_escalate_complexities:
            return (
                "strong",
                "Cost policy escalated because this complexity is listed in escalate_when_complexity_in.",
            )
        return (
            "cheap",
            "Cost policy stays on the cheap tier. The configured quality floor does not include this complexity.",
        )
    if policy == "quality":
        return (
            rules.quality_tier,
            "Quality policy selects the configured strong tier for every request.",
        )
    if policy == "balanced":
        override = rules.category_overrides.get(features.task_category)
        if override:
            return (
                override,
                f"Balanced policy applied the category override for '{features.task_category}'.",
            )
        tier = rules.balanced_by_complexity.get(features.complexity)
        if tier is None:
            raise ValueError(f"No balanced tier configured for complexity '{features.complexity}'")
        return (
            tier,
            "Balanced policy mapped this complexity through tiers_by_complexity in the routing config.",
        )
    raise ValueError(f"Unknown routing policy '{policy}'")
