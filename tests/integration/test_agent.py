import json

import pytest
from tests.conftest import http_client, make_settings
from tests.fakes import ScriptedProvider

from app.main import create_app
from app.providers.base import ModelCatalog, ModelSpec, ProviderChatResponse


def _response(payload: dict[str, object]) -> ProviderChatResponse:
    return ProviderChatResponse(
        text=json.dumps(payload),
        prompt_tokens=5,
        completion_tokens=5,
        token_source="actual",
    )


@pytest.mark.asyncio
async def test_agent_solves_a_calculation_with_the_mock(client) -> None:
    response = await client.post(
        "/v1/agents/run",
        json={"task": "Calculate `6*7`.", "routing_policy": "balanced"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["final_response"] == "42"
    assert body["model"] == "mock-small"
    tool_steps = [step for step in body["trace"] if step["type"] == "tool_call"]
    assert tool_steps[0]["name"] == "calculator"
    assert tool_steps[0]["arguments"] == {"expression": "6*7"}
    assert tool_steps[0]["ok"] is True


@pytest.mark.asyncio
async def test_invalid_tool_arguments_are_rejected_without_executing_code(tmp_path) -> None:
    provider = ScriptedProvider(
        "primary",
        [
            _response(
                {
                    "type": "tool_call",
                    "name": "calculator",
                    "arguments": {"expression": "__import__('os')"},
                }
            ),
            _response({"type": "final", "answer": "stopped"}),
        ],
    )
    application = create_app(
        make_settings(tmp_path),
        providers={"primary": provider},
        catalog=ModelCatalog(
            models=[ModelSpec("fake-small", "primary", "cheap", 1, 1000, True, True)],
            fallback_map={},
        ),
    )
    async with http_client(application) as client:
        response = await client.post(
            "/v1/agents/run",
            json={"task": "Calculate `1+1`.", "model": "fake-small"},
        )
    assert response.status_code == 200
    body = response.json()
    tool_steps = [step for step in body["trace"] if step["type"] == "tool_call"]
    assert tool_steps[0]["ok"] is False
    assert tool_steps[0]["error_code"] == "invalid_arguments"
    assert body["final_response"] == "stopped"


@pytest.mark.asyncio
async def test_agent_stops_at_the_tool_call_limit(tmp_path) -> None:
    provider = ScriptedProvider(
        "primary",
        [
            _response(
                {
                    "type": "tool_call",
                    "name": "calculator",
                    "arguments": {"expression": f"1+{index}"},
                }
            )
            for index in range(1, 6)
        ],
    )
    application = create_app(
        make_settings(tmp_path, agent_max_tool_calls=2, agent_max_steps=6),
        providers={"primary": provider},
        catalog=ModelCatalog(
            models=[ModelSpec("fake-small", "primary", "cheap", 1, 1000, True, True)],
            fallback_map={},
        ),
    )
    async with http_client(application) as client:
        response = await client.post(
            "/v1/agents/run",
            json={"task": "Calculate `1+1`.", "model": "fake-small"},
        )
    body = response.json()
    assert body["status"] == "failed"
    assert body["error_code"] == "max_tool_calls"
    assert body["tool_call_count"] == 2
