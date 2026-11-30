"""Retry delay.

The executor decides whether an error is retryable. This module only turns an
attempt number into a wait, capped so a misconfigured base cannot sleep for
minutes inside a request.
"""

from __future__ import annotations

import random


def backoff_seconds(
    attempt: int,
    *,
    base_seconds: float,
    max_seconds: float,
    jitter_seconds: float,
) -> float:
    delay = min(max_seconds, base_seconds * (2**attempt))
    if jitter_seconds > 0:
        delay += random.uniform(0, jitter_seconds)
    return min(delay, max_seconds)
