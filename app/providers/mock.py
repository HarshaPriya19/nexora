"""Deterministic stand-in for an LLM.

This is not a language model and it is not an evaluation of Groq, Gemini, or
Ollama. Cheap and strong tiers follow different written rules so the gateway,
agent loop, and benchmark can run with no network and no API key.

The rules live in `mock_policy`. Read that file before quoting a pass rate.
"""

from __future__ import annotations

import json

from app.agents.protocol import PROTOCOL_MARKER
from app.providers.base import LLMProvider, ProviderChatRequest, ProviderChatResponse
from app.providers.mock_policy import decide_action, parametric_answer
from app.usage.tokens import estimate_messages, estimate_text


class MockProvider(LLMProvider):
    name = "mock"

    def capabilities(self) -> dict[str, object]:
        return {
            "name": self.name,
            "streaming": False,
            "openai_compatible": False,
            "fixture": True,
        }

    async def chat(self, request: ProviderChatRequest) -> ProviderChatResponse:
        if _is_agent_turn(request.messages):
            tier = "cheap" if request.model.endswith("small") else "strong"
            text = json.dumps(decide_action(tier, request.messages), separators=(",", ":"))
        else:
            text = _plain_reply(request.model, request.messages)
        return ProviderChatResponse(
            text=text,
            prompt_tokens=estimate_messages(request.messages),
            completion_tokens=estimate_text(text),
            token_source="estimated",
        )


def _is_agent_turn(messages: list[dict[str, str]]) -> bool:
    return any(
        message.get("role") == "system" and PROTOCOL_MARKER in message.get("content", "") for message in messages
    )


def _plain_reply(model: str, messages: list[dict[str, str]]) -> str:
    user_text = ""
    for message in reversed(messages):
        if message.get("role") == "user":
            user_text = message.get("content", "")
            break
    known = parametric_answer(user_text)
    if known is not None:
        return known
    return f"[{model}] Mock provider received {len(user_text)} characters. No live model was called."
