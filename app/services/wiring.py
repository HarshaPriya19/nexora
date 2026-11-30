"""Construct the objects the process holds for one application instance."""

from __future__ import annotations

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.agents.executor import AgentExecutor
from app.agents.tools.base import ToolRegistry
from app.agents.tools.calculator import CalculatorTool
from app.agents.tools.knowledge import KnowledgeLookupTool
from app.caching.manager import Cache, build_cache
from app.core.config import Settings
from app.database.session import create_db_engine, create_schema, create_session_factory
from app.evaluation.dataset import load_dataset
from app.providers.base import LLMProvider, ModelCatalog
from app.providers.registry import build_providers, load_catalog
from app.reliability.circuit_breaker import CircuitBreaker
from app.reliability.executor import ReliableCaller
from app.routing.engine import RoutingEngine
from app.routing.policies import RoutingRules, load_rules
from app.services.gateway import GatewayService
from app.usage.pricing import PricingRegistry, load_pricing


class AppContainer:
    def __init__(
        self,
        *,
        settings: Settings,
        engine: AsyncEngine,
        session_factory: async_sessionmaker[AsyncSession],
        http_client: httpx.AsyncClient,
        cache: Cache,
        providers: dict[str, LLMProvider],
        catalog: ModelCatalog,
        pricing: PricingRegistry,
        router: RoutingEngine,
        gateway: GatewayService,
        agent: AgentExecutor,
        dataset_path_ready: bool,
    ) -> None:
        self.settings = settings
        self.engine = engine
        self.session_factory = session_factory
        self.http_client = http_client
        self.cache = cache
        self.providers = providers
        self.catalog = catalog
        self.pricing = pricing
        self.router = router
        self.gateway = gateway
        self.agent = agent
        self.dataset_path_ready = dataset_path_ready

    def load_dataset(self):
        return load_dataset(
            self.settings.path(self.settings.dataset_path),
            self.settings.path(self.settings.knowledge_base_path),
        )

    async def close(self) -> None:
        await self.http_client.aclose()
        await self.cache.close()
        await self.engine.dispose()


async def build_container(
    settings: Settings,
    *,
    providers: dict[str, LLMProvider] | None = None,
    catalog: ModelCatalog | None = None,
    rules: RoutingRules | None = None,
    pricing: PricingRegistry | None = None,
) -> AppContainer:
    engine = create_db_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    if settings.auto_create_schema:
        await create_schema(engine)
    cache = build_cache(settings)
    http_client = httpx.AsyncClient(follow_redirects=False)
    active_providers = build_providers(settings, http_client, providers)
    active_catalog = catalog or load_catalog(settings.path(settings.catalog_path))
    active_rules = rules or load_rules(settings.path(settings.routing_path))
    active_pricing = pricing or load_pricing(settings.path(settings.pricing_path))
    router = RoutingEngine(active_rules, active_catalog, set(active_providers))
    caller = ReliableCaller(
        providers=active_providers,
        catalog=active_catalog,
        breaker=CircuitBreaker(
            settings.circuit_failure_threshold,
            settings.circuit_recovery_seconds,
        ),
        max_retries=settings.max_retries,
        backoff_base_seconds=settings.retry_backoff_seconds,
        backoff_max_seconds=settings.retry_backoff_max_seconds,
        jitter_seconds=settings.retry_jitter_seconds,
    )
    gateway = GatewayService(
        settings=settings,
        router=router,
        caller=caller,
        cache=cache,
        pricing=active_pricing,
        catalog=active_catalog,
    )
    knowledge = KnowledgeLookupTool(settings.path(settings.knowledge_base_path))
    tools = ToolRegistry([CalculatorTool(), knowledge])
    agent = AgentExecutor(gateway=gateway, router=router, tools=tools, settings=settings)
    dataset_ready = settings.path(settings.dataset_path).exists()
    return AppContainer(
        settings=settings,
        engine=engine,
        session_factory=session_factory,
        http_client=http_client,
        cache=cache,
        providers=active_providers,
        catalog=active_catalog,
        pricing=active_pricing,
        router=router,
        gateway=gateway,
        agent=agent,
        dataset_path_ready=dataset_ready,
    )
