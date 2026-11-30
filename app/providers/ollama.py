"""Ollama adapter.

Ollama on the same machine does not need an API key. The OpenAI-compatible
route is `/v1/chat/completions`. If the daemon is down, the call fails like any
other transport error and the reliability layer can fall back.
"""

from __future__ import annotations

import httpx

from app.providers.openai_compatible import OpenAICompatibleProvider


class OllamaProvider(OpenAICompatibleProvider):
    def __init__(self, base_url: str, client: httpx.AsyncClient) -> None:
        super().__init__(name="ollama", base_url=base_url, api_key=None, client=client)
