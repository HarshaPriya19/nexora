"""Tool results shared by every agent tool."""

from __future__ import annotations

from dataclasses import dataclass


class ToolValidationError(Exception):
    pass


class ToolExecutionError(Exception):
    pass


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    content: str
    error_code: str | None = None


class ToolRegistry:
    def __init__(self, tools: list[object]) -> None:
        self._tools = {tool.name: tool for tool in tools}  # type: ignore[attr-defined]

    def names(self) -> list[str]:
        return sorted(self._tools)

    def instructions(self) -> list[str]:
        return [tool.instruction() for tool in self._tools.values()]  # type: ignore[attr-defined]

    def run(self, name: str, arguments: dict[str, object]) -> ToolResult:
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(
                ok=False,
                content='{"error":"unknown_tool"}',
                error_code="unknown_tool",
            )
        try:
            return tool.run(arguments)  # type: ignore[attr-defined]
        except ToolValidationError as exc:
            return ToolResult(
                ok=False,
                content=f'{{"error":"invalid_arguments","message":{json_string(str(exc))}}}',
                error_code="invalid_arguments",
            )
        except ToolExecutionError as exc:
            return ToolResult(
                ok=False,
                content=f'{{"error":"tool_error","message":{json_string(str(exc))}}}',
                error_code="tool_error",
            )


def json_string(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'
