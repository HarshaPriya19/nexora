"""Routing engine.

The engine is callable without FastAPI, a database, or a provider client.
It picks a tier, then the first available model in that tier.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.providers.base import ModelCatalog
from app.routing.classifiers import classify, text_from_messages
from app.routing.models import RoutingDecision
from app.routing.policies import RoutingRules, select_tier

POLICIES = ("cost", "quality", "balanced")


class RoutingEngine:
    def __init__(
        self,
        rules: RoutingRules,
        catalog: ModelCatalog,
        available_providers: set[str],
    ) -> None:
        self.rules = rules
        self.catalog = catalog
        self.available_providers = available_providers

    def decide(
        self,
        *,
        policy: str,
        messages: list[dict[str, str]] | None = None,
        text: str | None = None,
        explicit_model: str | None = None,
        now: datetime | None = None,
    ) -> RoutingDecision:
        if text is None:
            if not messages:
                raise ValueError("Routing needs messages or text")
            text = text_from_messages(messages)
        features = classify(text, self.rules)
        decided_at = now or datetime.now(UTC)
        if explicit_model:
            return self._explicit(explicit_model, features, decided_at)
        if policy not in POLICIES:
            raise ValueError(f"Unknown routing policy '{policy}'")
        tier, because = select_tier(policy, features, self.rules)
        try:
            model = self.catalog.choose(tier, self.available_providers)
        except LookupError as exc:
            raise ValueError(str(exc)) from exc
        rationale = (
            f"Policy '{policy}' selected the {tier} tier ({model.provider}/{model.id}). "
            f"Category is {features.task_category} and complexity is {features.complexity}. "
            f"{because} Signals: {', '.join(features.signals)}."
        )
        return RoutingDecision(
            provider=model.provider,
            model=model.id,
            tier=tier,
            policy=policy,
            task_category=features.task_category,
            complexity=features.complexity,
            rationale=rationale,
            decided_at=decided_at,
            signals=features.signals,
        )

    def _explicit(self, model_id: str, features, decided_at: datetime) -> RoutingDecision:
        spec = self.catalog.get(model_id)
        if spec is None or not spec.enabled:
            raise ValueError(f"Model '{model_id}' is not in the catalog")
        if spec.provider not in self.available_providers:
            raise ValueError(f"Provider '{spec.provider}' is not enabled for model '{model_id}'")
        rationale = (
            f"The caller pinned {spec.provider}/{spec.id}, so the router did not change the model. "
            f"The same classifier still recorded category {features.task_category}, "
            f"complexity {features.complexity}, and signals: {', '.join(features.signals)}."
        )
        return RoutingDecision(
            provider=spec.provider,
            model=spec.id,
            tier=spec.tier,
            policy="explicit",
            task_category=features.task_category,
            complexity=features.complexity,
            rationale=rationale,
            decided_at=decided_at,
            signals=features.signals,
        )
