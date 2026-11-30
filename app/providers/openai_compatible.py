"""Shared HTTP client for providers that speak the OpenAI chat schema.

Groq, Gemini's OpenAI-compatible endpoint, and Ollama's `/v1` API differ in
URL and credentials, not in response shape. One parser keeps token accounting
consistent: missing usage is estimated and labeled, never treated as measured.
"""

from __future__ import annotations

import httpx

from app.providers.base import (
    RETRYABLE_STATUS_CODES,
    LLMProvider,
    ProviderChatRequest,
    ProviderChatResponse,
    ProviderError,
)
from app.usage.tokens import estimate_messages, estimate_text


class OpenAICompatibleProvider(LLMProvider):
    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: str | None,
        client: httpx.AsyncClient,
    ) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._client = client
        if name in {"groq", "gemini"} and not self.base_url.startswith("https://"):
            raise ValueError(f"{name} base URL must use https so the API key is not sent in clear text")

    def capabilities(self) -> dict[str, object]:
        return {"name": self.name, "streaming": False, "openai_compatible": True}

    async def chat(self, request: ProviderChatRequest) -> ProviderChatResponse:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload: dict[str, object] = {
            "model": request.model,
            "messages": request.messages,
            "temperature": request.temperature,
        }
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        try:
            response = await self._client.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=headers,
                timeout=request.timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            raise ProviderError(
                f"{self.name} timed out",
                provider=self.name,
                model=request.model,
                retryable=True,
                status_code=504,
            ) from exc
        except httpx.TransportError as exc:
            raise ProviderError(
                f"{self.name} network error",
                provider=self.name,
                model=request.model,
                retryable=True,
            ) from exc
        if response.status_code >= 400:
            raise _http_error(self.name, request.model, response)
        return _parse_success(response, request)


def _http_error(provider: str, model: str, response: httpx.Response) -> ProviderError:
    retry_after: float | None = None
    header = response.headers.get("retry-after")
    if header and header.replace(".", "", 1).isdigit():
        retry_after = float(header)
    # The body is omitted on purpose. Provider errors sometimes echo the request.
    return ProviderError(
        f"{provider} returned HTTP {response.status_code}",
        provider=provider,
        model=model,
        retryable=response.status_code in RETRYABLE_STATUS_CODES,
        status_code=response.status_code,
        retry_after_seconds=retry_after,
    )


def _parse_success(response: httpx.Response, request: ProviderChatRequest) -> ProviderChatResponse:
    try:
        payload = response.json()
        text = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ProviderError(
            "Provider returned a response without chat content",
            provider=response.request.url.host or "provider",
            model=request.model,
            retryable=False,
            status_code=response.status_code,
        ) from exc
    if not isinstance(text, str):
        raise ProviderError(
            "Provider content was not text",
            provider=response.request.url.host or "provider",
            model=request.model,
            retryable=False,
            status_code=response.status_code,
        )
    usage = payload.get("usage") if isinstance(payload, dict) else None
    if isinstance(usage, dict) and "prompt_tokens" in usage and "completion_tokens" in usage:
        return ProviderChatResponse(
            text=text,
            prompt_tokens=int(usage["prompt_tokens"]),
            completion_tokens=int(usage["completion_tokens"]),
            token_source="actual",
        )
    return ProviderChatResponse(
        text=text,
        prompt_tokens=estimate_messages(request.messages),
        completion_tokens=estimate_text(text),
        token_source="estimated",
    )
