"""Provider types shared by every adapter.

The gateway depends on this module, not on Groq, Gemini, Ollama, or the mock.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class ProviderError(Exception):
    """A provider call failed. `retryable` is the reliability layer's signal."""

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        model: str,
        retryable: bool,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.provider = provider
        self.model = model
        self.retryable = retryable
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True)
class ProviderChatRequest:
    model: str
    messages: list[dict[str, str]]
    temperature: float
    max_tokens: int | None
    timeout_seconds: float


@dataclass(frozen=True)
class ProviderChatResponse:
    text: str
    prompt_tokens: int
    completion_tokens: int
    token_source: str
    provider_latency_ms: float | None = None


@dataclass(frozen=True)
class ModelSpec:
    id: str
    provider: str
    tier: str
    priority: int
    context_window: int
    supports_tools: bool
    enabled: bool


@dataclass
class ModelCatalog:
    models: list[ModelSpec]
    fallback_map: dict[str, list[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.by_id = {model.id: model for model in self.models}

    def get(self, model_id: str) -> ModelSpec | None:
        return self.by_id.get(model_id)

    def choose(self, tier: str, available_providers: set[str]) -> ModelSpec:
        candidates = [
            model
            for model in self.models
            if model.tier == tier and model.enabled and model.provider in available_providers
        ]
        if not candidates:
            raise LookupError(f"No available model in tier '{tier}'")
        candidates.sort(key=lambda model: (model.priority, model.id))
        return candidates[0]

    def fallbacks(self, model_id: str, available_providers: set[str]) -> list[ModelSpec]:
        specs: list[ModelSpec] = []
        for name in self.fallback_map.get(model_id, []):
            spec = self.by_id.get(name)
            if spec and spec.enabled and spec.provider in available_providers and spec.id != model_id:
                specs.append(spec)
        return specs


class LLMProvider(ABC):
    name: str

    @abstractmethod
    async def chat(self, request: ProviderChatRequest) -> ProviderChatResponse:
        """Send one non-streaming chat request."""

    def capabilities(self) -> dict[str, object]:
        return {"name": self.name, "streaming": False, "openai_compatible": False}


RETRYABLE_STATUS_CODES = {408, 409, 425, 429, 500, 502, 503, 504}
