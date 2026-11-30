"""Explainable request features.

The classifier is a ordered list of heuristics. It is not a trained model.
Each signal is recorded so a routing decision can say which rule fired.
"""

from __future__ import annotations

import re

from app.routing.models import RequestFeatures
from app.routing.policies import RoutingRules
from app.usage.tokens import estimate_text

_CODE_FENCE = "```"
_CODE_LINE = re.compile(r"(?m)^(def |class |function |import |from )")
_CALCULATE = re.compile(r"[Cc]alculate `[^`]+`")
_KEY = re.compile(r"key `([a-z0-9_]+)`", re.IGNORECASE)
_FOLLOWUP = re.compile(
    r"multiply the numeric value by `|add `\d+` to the numeric value|"
    r"subtract `\d+` from the numeric value|divide the numeric value by `",
    re.IGNORECASE,
)
_REASONING = ("step by step", "explain why", "prove ", "chain of thought")


def classify(text: str, rules: RoutingRules) -> RequestFeatures:
    lowered = text.lower()
    has_code = _CODE_FENCE in text or _CODE_LINE.search(text) is not None
    has_math = _CALCULATE.search(text) is not None or _FOLLOWUP.search(text) is not None
    has_knowledge = _KEY.search(text) is not None
    sequence = bool(re.search(r"\bthen\b", lowered)) and has_math and has_knowledge
    forbid = "do not use tools" in lowered
    structured = "json" in lowered and ("schema" in lowered or "structured" in lowered)
    reasoning_hits = sum(1 for marker in _REASONING if marker in lowered)

    signals: list[str] = []
    if has_code:
        signals.append("code")
    if has_math:
        signals.append("math")
    if has_knowledge:
        signals.append("knowledge_lookup")
    if sequence:
        signals.append("multi_step_connector")
    if forbid:
        signals.append("tool_constraint")
    if structured:
        signals.append("structured_output")
    if reasoning_hits:
        signals.append("reasoning_language")
    signals.append(f"chars:{len(text)}")

    if has_code:
        category = "code"
        complexity = "medium"
    elif sequence:
        category = "multi_step"
        complexity = "high"
    elif has_math and has_knowledge:
        category = "ambiguous_tool"
        complexity = "high"
    elif forbid:
        category = "constraint"
        complexity = "high" if has_math or has_knowledge else "low"
    elif structured:
        category = "structured"
        complexity = "medium"
    elif has_math:
        category = "mathematical_reasoning"
        expression = _CALCULATE.search(text)
        complexity = "medium" if expression and "(" in expression.group(0) else "low"
    elif has_knowledge:
        category = "knowledge_retrieval"
        complexity = "low"
    elif reasoning_hits:
        category = "reasoning"
        complexity = "high" if reasoning_hits >= 2 else "medium"
    else:
        category = "chat"
        complexity = "low"

    if len(text) >= rules.high_complexity_chars:
        complexity = "high"
    elif len(text) >= rules.medium_complexity_chars and complexity == "low":
        complexity = "medium"

    return RequestFeatures(
        char_length=len(text),
        estimated_input_tokens=estimate_text(text),
        task_category=category,
        complexity=complexity,
        signals=tuple(signals),
    )


def text_from_messages(messages: list[dict[str, str]]) -> str:
    """Route on user text only.

    The agent system prompt names every tool. Including it would make every
    agent task look ambiguous. Callers that already know the user task should
    pass that task alone.
    """

    user_parts = [message["content"] for message in messages if message.get("role") == "user"]
    if user_parts:
        return "\n".join(user_parts)
    return "\n".join(message.get("content", "") for message in messages)
