from decimal import Decimal

import pytest
from tests.conftest import http_client, make_settings
from tests.fakes import ScriptedProvider

from app.main import create_app
from app.providers.base import ModelCatalog, ModelSpec, ProviderChatResponse, ProviderError
from app.usage.pricing import ModelPrice, PricingRegistry


def _catalog() -> ModelCatalog:
    return ModelCatalog(
        models=[
            ModelSpec("fake-small", "primary", "cheap", 1, 1000, True, True),
            ModelSpec("fake-backup", "backup", "cheap", 2, 1000, True, True),
        ],
        fallback_map={"fake-small": ["fake-backup"], "fake-backup": []},
    )


def _pricing() -> PricingRegistry:
    price = ModelPrice("fake-small", Decimal("1"), Decimal("1"), "synthetic", "")
    backup = ModelPrice("fake-backup", Decimal("1"), Decimal("1"), "synthetic", "")
    return PricingRegistry({"fake-small": price, "fake-backup": backup})


def _ok(text: str = "ok") -> ProviderChatResponse:
    return ProviderChatResponse(text=text, prompt_tokens=4, completion_tokens=1, token_source="actual")


@pytest.mark.asyncio
async def test_retries_then_succeeds_without_fallback(tmp_path) -> None:
    primary = ScriptedProvider(
        "primary",
        [
            ProviderError("busy", provider="primary", model="fake-small", retryable=True, status_code=503),
            ProviderError("busy", provider="primary", model="fake-small", retryable=True, status_code=503),
            _ok("recovered"),
        ],
    )
    backup = ScriptedProvider("backup", [_ok("backup")])
    application = create_app(
        make_settings(tmp_path, max_retries=2, circuit_failure_threshold=5),
        providers={"primary": primary, "backup": backup},
        catalog=_catalog(),
        pricing=_pricing(),
    )
    async with http_client(application) as client:
        response = await client.post(
            "/v1/chat/completions",
            json={
                "model": "fake-small",
                "messages": [{"role": "user", "content": "hello"}],
                "cache": False,
            },
        )
    assert response.status_code == 200
    body = response.json()
    assert body["choices"][0]["message"]["content"] == "recovered"
    assert body["gateway"]["retry_count"] == 2
    assert body["gateway"]["fallback_used"] is False
    assert backup.calls == []
    assert body["gateway"]["token_source"] == "actual"


@pytest.mark.asyncio
async def test_authentication_failure_is_not_retried_or_fallen_back(tmp_path) -> None:
    primary = ScriptedProvider(
        "primary",
        [ProviderError("denied", provider="primary", model="fake-small", retryable=False, status_code=401)],
    )
    backup = ScriptedProvider("backup", [_ok("should-not-run")])
    application = create_app(
        make_settings(tmp_path, max_retries=2),
        providers={"primary": primary, "backup": backup},
        catalog=_catalog(),
        pricing=_pricing(),
    )
    async with http_client(application) as client:
        response = await client.post(
            "/v1/chat/completions",
            json={
                "model": "fake-small",
                "messages": [{"role": "user", "content": "hello"}],
                "cache": False,
            },
        )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "upstream_unavailable"
    assert len(primary.calls) == 1
    assert backup.calls == []


@pytest.mark.asyncio
async def test_fallback_after_retryable_failure(tmp_path) -> None:
    primary = ScriptedProvider(
        "primary",
        [ProviderError("down", provider="primary", model="fake-small", retryable=True, status_code=503)],
    )
    backup = ScriptedProvider("backup", [_ok("from-backup")])
    application = create_app(
        make_settings(tmp_path, max_retries=0),
        providers={"primary": primary, "backup": backup},
        catalog=_catalog(),
        pricing=_pricing(),
    )
    async with http_client(application) as client:
        response = await client.post(
            "/v1/chat/completions",
            json={
                "model": "fake-small",
                "messages": [{"role": "user", "content": "hello"}],
                "cache": False,
            },
        )
    assert response.status_code == 200
    assert response.json()["gateway"]["fallback_used"] is True
    assert response.json()["gateway"]["served_model"] == "fake-backup"
    assert response.json()["choices"][0]["message"]["content"] == "from-backup"


@pytest.mark.asyncio
async def test_timeout_returns_504(tmp_path) -> None:
    class Slow(ScriptedProvider):
        async def chat(self, request):
            self.calls.append(request)
            import asyncio

            await asyncio.sleep(1)
            return _ok()

    application = create_app(
        make_settings(tmp_path, max_retries=0, request_timeout_seconds=0.05),
        providers={"primary": Slow("primary", []), "backup": ScriptedProvider("backup", [])},
        catalog=ModelCatalog(
            models=[ModelSpec("fake-small", "primary", "cheap", 1, 1000, True, True)],
            fallback_map={"fake-small": []},
        ),
        pricing=_pricing(),
    )
    async with http_client(application) as client:
        response = await client.post(
            "/v1/chat/completions",
            json={
                "model": "fake-small",
                "messages": [{"role": "user", "content": "hello"}],
                "cache": False,
            },
        )
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "timeout"


@pytest.mark.asyncio
async def test_all_providers_down(tmp_path) -> None:
    primary = ScriptedProvider(
        "primary",
        [ProviderError("down", provider="primary", model="fake-small", retryable=True, status_code=503)],
    )
    backup = ScriptedProvider(
        "backup",
        [ProviderError("down", provider="backup", model="fake-backup", retryable=True, status_code=503)],
    )
    application = create_app(
        make_settings(tmp_path, max_retries=0),
        providers={"primary": primary, "backup": backup},
        catalog=_catalog(),
        pricing=_pricing(),
    )
    async with http_client(application) as client:
        response = await client.post(
            "/v1/chat/completions",
            json={
                "model": "fake-small",
                "messages": [{"role": "user", "content": "hello"}],
                "cache": False,
            },
        )
        assert response.status_code == 502
        usage = await client.get("/v1/usage")
    assert usage.json()["requests"][0]["success"] is False


@pytest.mark.asyncio
async def test_rate_limit_respects_retry_after_under_the_cap(tmp_path) -> None:
    primary = ScriptedProvider(
        "primary",
        [
            ProviderError(
                "rate",
                provider="primary",
                model="fake-small",
                retryable=True,
                status_code=429,
                retry_after_seconds=0,
            ),
            _ok("after-rate-limit"),
        ],
    )
    application = create_app(
        make_settings(tmp_path, max_retries=1, retry_backoff_max_seconds=2),
        providers={"primary": primary},
        catalog=ModelCatalog(
            models=[ModelSpec("fake-small", "primary", "cheap", 1, 1000, True, True)],
            fallback_map={},
        ),
        pricing=_pricing(),
    )
    async with http_client(application) as client:
        response = await client.post(
            "/v1/chat/completions",
            json={
                "model": "fake-small",
                "messages": [{"role": "user", "content": "hello"}],
                "cache": False,
            },
        )
    assert response.status_code == 200
    assert response.json()["gateway"]["retry_count"] == 1
    assert response.json()["choices"][0]["message"]["content"] == "after-rate-limit"
