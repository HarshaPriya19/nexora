import pytest

from app.caching.keys import cache_decision, cache_key
from app.caching.memory import MemoryCache


def test_cache_key_changes_when_model_or_temperature_changes() -> None:
    messages = [{"role": "user", "content": "hello"}]
    first = cache_key(model="mock-small", messages=messages, temperature=0, max_tokens=None, policy="balanced")
    same = cache_key(model="mock-small", messages=messages, temperature=0, max_tokens=None, policy="balanced")
    other_model = cache_key(model="mock-large", messages=messages, temperature=0, max_tokens=None, policy="balanced")
    other_policy = cache_key(model="mock-small", messages=messages, temperature=0, max_tokens=None, policy="cost")
    assert first == same
    assert first != other_model
    assert first != other_policy


@pytest.mark.parametrize(
    ("kwargs", "status", "reason"),
    [
        (
            {"temperature": 0, "cache_flag": None, "endpoint": "chat", "cache_enabled": True},
            "miss",
            "eligible",
        ),
        (
            {"temperature": 0.2, "cache_flag": None, "endpoint": "chat", "cache_enabled": True},
            "bypass",
            "nonzero_temperature",
        ),
        (
            {"temperature": 0, "cache_flag": False, "endpoint": "chat", "cache_enabled": True},
            "bypass",
            "caller_disabled",
        ),
        (
            {"temperature": 0, "cache_flag": None, "endpoint": "agent", "cache_enabled": True},
            "bypass",
            "endpoint",
        ),
        (
            {"temperature": 0, "cache_flag": None, "endpoint": "chat", "cache_enabled": False},
            "bypass",
            "cache_disabled",
        ),
    ],
)
def test_cache_eligibility(kwargs: dict[str, object], status: str, reason: str) -> None:
    decision, because = cache_decision(messages=[{"role": "user", "content": "hello"}], **kwargs)  # type: ignore[arg-type]
    assert decision == status
    assert because == reason


def test_sensitive_text_is_not_eligible() -> None:
    status, reason = cache_decision(
        messages=[{"role": "user", "content": "email me at student@example.com"}],
        temperature=0,
        cache_flag=True,
        endpoint="chat",
        cache_enabled=True,
    )
    assert status == "bypass"
    assert reason == "sensitive"


@pytest.mark.asyncio
async def test_memory_cache_expires() -> None:
    clock = {"now": 0.0}
    cache = MemoryCache(clock=lambda: clock["now"])
    await cache.set("gw:v1:mock-small:abc", "value", ttl_seconds=10)
    assert await cache.get("gw:v1:mock-small:abc") == "value"
    clock["now"] = 11
    assert await cache.get("gw:v1:mock-small:abc") is None


@pytest.mark.asyncio
async def test_memory_cache_prefix_delete() -> None:
    cache = MemoryCache()
    await cache.set("gw:v1:mock-small:1", "a", 30)
    await cache.set("gw:v1:mock-large:1", "b", 30)
    deleted = await cache.delete_prefix("gw:v1:mock-small:")
    assert deleted == 1
    assert await cache.get("gw:v1:mock-large:1") == "b"
