"""Ordered fallback list for one routed model.

The catalog stores the configured order. This function copies it and drops
models whose provider is not currently enabled, without mutating the catalog.
"""

from __future__ import annotations

from app.providers.base import ModelCatalog, ModelSpec


def fallback_chain(
    catalog: ModelCatalog,
    primary: ModelSpec,
    available_providers: set[str],
) -> list[ModelSpec]:
    chain = [primary]
    seen = {primary.id}
    for spec in catalog.fallbacks(primary.id, available_providers):
        if spec.id in seen:
            continue
        seen.add(spec.id)
        chain.append(spec)
    return chain
