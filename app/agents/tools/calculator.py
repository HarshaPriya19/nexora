"""Safe arithmetic.

The evaluator walks a Python AST and allows only numbers and arithmetic
operators. It does not call `eval` and it does not execute names, attributes,
or function calls. Powers are limited so a short expression cannot request
an enormous integer.
"""

from __future__ import annotations

import ast
import re
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.agents.tools.base import ToolExecutionError, ToolResult, ToolValidationError

_ALLOWED_CHARS = re.compile(r"^[0-9+*/().\s-]+$")
_MAX_EXPONENT = 8
_MAX_POW_BASE = Decimal(20)
_MAX_ABS = Decimal("1e18")
_QUANTUM = Decimal("0.00000001")


class CalculatorArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expression: str = Field(min_length=1, max_length=100)


class CalculatorTool:
    name = "calculator"
    description = (
        "Evaluates one arithmetic expression. Supports +, -, *, /, parentheses, "
        "and a limited power operator. It does not execute code."
    )

    def instruction(self) -> str:
        return f'- {self.name}: {self.description} Arguments: {{"expression": "<arithmetic expression>"}}.'

    def run(self, arguments: dict[str, object]) -> ToolResult:
        try:
            parsed = CalculatorArgs.model_validate(arguments)
        except ValidationError as exc:
            raise ToolValidationError("expression is missing or not a string") from exc
        result = evaluate_expression(parsed.expression)
        payload = f'{{"expression":{json_quote(parsed.expression)},"result":{json_quote(result)}}}'
        return ToolResult(ok=True, content=payload)


def evaluate_expression(expression: str) -> str:
    if not _ALLOWED_CHARS.fullmatch(expression):
        raise ToolValidationError("expression contains characters that are not arithmetic")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ToolValidationError("expression syntax is invalid") from exc
    value = _eval(expression, tree)
    return format_number(value)


def format_number(value: Decimal) -> str:
    quantized = value.quantize(_QUANTUM, rounding=ROUND_HALF_UP)
    text = format(quantized.normalize(), "f")
    if text in {"-0", "-0.0"}:
        return "0"
    return text


def json_quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _eval(expression: str, node: ast.AST) -> Decimal:
    if isinstance(node, ast.Expression):
        return _eval(expression, node.body)
    if isinstance(node, ast.Constant):
        return _constant(expression, node)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _eval(expression, node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp):
        left = _eval(expression, node.left)
        right = _eval(expression, node.right)
        result = _apply(node.op, left, right)
        if abs(result) > _MAX_ABS:
            raise ToolValidationError("result is too large")
        return result
    raise ToolValidationError("unsupported expression")


def _constant(expression: str, node: ast.Constant) -> Decimal:
    if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
        raise ToolValidationError("only numeric constants are allowed")
    segment = ast.get_source_segment(expression, node)
    if segment is None:
        raise ToolValidationError("could not read a number from the expression")
    try:
        return Decimal(segment)
    except Exception as exc:
        raise ToolValidationError("invalid number") from exc


def _apply(op: ast.operator, left: Decimal, right: Decimal) -> Decimal:
    if isinstance(op, ast.Add):
        return left + right
    if isinstance(op, ast.Sub):
        return left - right
    if isinstance(op, ast.Mult):
        return left * right
    if isinstance(op, ast.Div):
        if right == 0:
            raise ToolExecutionError("division by zero")
        return left / right
    if isinstance(op, ast.Pow):
        if right != right.to_integral_value() or right < 0 or right > _MAX_EXPONENT:
            raise ToolValidationError("exponent must be an integer from 0 to 8")
        if abs(left) > _MAX_POW_BASE:
            raise ToolValidationError("power base is too large")
        return left ** int(right)
    raise ToolValidationError("operator is not allowed")
