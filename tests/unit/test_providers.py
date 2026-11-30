import json

import httpx
import pytest

from app.providers.base import ProviderChatResponse, ProviderError
from app.providers.gemini import GeminiProvider
from app.providers.groq import GroqProvider
from app.providers.ollama import OllamaProvider


@pytest.mark.asyncio
async def test_groq_parses_actual_usage_and_sends_the_bearer_token() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["authorization"] = request.headers["authorization"]
        seen["url"] = str(request.url)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "hello"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1},
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = GroqProvider("sk-test-key", "https://api.groq.com/openai/v1", client)
    from app.providers.base import ProviderChatRequest

    response = await provider.chat(
        ProviderChatRequest(
            model="llama",
            messages=[{"role": "user", "content": "hi"}],
            temperature=0,
            max_tokens=None,
            timeout_seconds=1,
        )
    )
    await client.aclose()
    assert seen["authorization"] == "Bearer sk-test-key"
    assert seen["url"].endswith("/chat/completions")
    assert response.token_source == "actual"
    assert response.prompt_tokens == 3
    assert "sk-test-key" not in response.text


@pytest.mark.asyncio
async def test_missing_usage_is_estimated() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "abcd"}}]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = GeminiProvider("gem-key", "https://generativelanguage.googleapis.com/v1beta/openai", client)
    from app.providers.base import ProviderChatRequest

    response = await provider.chat(
        ProviderChatRequest(
            model="gemini",
            messages=[{"role": "user", "content": "abcd"}],
            temperature=0,
            max_tokens=None,
            timeout_seconds=1,
        )
    )
    await client.aclose()
    assert response.token_source == "estimated"
    assert response.completion_tokens == 1


@pytest.mark.asyncio
async def test_status_codes_choose_retry_behaviour() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/unauthorized"):
            return httpx.Response(401, json={"error": "no"})
        return httpx.Response(429, headers={"retry-after": "1"}, json={"error": "slow"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OllamaProvider("http://127.0.0.1:11434/v1", client)
    from app.providers.base import ProviderChatRequest

    request = ProviderChatRequest(
        model="llama3.2",
        messages=[{"role": "user", "content": "hi"}],
        temperature=0,
        max_tokens=None,
        timeout_seconds=1,
    )
    with pytest.raises(ProviderError) as unauthorized:
        await provider.chat(
            ProviderChatRequest(
                model="llama3.2",
                messages=[{"role": "user", "content": "hi"}],
                temperature=0,
                max_tokens=None,
                timeout_seconds=1,
            )
        )
    # The mock transport above always returns 429 because the path is /chat/completions.
    # Call a dedicated unauthorized provider instead.
    assert request.model == "llama3.2"
    denied = GroqProvider(
        "key",
        "https://example.invalid/unauthorized",
        httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(401))),
    )
    with pytest.raises(ProviderError) as auth_error:
        await denied.chat(request)
    limited = GroqProvider(
        "key",
        "https://example.invalid/limited",
        httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(429, headers={"retry-after": "1"}))),
    )
    with pytest.raises(ProviderError) as limit_error:
        await limited.chat(request)
    await client.aclose()
    assert auth_error.value.retryable is False
    assert auth_error.value.status_code == 401
    assert limit_error.value.retryable is True
    assert limit_error.value.retry_after_seconds == 1
    assert unauthorized.value.retryable is True


def test_cloud_providers_require_https() -> None:
    client = httpx.AsyncClient()
    with pytest.raises(ValueError):
        GroqProvider("key", "http://api.groq.com/openai/v1", client)
    with pytest.raises(ValueError):
        GeminiProvider("key", "http://generativelanguage.googleapis.com/v1beta/openai", client)
    OllamaProvider("http://127.0.0.1:11434/v1", client)


def test_success_response_type_is_used() -> None:
    assert ProviderChatResponse(text="ok", prompt_tokens=1, completion_tokens=1, token_source="actual").text == "ok"
    assert json.dumps({"ok": True})
