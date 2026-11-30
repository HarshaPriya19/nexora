"""Character heuristic for token counts.

Real providers that return `usage` are recorded as actual. This function is
only a fallback. It is `ceil(characters / 4)` over the UTF-8 length of the
Python string (code points, not a tokenizer). Empty text is zero tokens.
"""

from __future__ import annotations


def estimate_text(text: str) -> int:
    if not text:
        return 0
    return (len(text) + 3) // 4


def estimate_messages(messages: list[dict[str, str]]) -> int:
    if not messages:
        return 0
    rendered = "\n".join(f"{message.get('role', '')}:{message.get('content', '')}" for message in messages)
    return estimate_text(rendered)
