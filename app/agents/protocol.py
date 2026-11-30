"""Agent protocol shared by the executor and recognised by the mock fixture."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

PROTOCOL_MARKER = "GATEWAY_AGENT_PROTOCOL_V1"


class ProtocolError(Exception):
    pass


class ToolCallAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: str = Field(pattern="^tool_call$")
    name: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any]


class FinalAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: str = Field(pattern="^final$")
    answer: str


def build_system_prompt(tool_lines: list[str]) -> str:
    tools = "\n".join(tool_lines)
    return (
        "You are a task agent inside an evaluation gateway.\n"
        f"Protocol marker: {PROTOCOL_MARKER}\n"
        "Reply with one JSON object and no other text.\n"
        'Tool call: {"type":"tool_call","name":"<tool>","arguments":{...}}\n'
        'Final answer: {"type":"final","answer":"<string>"}\n'
        "Tools:\n"
        f"{tools}\n"
        "Rules:\n"
        "- Call a tool only when the task needs a calculation or a knowledge-base value.\n"
        "- If the task says not to use tools, do not call one.\n"
        "- Never invent a knowledge-base value. Call knowledge_lookup instead.\n"
        "- Use one tool call at a time and read the tool result before the next step.\n"
        "- If no tool is needed and you do not know the answer, the final answer is exactly: "
        "I do not know.\n"
    )


def parse_action(text: str) -> ToolCallAction | FinalAction:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise ProtocolError("model reply did not contain a JSON object")
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ProtocolError("model reply was not valid JSON") from exc
    if not isinstance(payload, dict):
        raise ProtocolError("model reply JSON was not an object")
    action_type = payload.get("type")
    try:
        if action_type == "tool_call":
            return ToolCallAction.model_validate(payload)
        if action_type == "final":
            return FinalAction.model_validate(payload)
    except ValidationError as exc:
        raise ProtocolError("model reply did not match the agent protocol") from exc
    raise ProtocolError("model reply type was not tool_call or final")
