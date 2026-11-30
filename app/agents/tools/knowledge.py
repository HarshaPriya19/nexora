"""Exact-key lookup against the local JSON knowledge base.

The tool does not do fuzzy search. Unknown keys are a failed observation,
not an exception, so the agent loop can record them and continue until its
step limit.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.agents.tools.base import ToolResult, ToolValidationError


class KnowledgeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(pattern=r"^[a-z0-9_]{1,64}$")


class KnowledgeLookupTool:
    name = "knowledge_lookup"
    description = "Retrieves one exact key from the local knowledge base. It does not search free text."

    def __init__(self, path: Path) -> None:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not payload:
            raise ValueError(f"Knowledge base at {path} must be a non-empty object")
        self._facts = {str(key): str(value) for key, value in payload.items()}

    def instruction(self) -> str:
        return f'- {self.name}: {self.description} Arguments: {{"key": "<exact key>"}}.'

    def facts(self) -> dict[str, str]:
        return dict(self._facts)

    def run(self, arguments: dict[str, object]) -> ToolResult:
        try:
            parsed = KnowledgeArgs.model_validate(arguments)
        except ValidationError as exc:
            raise ToolValidationError("key is missing or has an invalid shape") from exc
        value = self._facts.get(parsed.key)
        if value is None:
            content = json.dumps({"error": "unknown_key", "key": parsed.key}, sort_keys=True)
            return ToolResult(ok=False, content=content, error_code="unknown_key")
        content = json.dumps({"key": parsed.key, "value": value}, sort_keys=True)
        return ToolResult(ok=True, content=content)
