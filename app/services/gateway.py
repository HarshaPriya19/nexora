"""Chat orchestration.

The route handlers stay thin. This service is the request path: route, cache,
call, price, and record. It does not know about HTTP status codes except
through the gateway exceptions it raises after the usage row is written.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.caching.keys import cache_decision, cache_key
from app.caching.redis_backend import CacheError
from app.core.config import Settings
from app.core.exceptions import BadRequestError, GatewayTimeout, UpstreamUnavailable
from app.database.repositories import UsageRepository
from app.providers.base import ModelCatalog, ProviderChatRequest
from app.reliability.executor import AllProvidersFailed, ReliabilityEvent, ReliableCaller
from app.routing.engine import RoutingEngine
from app.routing.models import RoutingDecision
from app.usage.pricing import CostQuote, PricingRegistry
from app.usage.tracker import build_usage_record

logger = logging.getLogger(__name__)


@dataclass
class GatewayResult:
    request_id: str
    text: str
    decision: RoutingDecision
    served_provider: str
    served_model: str
    prompt_tokens: int
    completion_tokens: int
    token_source: str
    quote: CostQuote
    latency_ms: float
    cache_status: str
    cache_reason: str
    retry_count: int
    fallback_used: bool
    events: list[ReliabilityEvent] = field(default_factory=list)
    accounting_status: str = "recorded"


class GatewayService:
    def __init__(
        self,
        *,
        settings: Settings,
        router: RoutingEngine,
        caller: ReliableCaller,
        cache: object,
        pricing: PricingRegistry,
        catalog: ModelCatalog,
    ) -> None:
        self.settings = settings
        self.router = router
        self.caller = caller
        self.cache = cache
        self.pricing = pricing
        self.catalog = catalog

    async def complete(
        self,
        *,
        session: AsyncSession,
        messages: list[dict[str, str]],
        policy: str | None,
        model: str | None,
        temperature: float,
        max_tokens: int | None,
        cache: bool | None,
        endpoint: str,
        request_id: str | None = None,
        pinned: RoutingDecision | None = None,
    ) -> GatewayResult:
        started = time.perf_counter()
        request_id = request_id or str(uuid4())
        decision = pinned or self._decide(messages, policy, model)
        cache_status, cache_reason = cache_decision(
            messages=messages,
            temperature=temperature,
            cache_flag=cache,
            endpoint=endpoint,
            cache_enabled=self.settings.cache_enabled,
        )
        if cache_status == "miss":
            cached = await self._read_cache(decision, messages, temperature, max_tokens, cache_status)
            if cached is not None:
                payload, cache_status, cache_reason = cached
                return await self._finish_cached(
                    session=session,
                    request_id=request_id,
                    endpoint=endpoint,
                    decision=decision,
                    payload=payload,
                    cache_reason=cache_reason,
                    started=started,
                )
        spec = self.catalog.get(decision.model)
        if spec is None:
            raise BadRequestError(f"Model '{decision.model}' is not available", code="model_not_available")
        provider_request = ProviderChatRequest(
            model=spec.id,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=self.settings.request_timeout_seconds,
        )
        try:
            outcome = await self.caller.execute(provider_request, spec, request_id)
        except AllProvidersFailed as exc:
            await self._record(
                session=session,
                request_id=request_id,
                endpoint=endpoint,
                decision=decision,
                served_provider=decision.provider,
                served_model=decision.model,
                prompt_tokens=0,
                completion_tokens=0,
                token_source="none",
                cache_hit=False,
                success=False,
                latency_ms=_elapsed(started),
                cache_status="bypass" if cache_status == "bypass" else "miss",
                retry_count=sum(1 for event in exc.events if event.event == "retry"),
                fallback_used=any(event.event == "fallback" for event in exc.events),
                error_code="upstream_unavailable",
            )
            logger.warning(
                "upstream_unavailable",
                extra={"request_id": request_id, "model": decision.model},
            )
            if exc.last_error is not None and exc.last_error.status_code == 504:
                raise GatewayTimeout("The provider timed out") from exc
            raise UpstreamUnavailable("Every configured provider failed") from exc
        if outcome.fallback_used and cache_status == "miss":
            cache_status = "bypass"
            cache_reason = "fallback"
        elif cache_status == "miss":
            await self._store_cache(
                decision=decision,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                outcome_text=outcome.response.text,
                prompt_tokens=outcome.response.prompt_tokens,
                completion_tokens=outcome.response.completion_tokens,
                token_source=outcome.response.token_source,
                provider=outcome.provider,
                model=outcome.model,
            )
        return await self._finish_live(
            session=session,
            request_id=request_id,
            endpoint=endpoint,
            decision=decision,
            text=outcome.response.text,
            served_provider=outcome.provider,
            served_model=outcome.model,
            prompt_tokens=outcome.response.prompt_tokens,
            completion_tokens=outcome.response.completion_tokens,
            token_source=outcome.response.token_source,
            latency_ms=_elapsed(started),
            cache_status=cache_status,
            cache_reason=cache_reason,
            retry_count=outcome.retry_count,
            fallback_used=outcome.fallback_used,
            events=outcome.events,
        )

    def _decide(
        self,
        messages: list[dict[str, str]],
        policy: str | None,
        model: str | None,
    ) -> RoutingDecision:
        selected = policy or self.settings.default_routing_policy
        try:
            return self.router.decide(policy=selected, messages=messages, explicit_model=model)
        except ValueError as exc:
            raise BadRequestError(str(exc), code="routing_error") from exc

    async def _read_cache(
        self,
        decision: RoutingDecision,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int | None,
        cache_status: str,
    ) -> tuple[dict[str, object], str, str] | None:
        key = cache_key(
            model=decision.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            policy=decision.policy,
        )
        try:
            raw = await self.cache.get(key)  # type: ignore[attr-defined]
        except CacheError:
            logger.warning("cache_unavailable", extra={"model": decision.model})
            return None
        if raw is None:
            return None
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict):
            return None
        return payload, "hit", "eligible"

    async def _store_cache(
        self,
        *,
        decision: RoutingDecision,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int | None,
        outcome_text: str,
        prompt_tokens: int,
        completion_tokens: int,
        token_source: str,
        provider: str,
        model: str,
    ) -> None:
        key = cache_key(
            model=decision.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            policy=decision.policy,
        )
        payload = {
            "text": outcome_text,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "token_source": token_source,
            "provider": provider,
            "model": model,
        }
        try:
            await self.cache.set(  # type: ignore[attr-defined]
                key,
                json.dumps(payload, sort_keys=True),
                self.settings.cache_ttl_seconds,
            )
        except CacheError:
            logger.warning("cache_store_failed", extra={"model": model})

    async def _finish_cached(
        self,
        *,
        session: AsyncSession,
        request_id: str,
        endpoint: str,
        decision: RoutingDecision,
        payload: dict[str, object],
        cache_reason: str,
        started: float,
    ) -> GatewayResult:
        prompt_tokens = int(payload["prompt_tokens"])
        completion_tokens = int(payload["completion_tokens"])
        token_source = str(payload["token_source"])
        quote = self.pricing.quote(
            str(payload["model"]),
            prompt_tokens,
            completion_tokens,
            token_source,
            cache_hit=True,
            success=True,
        )
        latency_ms = _elapsed(started)
        accounting = await self._record(
            session=session,
            request_id=request_id,
            endpoint=endpoint,
            decision=decision,
            served_provider=str(payload["provider"]),
            served_model=str(payload["model"]),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            token_source=token_source,
            cache_hit=True,
            success=True,
            latency_ms=latency_ms,
            cache_status="hit",
            retry_count=0,
            fallback_used=False,
            error_code=None,
        )
        return GatewayResult(
            request_id=request_id,
            text=str(payload["text"]),
            decision=decision,
            served_provider=str(payload["provider"]),
            served_model=str(payload["model"]),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            token_source=token_source,
            quote=quote,
            latency_ms=latency_ms,
            cache_status="hit",
            cache_reason=cache_reason,
            retry_count=0,
            fallback_used=False,
            accounting_status=accounting,
        )

    async def _finish_live(
        self,
        *,
        session: AsyncSession,
        request_id: str,
        endpoint: str,
        decision: RoutingDecision,
        text: str,
        served_provider: str,
        served_model: str,
        prompt_tokens: int,
        completion_tokens: int,
        token_source: str,
        latency_ms: float,
        cache_status: str,
        cache_reason: str,
        retry_count: int,
        fallback_used: bool,
        events: list[ReliabilityEvent],
    ) -> GatewayResult:
        quote = self.pricing.quote(
            served_model,
            prompt_tokens,
            completion_tokens,
            token_source,
            success=True,
        )
        accounting = await self._record(
            session=session,
            request_id=request_id,
            endpoint=endpoint,
            decision=decision,
            served_provider=served_provider,
            served_model=served_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            token_source=token_source,
            cache_hit=False,
            success=True,
            latency_ms=latency_ms,
            cache_status=cache_status,
            retry_count=retry_count,
            fallback_used=fallback_used,
            error_code=None,
        )
        logger.info(
            "request_completed",
            extra={
                "request_id": request_id,
                "provider": served_provider,
                "model": served_model,
                "latency_ms": latency_ms,
                "cache_status": cache_status,
                "success": True,
            },
        )
        return GatewayResult(
            request_id=request_id,
            text=text,
            decision=decision,
            served_provider=served_provider,
            served_model=served_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            token_source=token_source,
            quote=quote,
            latency_ms=latency_ms,
            cache_status=cache_status,
            cache_reason=cache_reason,
            retry_count=retry_count,
            fallback_used=fallback_used,
            events=events,
            accounting_status=accounting,
        )

    async def _record(
        self,
        *,
        session: AsyncSession,
        request_id: str,
        endpoint: str,
        decision: RoutingDecision,
        served_provider: str,
        served_model: str,
        prompt_tokens: int,
        completion_tokens: int,
        token_source: str,
        cache_hit: bool,
        success: bool,
        latency_ms: float,
        cache_status: str,
        retry_count: int,
        fallback_used: bool,
        error_code: str | None,
    ) -> str:
        quote = self.pricing.quote(
            served_model,
            prompt_tokens,
            completion_tokens,
            token_source,
            cache_hit=cache_hit,
            success=success,
        )
        record = build_usage_record(
            request_id=request_id,
            endpoint=endpoint,
            decision=decision,
            served_provider=served_provider,
            served_model=served_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            token_source=token_source,
            quote=quote,
            latency_ms=latency_ms,
            cache_status=cache_status,
            retry_count=retry_count,
            fallback_used=fallback_used,
            success=success,
            error_code=error_code,
        )
        try:
            await UsageRepository(session).add(record)
        except Exception:
            logger.exception("usage_record_failed", extra={"request_id": request_id})
            return "failed"
        return "recorded"


def _elapsed(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 3)
