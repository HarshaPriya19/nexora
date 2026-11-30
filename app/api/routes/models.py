"""Catalog of configured models. API keys are never included."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.api.schemas.models import ModelCard

router = APIRouter(prefix="/v1", tags=["models"])


@router.get("/models", response_model=list[ModelCard])
async def list_models(request: Request) -> list[ModelCard]:
    container = request.app.state.container
    cards: list[ModelCard] = []
    for spec in container.catalog.models:
        configured = spec.provider in container.providers and spec.enabled
        reason = None
        if not spec.enabled:
            reason = "disabled in the model catalog"
        elif spec.provider not in container.providers:
            reason = "provider is not enabled or has no credentials"
        price = container.pricing.get(spec.id)
        cards.append(
            ModelCard(
                id=spec.id,
                provider=spec.provider,
                tier=spec.tier,
                enabled=spec.enabled,
                configured=configured,
                context_window=spec.context_window,
                supports_tools=spec.supports_tools,
                price_source=None if price is None else price.price_source,
                unavailable_reason=reason,
            )
        )
    return cards
