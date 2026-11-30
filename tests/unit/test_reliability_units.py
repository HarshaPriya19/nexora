import pytest

from app.reliability.circuit_breaker import CircuitBreaker
from app.reliability.retry import backoff_seconds


def test_circuit_opens_and_allows_one_probe() -> None:
    clock = {"now": 0.0}
    breaker = CircuitBreaker(2, 10, clock=lambda: clock["now"])
    assert breaker.allow("mock") is True
    breaker.record_failure("mock")
    assert breaker.status("mock") == "closed"
    breaker.record_failure("mock")
    assert breaker.status("mock") == "open"
    assert breaker.allow("mock") is False
    clock["now"] = 10
    assert breaker.allow("mock") is True
    assert breaker.allow("mock") is False
    breaker.record_success("mock")
    assert breaker.status("mock") == "closed"
    assert breaker.allow("mock") is True


def test_half_open_failure_opens_again() -> None:
    clock = {"now": 0.0}
    breaker = CircuitBreaker(1, 5, clock=lambda: clock["now"])
    breaker.record_failure("mock")
    clock["now"] = 5
    assert breaker.allow("mock") is True
    breaker.record_failure("mock")
    assert breaker.status("mock") == "open"
    assert breaker.allow("mock") is False


def test_backoff_is_capped() -> None:
    assert backoff_seconds(0, base_seconds=0.2, max_seconds=2, jitter_seconds=0) == 0.2
    assert backoff_seconds(1, base_seconds=0.2, max_seconds=2, jitter_seconds=0) == 0.4
    assert backoff_seconds(8, base_seconds=0.2, max_seconds=2, jitter_seconds=0) == 2


def test_threshold_must_be_positive() -> None:
    with pytest.raises(ValueError):
        CircuitBreaker(0, 1)
