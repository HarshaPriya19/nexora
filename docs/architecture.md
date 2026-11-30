# Architecture

The gateway is one FastAPI process. A request is validated, classified, routed, executed, and then recorded. Those steps are separate modules so a test can replace a provider without starting the HTTP server, and the routing unit tests can import the engine without importing FastAPI.

## Request path

```mermaid
flowchart TD
    client[Client application] --> gateway[FastAPI]
    gateway --> validate[Pydantic validation]
    validate --> auth[Optional bearer check]
    auth --> classify[Heuristic classifier]
    classify --> policy[Policy in config/routing.json]
    policy --> catalog[Model catalog chooses provider and model]
    catalog --> cacheLookup[Cache lookup for eligible chats]
    cacheLookup -->|hit| ledger[Usage row, cost 0, cache_hit]
    cacheLookup -->|miss or bypass| caller[Reliable caller]
    caller --> retry[Timeout, retry, backoff]
    retry --> fallback[Next model in the fallback list]
    fallback --> breaker[In-process circuit breaker]
    breaker --> adapter[mock, groq, gemini, or ollama]
    adapter --> ledger
    ledger --> store[(SQLite or PostgreSQL)]
    caller -->|successful chat, no fallback| cacheStore[Cache store]
```

Agent evaluation uses the same path with `endpoint=agent`, so it is not cached and it does not select a new model on each tool turn.

## Modules

| Module | Responsibility |
| --- | --- |
| `app/main.py` | App factory, request id, body limit, error shape |
| `app/api` | HTTP schemas and routes |
| `app/services/gateway.py` | One chat completion: route, cache, call, account |
| `app/services/wiring.py` | Builds the objects the process shares |
| `app/providers` | Catalog, shared HTTP client, four adapters |
| `app/routing` | Features, policies, `RoutingDecision` |
| `app/reliability` | Retry, fallback chain, circuit breaker |
| `app/caching` | Key, memory backend, Redis backend |
| `app/usage` | Token estimate, price list, ledger row, analytics |
| `app/agents` | Protocol, tools, loop, trace |
| `app/evaluation` | Dataset, scoring, three-policy comparison, reports |
| `app/database` | Models, sessions, repositories, Alembic revision |

`create_app()` builds the FastAPI object. The lifespan calls `build_container()`, which opens the database engine, the cache, and the HTTP client. Tests pass overrides for providers, the catalog, rules, or pricing.

## Provider boundary

`LLMProvider.chat()` accepts a `ProviderChatRequest` and returns a `ProviderChatResponse` with text, token counts, and `token_source` (`actual` or `estimated`). Groq and Gemini share `OpenAICompatibleProvider`. They require `https` URLs. Ollama may use `http` because it is local. The shared `httpx` client does not follow redirects.

The catalog in `config/models.json` lists each model once, with a tier (`cheap` or `strong`), a priority, and a fallback list. A model is callable only when its provider was constructed. The registry constructs mock whenever it is allowlisted. Groq and Gemini are constructed only when they are allowlisted and a key is present. Ollama is constructed when it is allowlisted. If the allowlist yields nothing, startup fails.

## Reliability

`ReliableCaller` walks the fallback list for the selected model.

- Retry status codes are 408, 409, 425, 429, 500, 502, 503, and 504, plus timeouts and transport errors.
- `max_retries` is the number of extra attempts on the same model, capped at 5. The default is 2.
- Wait time is exponential backoff, capped, unless the provider sends `Retry-After`. A `Retry-After` larger than `retry_backoff_max_seconds` is not slept; the caller stops retrying that model and may fall back.
- HTTP 400, 401, and 403 are not retried and do not fall back. An authentication failure is a configuration error.
- A retryable error counts toward the circuit breaker once, after retries are exhausted. Auth errors do not open the circuit.
- The breaker is closed, open, or half-open. Half-open allows one probe. State is in this process only.

Every retry, fallback, and skipped retry-after is logged.

## Cache

`cache_decision()` returns `bypass` or a provisional `miss`. A stored value turns `miss` into `hit`. The stored value is the successful provider payload. The cache key includes the policy so two policies do not share an entry even when they picked the same model.

Bypass reasons include: cache disabled, caller set `cache: false`, temperature is not 0, the endpoint is not `chat`, a message has role `tool`, or the text matches the sensitive pattern. A fallback success is stored as `bypass` and is not written. A cache outage is logged and the chat still returns.

`DELETE /v1/cache` clears the backend. `?model=` limits the delete to keys for that model.

## Persistence

`UsageRepository.add()` commits its own transaction. A later failure in the request still leaves the ledger row. The usage table has no prompt column. `log_prompts=true` is rejected at startup.

SQLite uses `NullPool`, WAL, and foreign keys, and the parent directory of the database file is created on startup. PostgreSQL uses a pool of 5 connections with overflow 10 and `pool_pre_ping`. `AUTO_CREATE_SCHEMA=true` creates tables for local SQLite. Docker Compose sets that flag to false and runs Alembic instead. The revision is `alembic/versions/0001_initial.py`.

## Authentication and limits

`GATEWAY_API_KEY` empty: `/v1` is open. Non-empty: `secrets.compare_digest` checks the bearer token. Health routes are outside that dependency.

The body limit defaults to 1_000_000 bytes, checked from `Content-Length` before the handler runs. Oversized requests return 413.

Structured logs go through a redaction filter for fields named like prompt, messages, content, authorization, api key, password, secret, and token.

## What is intentionally out of this process

There is no separate worker, no message queue, and no multi-node cache coherence. One container is the deployment unit Compose defines. A second API replica would not share circuit state or the memory cache.
