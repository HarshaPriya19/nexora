import logging

from app.core.logging import RedactFilter


def test_redact_filter_removes_prompt_and_credentials() -> None:
    record = logging.LogRecord("app", logging.INFO, __file__, 1, "request_completed", (), None)
    record.prompt = "secret task"
    record.api_key = "sk-test"
    record.model = "mock-small"
    assert RedactFilter().filter(record) is True
    assert record.prompt == "[redacted]"
    assert record.api_key == "[redacted]"
    assert record.model == "mock-small"
