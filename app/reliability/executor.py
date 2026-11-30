"""Provider call with retry, fallback, and the circuit breaker.

The visited-model set stops a fallback map from cycling. Non-retryable errors
such as HTTP 401 are returned immediately for that model and do not increase
the circuit failure count.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from app.providers.base import (
    LLMProvider,
    ModelCatalog,
    ModelSpec,
    ProviderChatRequest,
    ProviderChatResponse,
    ProviderError,
)
from app.reliability.circuit_breaker import CircuitBreaker
from app.reliability.fallback import fallback_chain
from app.reliability.retry import backoff_seconds

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReliabilityEvent:
    event: str
    provider: str | None = None
    model: str | None = None
    attempt: int | None = None
    status_code: int | None = None
    detail: str | None = None


@dataclass
class ExecutionOutcome:
    response: ProviderChatResponse
    provider: str
    model: str
    retry_count: int
    fallback_used: bool
    events: list[ReliabilityEvent] = field(default_factory=list)


class AllProvidersFailed(Exception):
    def __init__(
        self,
        message: str,
        *,
        last_error: ProviderError | None,
        events: list[ReliabilityEvent],
    ) -> None:
        super().__init__(message)
        self.last_error = last_error
        self.events = events


class ReliableCaller:
    def __init__(
        self,
        *,
        providers: dict[str, LLMProvider],
        catalog: ModelCatalog,
        breaker: CircuitBreaker,
        max_retries: int,
        backoff_base_seconds: float,
        backoff_max_seconds: float,
        jitter_seconds: float,
    ) -> None:
        self.providers = providers
        self.catalog = catalog
        self.breaker = breaker
        self.max_retries = max_retries
        self.backoff_base_seconds = backoff_base_seconds
        self.backoff_max_seconds = backoff_max_seconds
        self.jitter_seconds = jitter_seconds

    async def execute(
        self,
        request: ProviderChatRequest,
        primary: ModelSpec,
        request_id: str,
    ) -> ExecutionOutcome:
        chain = fallback_chain(self.catalog, primary, set(self.providers))
        events: list[ReliabilityEvent] = []
        last_error: ProviderError | None = None
        for index, spec in enumerate(chain):
            if not self.breaker.allow(spec.provider):
                events.append(
                    ReliabilityEvent(
                        event="circuit_open",
                        provider=spec.provider,
                        model=spec.id,
                        detail="provider circuit is open",
                    )
                )
                logger.warning(
                    "circuit_open",
                    extra={"request_id": request_id, "provider": spec.provider, "model": spec.id},
                )
                continue
            outcome = await self._attempt_model(
                spec=spec,
                request=request,
                request_id=request_id,
                events=events,
                fallback_used=index > 0,
            )
            if isinstance(outcome, ExecutionOutcome):
                outcome.events = events
                return outcome
            last_error = outcome
            if not last_error.retryable:
                break
            if index < len(chain) - 1:
                events.append(
                    ReliabilityEvent(
                        event="fallback",
                        provider=spec.provider,
                        model=spec.id,
                        status_code=last_error.status_code,
                        detail=last_error.message,
                    )
                )
                logger.warning(
                    "provider_fallback",
                    extra={
                        "request_id": request_id,
                        "provider": spec.provider,
                        "model": spec.id,
                        "status_code": last_error.status_code,
                    },
                )
        raise AllProvidersFailed(
            "Every configured provider failed",
            last_error=last_error,
            events=events,
        )

    async def _attempt_model(
        self,
        *,
        spec: ModelSpec,
        request: ProviderChatRequest,
        request_id: str,
        events: list[ReliabilityEvent],
        fallback_used: bool,
    ) -> ExecutionOutcome | ProviderError:
        provider = self.providers[spec.provider]
        model_request = ProviderChatRequest(
            model=spec.id,
            messages=request.messages,
            temperature=request.temperature,
            max_tokens=request.max_tokens,
            timeout_seconds=request.timeout_seconds,
        )
        last_error: ProviderError | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = await asyncio.wait_for(
                    provider.chat(model_request),
                    timeout=request.timeout_seconds,
                )
            except TimeoutError as exc:
                last_error = ProviderError(
                    f"{spec.provider} timed out",
                    provider=spec.provider,
                    model=spec.id,
                    retryable=True,
                    status_code=504,
                )
                last_error.__cause__ = exc
            except ProviderError as exc:
                last_error = exc
            else:
                self.breaker.record_success(spec.provider)
                return ExecutionOutcome(
                    response=response,
                    provider=spec.provider,
                    model=spec.id,
                    retry_count=attempt,
                    fallback_used=fallback_used,
                )
            assert last_error is not None
            if last_error.retryable and attempt < self.max_retries:
                wait = self._wait_seconds(last_error, attempt, events, spec)
                if wait is None:
                    break
                events.append(
                    ReliabilityEvent(
                        event="retry",
                        provider=spec.provider,
                        model=spec.id,
                        attempt=attempt + 1,
                        status_code=last_error.status_code,
                        detail=last_error.message,
                    )
                )
                logger.warning(
                    "provider_retry",
                    extra={
                        "request_id": request_id,
                        "provider": spec.provider,
                        "model": spec.id,
                        "attempt": attempt + 1,
                        "status_code": last_error.status_code,
                    },
                )
                if wait > 0:
                    await asyncio.sleep(wait)
                continue
            break
        if last_error is not None and last_error.retryable:
            self.breaker.record_failure(spec.provider)
        return last_error or ProviderError(
            "provider failed",
            provider=spec.provider,
            model=spec.id,
            retryable=False,
        )

    def _wait_seconds(
        self,
        error: ProviderError,
        attempt: int,
        events: list[ReliabilityEvent],
        spec: ModelSpec,
    ) -> float | None:
        if error.retry_after_seconds is not None and error.retry_after_seconds > self.backoff_max_seconds:
            events.append(
                ReliabilityEvent(
                    event="retry_after_exceeds_cap",
                    provider=spec.provider,
                    model=spec.id,
                    attempt=attempt + 1,
                    status_code=error.status_code,
                    detail="retry-after is longer than the configured cap, so the gateway falls back",
                )
            )
            return None
        if error.retry_after_seconds is not None:
            return error.retry_after_seconds
        return backoff_seconds(
            attempt,
            base_seconds=self.backoff_base_seconds,
            max_seconds=self.backoff_max_seconds,
            jitter_seconds=self.jitter_seconds,
        )
