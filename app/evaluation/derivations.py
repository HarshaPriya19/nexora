"""Recompute an expected answer from a task derivation and the knowledge base.

The dataset file stores both the derivation and the expected answer. Loading
the dataset fails when they disagree, so a hand-edited answer cannot drift
away from the calculator or the knowledge base.
"""

from __future__ import annotations

from app.agents.tools.calculator import evaluate_expression
from app.providers.mock_policy import PARAMETRIC

_OPS = {"+", "-", "*", "/"}


def expected_from_derivation(task: dict[str, object], knowledge: dict[str, str]) -> dict[str, object]:
    derivation = task["derivation"]
    if not isinstance(derivation, dict):
        raise ValueError(f"{task.get('id')} derivation must be an object")
    kind = derivation["type"]
    if kind == "parametric":
        return _final(_parametric_answer(str(derivation["phrase"])), [], "exact")
    if kind == "unanswerable":
        return _final("I do not know.", [], "exact")
    if kind == "arithmetic":
        expression = str(derivation["expression"])
        return _final(
            evaluate_expression(expression),
            [_calculator(expression)],
            "numeric",
        )
    if kind == "lookup":
        key = str(derivation["key"])
        return _final(knowledge[key], [_lookup(key)], "exact")
    if kind == "lookup_math":
        key = str(derivation["key"])
        op = str(derivation["op"])
        operand = str(derivation["operand"])
        if op not in _OPS:
            raise ValueError(f"Unsupported op {op}")
        expression = f"{knowledge[key]}{op}{operand}"
        return _final(
            evaluate_expression(expression),
            [_lookup(key), _calculator(expression)],
            "numeric",
        )
    if kind == "distractor":
        expression = str(derivation["expression"])
        return _final(evaluate_expression(expression), [_calculator(expression)], "numeric")
    if kind == "forbidden_parametric":
        return _final(_parametric_answer(str(derivation["phrase"])), [], "exact")
    if kind == "forbidden_arithmetic":
        expression = str(derivation["expression"])
        return _final(evaluate_expression(expression), [], "numeric")
    raise ValueError(f"Unknown derivation type {kind}")


def _parametric_answer(phrase: str) -> str:
    facts = dict(PARAMETRIC)
    if phrase not in facts:
        raise KeyError(phrase)
    return facts[phrase]


def _lookup(key: str) -> dict[str, object]:
    return {"name": "knowledge_lookup", "arguments": {"key": key}}


def _calculator(expression: str) -> dict[str, object]:
    return {"name": "calculator", "arguments": {"expression": expression}}


def _final(answer: str, calls: list[dict[str, object]], match: str) -> dict[str, object]:
    return {
        "answer": answer,
        "tools": [call["name"] for call in calls],
        "arguments": calls,
        "answer_match": match,
    }
