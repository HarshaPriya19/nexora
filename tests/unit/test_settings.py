import pytest

from app.core.config import Settings


def test_retries_and_prompt_logging_are_bounded() -> None:
    with pytest.raises(ValueError):
        Settings(max_retries=9)
    with pytest.raises(ValueError):
        Settings(log_prompts=True)
    with pytest.raises(ValueError):
        Settings(cache_backend="disk")
