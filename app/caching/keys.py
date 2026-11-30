"""Cache identity.

The key includes the model, the policy, and the generation settings. Two
policies that select the same model still miss each other's cache, so a
benchmark arm cannot accidentally reuse another arm's response.
"""

from __future__ import annotations

import hashlib
import json
import re

_SENSITIVE = re.compile(r"(?i)(api[_-]?key|password|secret|ssn|bearer\s+[a-z0-9]|[\w.+-]+@[\w-]+\.[\w.-]+)")


def cache_key(
    *,
    model: str,
    messages: list[dict[str, str]],
    temperature: float,
    max_tokens: int | None,
    policy: str,
) -> str:
    payload = {
        "v": 1,
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "policy": policy,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(encoded).hexdigest()
    return f"gw:v1:{model}:{digest}"


def cache_decision(
    *,
    messages: list[dict[str, str]],
    temperature: float,
    cache_flag: bool | None,
    endpoint: str,
    cache_enabled: bool,
) -> tuple[str, str]:
    """Return `(status, reason)` where status is hit-eligible `miss` or `bypass`.

    The caller replaces `miss` with `hit` after a successful lookup. Failed
    provider calls are never stored, so they cannot become hits later.
    """

    if not cache_enabled:
        return "bypass", "cache_disabled"
    if endpoint != "chat":
        return "bypass", "endpoint"
    if cache_flag is False:
        return "bypass", "caller_disabled"
    if temperature != 0:
        return "bypass", "nonzero_temperature"
    if any(message.get("role") == "tool" for message in messages):
        return "bypass", "tool_message"
    blob = "\n".join(message.get("content", "") for message in messages)
    if _SENSITIVE.search(blob):
        return "bypass", "sensitive"
    return "miss", "eligible"
