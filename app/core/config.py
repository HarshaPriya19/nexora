"""Runtime settings.

Environment variables override defaults. Field names map to upper-case variables
(`database_url` -> `DATABASE_URL`). A `.env` file is loaded only by the server
entrypoint, not by tests.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Process configuration. Construct this explicitly in tests so ambient env can be overridden."""

    model_config = SettingsConfigDict(extra="ignore")

    app_name: str = "Intelligent LLM Gateway"
    environment: str = "local"
    log_level: str = "INFO"
    log_json: bool = True
    database_url: str = "sqlite+aiosqlite:///./data/gateway.db"
    auto_create_schema: bool = True
    redis_url: str | None = None
    cache_backend: str = "auto"
    cache_enabled: bool = True
    cache_ttl_seconds: int = 300
    gateway_api_key: str | None = None
    request_timeout_seconds: float = 30.0
    max_request_body_bytes: int = 1_000_000
    max_retries: int = 2
    retry_backoff_seconds: float = 0.2
    retry_backoff_max_seconds: float = 2.0
    retry_jitter_seconds: float = 0.05
    circuit_failure_threshold: int = 5
    circuit_recovery_seconds: float = 30.0
    enabled_providers: str = "mock"
    groq_api_key: str | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    gemini_api_key: str | None = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    default_routing_policy: str = "balanced"
    pricing_path: str = "config/pricing.json"
    routing_path: str = "config/routing.json"
    catalog_path: str = "config/models.json"
    knowledge_base_path: str = "benchmarks/knowledge_base.json"
    dataset_path: str = "benchmarks/tasks.json"
    results_dir: str = "benchmarks/results"
    log_prompts: bool = False
    store_agent_tasks: bool = True
    agent_max_steps: int = 6
    agent_max_tool_calls: int = 4
    agent_timeout_seconds: float = 20.0

    @field_validator(
        "redis_url",
        "gateway_api_key",
        "groq_api_key",
        "gemini_api_key",
        mode="before",
    )
    @classmethod
    def empty_string_is_none(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("cache_backend")
    @classmethod
    def cache_backend_known(cls, value: str) -> str:
        allowed = {"auto", "memory", "redis"}
        if value not in allowed:
            raise ValueError(f"cache_backend must be one of {sorted(allowed)}")
        return value

    @field_validator("default_routing_policy")
    @classmethod
    def policy_known(cls, value: str) -> str:
        allowed = {"cost", "quality", "balanced"}
        if value not in allowed:
            raise ValueError(f"default_routing_policy must be one of {sorted(allowed)}")
        return value

    @field_validator("max_retries")
    @classmethod
    def retries_capped(cls, value: int) -> int:
        if value < 0 or value > 5:
            raise ValueError("max_retries must be between 0 and 5")
        return value

    @field_validator("agent_max_steps")
    @classmethod
    def steps_capped(cls, value: int) -> int:
        if value < 1 or value > 12:
            raise ValueError("agent_max_steps must be between 1 and 12")
        return value

    @field_validator("agent_max_tool_calls")
    @classmethod
    def tool_calls_capped(cls, value: int) -> int:
        if value < 0 or value > 8:
            raise ValueError("agent_max_tool_calls must be between 0 and 8")
        return value

    @field_validator("request_timeout_seconds", "agent_timeout_seconds")
    @classmethod
    def timeouts_bounded(cls, value: float) -> float:
        if value <= 0 or value > 120:
            raise ValueError("timeouts must be greater than 0 and at most 120 seconds")
        return value

    @field_validator("cache_ttl_seconds")
    @classmethod
    def ttl_bounded(cls, value: int) -> int:
        if value < 1 or value > 86_400:
            raise ValueError("cache_ttl_seconds must be between 1 and 86400")
        return value

    @field_validator("log_prompts")
    @classmethod
    def prompts_stay_off(cls, value: bool) -> bool:
        # The flag exists so the decision is visible. Persisting prompts is out of scope.
        if value:
            raise ValueError("LOG_PROMPTS must stay false; this build does not store prompt text")
        return value

    def provider_allowlist(self) -> set[str]:
        return {item.strip() for item in self.enabled_providers.split(",") if item.strip()}

    def resolved_cache_backend(self) -> str:
        if self.cache_backend == "auto":
            return "redis" if self.redis_url else "memory"
        if self.cache_backend == "redis" and not self.redis_url:
            raise ValueError("CACHE_BACKEND=redis requires REDIS_URL")
        return self.cache_backend

    def path(self, value: str) -> Path:
        path = Path(value)
        if path.is_absolute():
            return path
        return project_root() / path


@lru_cache
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
