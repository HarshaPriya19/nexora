"""Circuit breaker.

State is in memory for this process. Two API workers do not share it. That is
acceptable for a single-container deployment and the wrong tool for a large
multi-node fleet; a shared store would be a later change behind this class.

Only retryable upstream failures count. An authentication error is a
configuration problem, not an outage, so it does not open the circuit.
"""

from __future__ import annotations

import time
from collections.abc import Callable


class CircuitBreaker:
    def __init__(
        self,
        failure_threshold: int,
        recovery_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1")
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self._clock = clock
        self._states: dict[str, dict[str, object]] = {}

    def allow(self, provider: str) -> bool:
        state = self._state(provider)
        if state["status"] == "open":
            opened_at = float(state["opened_at"])
            if self._clock() - opened_at >= self.recovery_seconds:
                state["status"] = "half_open"
                state["probe_in_flight"] = True
                return True
            return False
        if state["status"] == "half_open":
            if state["probe_in_flight"]:
                return False
            state["probe_in_flight"] = True
            return True
        return True

    def record_success(self, provider: str) -> None:
        self._states[provider] = {
            "status": "closed",
            "failures": 0,
            "opened_at": None,
            "probe_in_flight": False,
        }

    def record_failure(self, provider: str) -> None:
        state = self._state(provider)
        state["probe_in_flight"] = False
        failures = int(state["failures"]) + 1
        state["failures"] = failures
        if failures >= self.failure_threshold or state["status"] == "half_open":
            state["status"] = "open"
            state["opened_at"] = self._clock()

    def status(self, provider: str) -> str:
        return str(self._state(provider)["status"])

    def _state(self, provider: str) -> dict[str, object]:
        return self._states.setdefault(
            provider,
            {
                "status": "closed",
                "failures": 0,
                "opened_at": None,
                "probe_in_flight": False,
            },
        )
