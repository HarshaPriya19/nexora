"""Groq adapter.

Groq exposes an OpenAI-compatible chat endpoint. The key stays in the
Authorization header and is never written to logs or responses.
"""

from __future__ import annotations

import httpx

from app.providers.openai_compatible import OpenAICompatibleProvider


class GroqProvider(OpenAICompatibleProvider):
    def __init__(self, api_key: str, base_url: str, client: httpx.AsyncClient) -> None:
        if not api_key:
            raise ValueError("Groq requires an API key")
        super().__init__(name="groq", base_url=base_url, api_key=api_key, client=client)
