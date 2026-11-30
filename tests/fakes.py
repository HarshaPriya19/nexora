"""Providers whose responses are supplied by the test."""

from __future__ import annotations

from app.providers.base import LLMProvider, ProviderChatRequest, ProviderChatResponse, ProviderError


class ScriptedProvider(LLMProvider):
    def __init__(self, name: str, script: list[ProviderChatResponse | Exception]) -> None:
        self.name = name
        self.script = list(script)
        self.calls: list[ProviderChatRequest] = []

    async def chat(self, request: ProviderChatRequest) -> ProviderChatResponse:
        self.calls.append(request)
        if not self.script:
            raise ProviderError(
                "script exhausted",
                provider=self.name,
                model=request.model,
                retryable=False,
                status_code=500,
            )
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
