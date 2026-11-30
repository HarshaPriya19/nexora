"""Rule-based stand-in used by the mock provider during agent turns.

The cheap tier and the strong tier share the parser and differ in two places:

1. The cheap tier cannot chain tools. After the first observation it answers
   with that observation and stops.
2. When a task mentions both a calculation and a knowledge key, the cheap tier
   calls the knowledge tool. The strong tier follows the calculation unless
   the task explicitly sequences a lookup first.

Neither tier reads the knowledge base itself. A lookup value appears only when
a tool message already contains it. That keeps the fixture from cheating.

These are capability fixtures for the evaluation harness, not a model ranking.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

PARAMETRIC: tuple[tuple[str, str], ...] = (
    ("capital of france", "Paris"),
    ("capital of japan", "Tokyo"),
    ("capital of italy", "Rome"),
    ("capital of canada", "Ottawa"),
    ("chemical symbol for water", "H2O"),
    ("planets in the solar system", "8"),
    ("boiling point of water in celsius", "100"),
    ("freezing point of water in celsius", "0"),
    ("number of continents", "7"),
    ("largest planet in the solar system", "Jupiter"),
)

_CALCULATE = re.compile(r"[Cc]alculate `([^`]+)`")
_KEY = re.compile(r"key `([a-z0-9_]+)`", re.IGNORECASE)
_MUL = re.compile(r"multiply the numeric value by `(\d+)`", re.IGNORECASE)
_ADD = re.compile(r"add `(\d+)` to the numeric value", re.IGNORECASE)
_SUB = re.compile(r"subtract `(\d+)` from the numeric value", re.IGNORECASE)
_DIV = re.compile(r"divide the numeric value by `(\d+)`", re.IGNORECASE)
_BOUNDED_PRODUCT = re.compile(r"(\d+)\*(\d+)")


@dataclass(frozen=True)
class TaskSignals:
    math_expression: str | None
    knowledge_keys: tuple[str, ...]
    sequence: bool
    forbid_tools: bool
    multiply_by: str | None
    add: str | None
    subtract: str | None
    divide_by: str | None

    @property
    def has_math(self) -> bool:
        return self.math_expression is not None or any((self.multiply_by, self.add, self.subtract, self.divide_by))

    @property
    def has_knowledge(self) -> bool:
        return bool(self.knowledge_keys)


def extract_signals(task: str) -> TaskSignals:
    calculated = _CALCULATE.search(task)
    expression = calculated.group(1).replace(" ", "") if calculated else None
    multiply = _MUL.search(task)
    add = _ADD.search(task)
    subtract = _SUB.search(task)
    divide = _DIV.search(task)
    has_followup = any((multiply, add, subtract, divide))
    return TaskSignals(
        math_expression=expression,
        knowledge_keys=tuple(_KEY.findall(task)),
        sequence=bool(re.search(r"\bthen\b", task, re.IGNORECASE)) and has_followup,
        forbid_tools="do not use tools" in task.lower(),
        multiply_by=multiply.group(1) if multiply else None,
        add=add.group(1) if add else None,
        subtract=subtract.group(1) if subtract else None,
        divide_by=divide.group(1) if divide else None,
    )


def parametric_answer(task: str) -> str | None:
    lowered = task.lower()
    for phrase, answer in PARAMETRIC:
        if phrase in lowered:
            return answer
    return None


def decide_action(tier: str, messages: list[dict[str, str]]) -> dict[str, object]:
    task = _first_user_text(messages)
    signals = extract_signals(task)
    observations = _tool_observations(messages)
    if tier == "cheap":
        return _cheap(task, signals, observations)
    if tier == "strong":
        return _strong(task, signals, observations)
    raise ValueError(f"Unknown mock tier '{tier}'")


def _cheap(
    task: str,
    signals: TaskSignals,
    observations: list[dict[str, object]],
) -> dict[str, object]:
    if observations:
        return _final(_observation_answer(observations[-1]))
    if signals.forbid_tools and not (signals.has_math and signals.has_knowledge):
        return _final(_memory_answer(task, signals))
    if signals.has_math and signals.has_knowledge and not signals.sequence:
        return _tool("knowledge_lookup", {"key": signals.knowledge_keys[0]})
    if signals.sequence and signals.has_knowledge:
        return _tool("knowledge_lookup", {"key": signals.knowledge_keys[0]})
    if signals.math_expression:
        return _tool("calculator", {"expression": signals.math_expression})
    if signals.has_knowledge:
        return _tool("knowledge_lookup", {"key": signals.knowledge_keys[0]})
    return _final(_memory_answer(task, signals))


def _strong(
    task: str,
    signals: TaskSignals,
    observations: list[dict[str, object]],
) -> dict[str, object]:
    if signals.forbid_tools:
        return _final(_memory_answer(task, signals))
    if signals.sequence and signals.has_knowledge:
        if not observations:
            return _tool("knowledge_lookup", {"key": signals.knowledge_keys[0]})
        if not _has_result(observations):
            followup = _followup_expression(signals, str(observations[-1].get("value", "")))
            if followup:
                return _tool("calculator", {"expression": followup})
        return _final(_latest_answer(observations))
    if signals.math_expression:
        if not observations:
            return _tool("calculator", {"expression": signals.math_expression})
        return _final(_latest_answer(observations))
    if signals.has_knowledge:
        if not observations:
            return _tool("knowledge_lookup", {"key": signals.knowledge_keys[0]})
        return _final(_latest_answer(observations))
    return _final(_memory_answer(task, signals))


def _memory_answer(task: str, signals: TaskSignals) -> str:
    if signals.forbid_tools and signals.math_expression:
        bounded = _bounded_product(signals.math_expression)
        if bounded is not None:
            return bounded
    known = parametric_answer(task)
    if known is not None:
        return known
    return "I do not know."


def _bounded_product(expression: str) -> str | None:
    match = _BOUNDED_PRODUCT.fullmatch(expression)
    if match is None:
        return None
    left = int(match.group(1))
    right = int(match.group(2))
    if left <= 20 and right <= 20:
        return str(left * right)
    return None


def _followup_expression(signals: TaskSignals, observed_value: str) -> str | None:
    if signals.multiply_by:
        return f"{observed_value}*{signals.multiply_by}"
    if signals.add:
        return f"{observed_value}+{signals.add}"
    if signals.subtract:
        return f"{observed_value}-{signals.subtract}"
    if signals.divide_by:
        return f"{observed_value}/{signals.divide_by}"
    return None


def _tool_observations(messages: list[dict[str, str]]) -> list[dict[str, object]]:
    observations: list[dict[str, object]] = []
    for message in messages:
        if message.get("role") != "tool":
            continue
        try:
            payload = json.loads(message.get("content", ""))
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            observations.append(payload)
    return observations


def _first_user_text(messages: list[dict[str, str]]) -> str:
    for message in messages:
        if message.get("role") == "user":
            return message.get("content", "")
    return ""


def _observation_answer(observation: dict[str, object]) -> str:
    if "result" in observation:
        return str(observation["result"])
    if "value" in observation:
        return str(observation["value"])
    return "I do not know."


def _latest_answer(observations: list[dict[str, object]]) -> str:
    for observation in reversed(observations):
        if "result" in observation:
            return str(observation["result"])
    return _observation_answer(observations[-1])


def _has_result(observations: list[dict[str, object]]) -> bool:
    return any("result" in observation for observation in observations)


def _tool(name: str, arguments: dict[str, str]) -> dict[str, object]:
    return {"type": "tool_call", "name": name, "arguments": arguments}


def _final(answer: str) -> dict[str, object]:
    return {"type": "final", "answer": answer}
