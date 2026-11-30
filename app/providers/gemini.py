"""Google Gemini adapter.

This uses Gemini's OpenAI-compatible endpoint, not the native generateContent
API, so the gateway can share one response parser. The key is a bearer token.
"""

from __future__ import annotations

import httpx

from app.providers.openai_compatible import OpenAICompatibleProvider


class GeminiProvider(OpenAICompatibleProvider):
    def __init__(self, api_key: str, base_url: str, client: httpx.AsyncClient) -> None:
        if not api_key:
            raise ValueError("Gemini requires an API key")
        super().__init__(name="gemini", base_url=base_url, api_key=api_key, client=client)
