"""Load the model catalog and construct the providers that are actually enabled.

A model listed in config is not callable until its provider is on the allowlist
and, for Groq and Gemini, an API key is present. The default allowlist is mock.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import httpx

from app.core.config import Settings
from app.providers.base import LLMProvider, ModelCatalog, ModelSpec
from app.providers.gemini import GeminiProvider
from app.providers.groq import GroqProvider
from app.providers.mock import MockProvider
from app.providers.ollama import OllamaProvider

logger = logging.getLogger(__name__)


def load_catalog(path: Path) -> ModelCatalog:
    payload = json.loads(path.read_text(encoding="utf-8"))
    models = [
        ModelSpec(
            id=item["id"],
            provider=item["provider"],
            tier=item["tier"],
            priority=int(item["priority"]),
            context_window=int(item["context_window"]),
            supports_tools=bool(item["supports_tools"]),
            enabled=bool(item["enabled"]),
        )
        for item in payload["models"]
    ]
    for model in models:
        if model.tier not in {"cheap", "strong"}:
            raise ValueError(f"Model {model.id} has unknown tier {model.tier}")
    return ModelCatalog(
        models=models,
        fallback_map={key: list(value) for key, value in payload["fallbacks"].items()},
    )


def build_providers(
    settings: Settings,
    client: httpx.AsyncClient,
    overrides: dict[str, LLMProvider] | None = None,
) -> dict[str, LLMProvider]:
    if overrides is not None:
        return overrides
    allow = settings.provider_allowlist()
    providers: dict[str, LLMProvider] = {}
    if "mock" in allow:
        providers["mock"] = MockProvider()
    if "groq" in allow:
        if settings.groq_api_key:
            providers["groq"] = GroqProvider(settings.groq_api_key, settings.groq_base_url, client)
        else:
            logger.warning("provider_skipped", extra={"provider": "groq", "reason": "missing_api_key"})
    if "gemini" in allow:
        if settings.gemini_api_key:
            providers["gemini"] = GeminiProvider(settings.gemini_api_key, settings.gemini_base_url, client)
        else:
            logger.warning("provider_skipped", extra={"provider": "gemini", "reason": "missing_api_key"})
    if "ollama" in allow:
        providers["ollama"] = OllamaProvider(settings.ollama_base_url, client)
    if not providers:
        raise ValueError("No providers are enabled. Set ENABLED_PROVIDERS=mock for offline use.")
    return providers
