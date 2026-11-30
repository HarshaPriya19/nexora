import asyncio

import pytest

from app.database.models import UsageRecord


@pytest.mark.asyncio
async def test_health_is_public_and_chat_returns_a_routed_mock_answer(client) -> None:
    health = await client.get("/health")
    ready = await client.get("/ready")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert ready.status_code == 200
    chat = await client.post(
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": "What is the capital of France?"}]},
    )
    assert chat.status_code == 200
    body = chat.json()
    assert body["choices"][0]["message"]["content"] == "Paris"
    assert body["gateway"]["served_provider"] == "mock"
    assert body["gateway"]["token_source"] == "estimated"
    assert body["gateway"]["cost_kind"] == "computed_from_estimated_tokens"
    assert "sk-" not in chat.text
    assert body["gateway"]["routing"]["rationale"]
    assert chat.headers["x-cache"] == "miss"


@pytest.mark.asyncio
async def test_cache_hit_is_not_billed_again(client) -> None:
    payload = {
        "messages": [{"role": "user", "content": "What is the capital of Japan?"}],
        "temperature": 0,
    }
    first = await client.post("/v1/chat/completions", json=payload)
    second = await client.post("/v1/chat/completions", json=payload)
    assert first.status_code == second.status_code == 200
    assert first.headers["x-cache"] == "miss"
    assert second.headers["x-cache"] == "hit"
    assert second.json()["gateway"]["estimated_cost_usd"] == "0"
    assert second.json()["choices"][0]["message"]["content"] == "Tokyo"
    usage = await client.get("/v1/usage")
    rows = usage.json()["requests"]
    assert {row["cache_status"] for row in rows} >= {"hit", "miss"}
    summary = (await client.get("/v1/analytics/summary")).json()
    assert summary["cache_hits"] == 1
    assert summary["cache_misses"] == 1
    assert summary["cache_hit_rate"] == "0.500000"
    assert summary["total_estimated_cost_usd"] == first.json()["gateway"]["estimated_cost_usd"]


@pytest.mark.asyncio
async def test_sensitive_prompt_is_not_cached(client) -> None:
    payload = {"messages": [{"role": "user", "content": "My email is student@example.com"}]}
    first = await client.post("/v1/chat/completions", json=payload)
    second = await client.post("/v1/chat/completions", json=payload)
    assert first.json()["gateway"]["cache_status"] == "bypass"
    assert second.json()["gateway"]["cache_status"] == "bypass"


@pytest.mark.asyncio
async def test_validation_and_streaming_errors_use_the_error_schema(client) -> None:
    invalid = await client.post("/v1/chat/completions", json={})
    streaming = await client.post(
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": "hello"}], "stream": True},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"
    assert "content" not in invalid.json()["error"]
    assert streaming.status_code == 400
    assert streaming.json()["error"]["code"] == "streaming_not_supported"


@pytest.mark.asyncio
async def test_auth_protects_v1_and_not_health(tmp_path) -> None:
    from tests.conftest import http_client, make_settings

    from app.main import create_app

    application = create_app(make_settings(tmp_path, gateway_api_key="local-secret"))
    async with http_client(application) as http:
        assert (await http.get("/health")).status_code == 200
        denied = await http.post(
            "/v1/chat/completions",
            json={"messages": [{"role": "user", "content": "hello"}]},
        )
        assert denied.status_code == 401
        allowed = await http.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer local-secret"},
            json={"messages": [{"role": "user", "content": "What is the capital of Italy?"}]},
        )
        assert allowed.status_code == 200
        assert allowed.json()["choices"][0]["message"]["content"] == "Rome"


@pytest.mark.asyncio
async def test_models_do_not_require_a_paid_key_and_do_not_leak_one(client) -> None:
    response = await client.get("/v1/models")
    assert response.status_code == 200
    cards = {item["id"]: item for item in response.json()}
    assert cards["mock-small"]["configured"] is True
    assert cards["llama-3.1-8b-instant"]["configured"] is False
    assert cards["llama-3.1-8b-instant"]["price_source"] == "unset"
    assert "api_key" not in response.text


@pytest.mark.asyncio
async def test_route_endpoint_does_not_call_a_provider(client) -> None:
    response = await client.post(
        "/v1/route",
        json={
            "messages": [{"role": "user", "content": "Calculate `6*7`."}],
            "routing_policy": "balanced",
        },
    )
    assert response.status_code == 200
    body = response.json()["routing"]
    assert body["model"] == "mock-small"
    assert body["policy"] == "balanced"
    usage = await client.get("/v1/usage")
    assert usage.json()["count"] == 0


@pytest.mark.asyncio
async def test_concurrent_requests_get_distinct_ids(client) -> None:
    async def one() -> str:
        response = await client.post(
            "/v1/chat/completions",
            json={
                "messages": [{"role": "user", "content": "What is the capital of Canada?"}],
                "cache": False,
            },
        )
        assert response.status_code == 200
        return response.json()["id"]

    ids = await asyncio.gather(*[one() for _ in range(8)])
    assert len(set(ids)) == 8


def test_usage_table_has_no_prompt_column() -> None:
    names = {column.name for column in UsageRecord.__table__.columns}
    assert "prompt" not in names
    assert "messages" not in names
    assert "content" not in names
    assert "prompt_tokens" in names
