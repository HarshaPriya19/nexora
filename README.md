# Nexora

Intelligent LLM gateway and agent evaluation platform.

Nexora sits between a client and one or more LLM providers. A client calls this service. The service validates the request, chooses a model with an explainable rule, calls the provider through a shared interface, retries only failures that are worth retrying, records tokens and cost, and can cache an identical chat. The same service runs a small tool-using agent and scores that agent on a fixed dataset.

This is a learning project for backend and LLM-infrastructure engineering. The default configuration spends no money: it uses a deterministic mock provider, SQLite, and an in-process cache. Groq, Gemini, and Ollama are implemented and stay off until you enable them.

## Problem

Applications that call model providers directly tend to copy the same problems into every client: which model to pick, what to do when a provider returns 429 or 503, how to count tokens, and how to tell a cached answer from a fresh one. Those decisions are easier to test in one process than in every application.

## What this service is for

- One OpenAI-shaped chat endpoint for every provider.
- A routing decision you can read: policy, task category, complexity, and a sentence that says why.
- A reliability layer that retries transient failures, honors a short `Retry-After`, and falls back to the next configured model.
- A usage ledger and analytics that keep estimated tokens, actual tokens, synthetic prices, and missing prices distinct.
- A bounded agent with a calculator and a local knowledge lookup, plus a repeatable benchmark of that agent.

## Architecture

```mermaid
flowchart TD
    client[Client] --> api[FastAPI gateway]
    api --> auth[Validation and optional bearer auth]
    auth --> classify[Request classification]
    classify --> router[Routing engine]
    router --> reliable[Retry, timeout, fallback, circuit breaker]
    reliable --> providers[Provider adapters]
    providers --> response[Response]
    response --> ledger[Usage ledger]
    response --> cache[Cache]
    ledger --> db[(SQLite or PostgreSQL)]
    agent[Agent executor] --> api
    eval[Evaluation runner] --> agent
    eval --> report[Benchmark report]
```

The routing engine does not import FastAPI or SQLAlchemy. Provider-specific HTTP lives in the adapters. The agent calls the same gateway path as a chat client, with caching turned off. A longer description is in [docs/architecture.md](docs/architecture.md).

## Technology stack

| Piece | Choice |
| --- | --- |
| Language | Python 3.12 |
| API | FastAPI, Pydantic, OpenAPI at `/docs` |
| HTTP | async `httpx` |
| Database | SQLAlchemy 2.x async, Alembic; SQLite locally, PostgreSQL in Compose |
| Cache | Redis, or an in-process TTL cache when Redis is absent |
| Tests | pytest and pytest-asyncio |
| Lint | Ruff |
| Containers | Dockerfile and Docker Compose |
| CI | GitHub Actions workflow in `.github/workflows/ci.yml` |

## Features that are implemented

- `POST /v1/chat/completions` and `POST /v1/route`
- `GET /health`, `GET /ready`, `GET /v1/models`, `GET /v1/usage`
- `GET /v1/analytics/summary`, `/models`, `/costs`
- `DELETE /v1/cache`
- `POST /v1/agents/run` and `GET /v1/agents/{run_id}`
- `POST /v1/evaluations` and `GET /v1/evaluations/{run_id}`
- Providers: mock, Groq, Gemini, Ollama, behind one `LLMProvider` interface
- Policies: `cost`, `quality`, `balanced`, plus an explicit model override
- Retries, exponential backoff, fallback, and an in-process circuit breaker
- Usage rows without prompt text
- Benchmark dataset `gateway-agent-bench` 1.0.0 (68 tasks)
- Measured three-policy comparison in `benchmarks/results/`

## Installation

From the repository root, with Python 3.12:

```powershell
python -m pip install -e ".[dev]"
copy .env.example .env
```

On macOS or Linux, use `cp .env.example .env` instead of `copy`, and run the same `python` commands in bash.

`pip install -e ".[dev]"` installs FastAPI, SQLAlchemy with its asyncio extra (`greenlet`), Alembic, Redis, pytest, and Ruff. No API key is required.

## Environment

Copy `.env.example`. The settings that matter for a free local run:

| Variable | Local default | Meaning |
| --- | --- | --- |
| `ENABLED_PROVIDERS` | `mock` | Comma-separated allowlist. `groq` and `gemini` also need keys. |
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/gateway.db` | Async SQLAlchemy URL |
| `CACHE_BACKEND` | `auto` | `redis` if `REDIS_URL` is set, otherwise memory |
| `GATEWAY_API_KEY` | empty | Empty disables auth. A value requires `Authorization: Bearer ...` on `/v1/*` |
| `LOG_PROMPTS` | `false` | The setting refuses `true`. Prompts are not written to logs or the usage table |

`/health` and `/ready` stay public. `/ready` runs `SELECT 1` and pings the cache.

## Run locally

```powershell
python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs`.

```powershell
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/v1/chat/completions -H "Content-Type: application/json" -d "{\"messages\":[{\"role\":\"user\",\"content\":\"What is the capital of France?\"}]}"
```

The mock answers `Paris` for that question. The response header `X-Cache` is `miss` or `hit` in lowercase, matching the ledger. `X-Request-ID` is on every response.

Generate the dataset file if you deleted it, then run the benchmark. The command forces the mock provider even if `.env` contains a key:

```powershell
python -m app.evaluation.dataset_builder
python -m app.evaluation.cli
```

## API

Interactive schemas are at `/docs`. Error bodies share one shape:

```json
{"error": {"message": "...", "type": "...", "code": "...", "request_id": "..."}}
```

Validation errors do not echo the request body. Provider response bodies and API keys are not returned to the client. A timeout of the provider chain is HTTP 504. Other exhausted provider failures are HTTP 502.

`POST /v1/chat/completions` accepts `messages`, optional `model`, `temperature`, `max_tokens`, `routing_policy` (`cost`, `quality`, or `balanced`), and `cache`. Streaming is rejected. `POST /v1/route` returns the decision and does not write a usage row or call a provider.

`GET /v1/models` lists configured models. A provider that is not allowlisted is marked unavailable and the response does not contain secrets.

## Providers

Configuration is `config/models.json` plus environment variables. Model ids and base URLs are not scattered through the gateway. Adding a provider means a new adapter and a catalog entry. The routing and retry code call `provider.chat()`.

| Provider | When it is used | Notes |
| --- | --- | --- |
| mock | `ENABLED_PROVIDERS` contains `mock` | Offline fixture. Tokens are always `estimated`. |
| groq | allowlisted and `GROQ_API_KEY` is set | OpenAI-compatible HTTPS API |
| gemini | allowlisted and `GEMINI_API_KEY` is set | OpenAI-compatible HTTPS API |
| ollama | allowlisted | Local HTTP. No key. Price in the registry is zero and labeled `local_zero` |

If a live provider omits `usage`, the adapter stores the character estimate and sets `token_source` to `estimated`. It does not relabel that estimate as `actual`.

Groq and Gemini prices in `config/pricing.json` are `null`. A call can succeed and still be `unpriced`. Fill in a current public rate yourself before you treat the ledger as a bill. This repository does not invent those rates.

## Routing

The classifier is an ordered list of rules in `app/routing/classifiers.py`. It is not a trained model. Rules and thresholds live in `config/routing.json`.

- `cost` stays on the cheap tier unless complexity is listed in `escalate_when_complexity_in`. That list is empty, so cost always selects the cheap model.
- `quality` always selects the strong tier.
- `balanced` sends low and medium complexity to cheap, and high complexity to strong. Code and structured-output categories override to strong.

The agent classifies the original user task once and pins that model. Later tool messages do not get a new route. See [docs/routing.md](docs/routing.md).

## Caching

Redis is used when `CACHE_BACKEND=redis` or when `auto` finds `REDIS_URL`. Otherwise the process keeps a TTL map. The key is a SHA-256 of the model, policy, messages, temperature, and `max_tokens`. Eligible chats are temperature `0`, endpoint `chat`, with no tool role and no sensitive pattern (email, password, api key, secret, ssn, bearer token). Failures and fallbacks are not stored. Agent runs bypass the cache. `DELETE /v1/cache` drops keys, optionally for one model. Details are in [docs/architecture.md](docs/architecture.md).

## Cost

Money is an integer count of micro-USD, where 1 USD = 100,000,000 micro-USD, rounded half-up. The formula is `tokens * price_per_million / 1_000_000`. Worked examples and the labels `computed_from_estimated_tokens`, `computed_from_provider_tokens`, `cache_hit`, `not_charged`, and `unpriced` are in [docs/cost-calculation.md](docs/cost-calculation.md).

## Agent

`POST /v1/agents/run` sends the task through the gateway. The model must answer with the JSON protocol in `app/agents/protocol.py`. Tools:

- `calculator` evaluates `+ - * /`, parentheses, and a bounded power using the Python AST. It does not call `eval`.
- `knowledge_lookup` returns one exact key from `benchmarks/knowledge_base.json`.

Limits: 6 steps, 4 tool calls, a timeout, and a stop when the same tool call repeats. Two invalid protocol replies fail the run. The trace stores the tool name, arguments, result, and timing. Task text is stored only when `STORE_AGENT_TASKS=true`.

## Evaluation

`gateway-agent-bench` version `1.0.0` has 68 tasks. Expected answers are recomputed from the calculator and the knowledge base, so a hand-edited expected answer fails validation. A task passes only when the answer, the tool sequence, the arguments, and the execution limits all match. There is no LLM-as-judge. Methodology: [docs/evaluation.md](docs/evaluation.md).

## Benchmark results

These numbers come from `python -m app.evaluation.cli` with `provider_mode=mock`. The same run is stored in [benchmarks/results/comparison.md](benchmarks/results/comparison.md), [benchmarks/results/comparison.json](benchmarks/results/comparison.json), and [benchmarks/results/charts.svg](benchmarks/results/charts.svg).

Dataset sha256: `b4837a9d98962ed3fb27e0988bf3519811f3ba9cb7968b96f5bdff69571b10a8`

| Policy | Passed | Pass rate | Total cost USD | Average cost USD | Average latency ms | P95 latency ms | Tool selection | Failure rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cost | 44/68 | 0.647059 | 0.00176471 | 0.00002595 | 40.555 | 62.295 | 0.647059 | 0.352941 |
| quality | 68/68 | 1.000000 | 0.203825 | 0.00299743 | 39.091 | 60.332 | 1.000000 | 0.000000 |
| balanced | 68/68 | 1.000000 | 0.09673903 | 0.00142263 | 45.992 | 104.638 | 1.000000 | 0.000000 |

Recorded cost reduction of `balanced` versus `quality`: `0.525382`. That ratio is `(quality micro-USD - balanced micro-USD) / quality micro-USD` from the ledger, using the synthetic prices. Pass-rate delta of `balanced` versus `cost`: `0.352941`.

Model mix in that run: cost used `mock-small` for all 68 tasks; quality used `mock-large` for all 68; balanced used `mock-small` for 44 and `mock-large` for 24. The 24 cost-policy failures are the multi-step, distractor, and "do not use tools" tasks. Tokens in this run are estimates (`ceil(characters / 4)`), and the prices are the synthetic mock rates. Latency is the wall clock of the agent loop on this process. It is not a provider service-level measurement, and a second machine can print different latency numbers. Pass counts, model mix, and synthetic cost are what the automated test checks for stability.

Do not read this table as a comparison of Groq, Gemini, or Ollama. The mock is a written fixture with two behaviors, documented in `app/providers/mock_policy.py`.

## Tests

```powershell
python -m ruff check .
python -m ruff format --check .
python -m pytest
```

The suite uses scripted providers and the mock. It does not need a network or an API key.

## Docker

The default local run uses SQLite and the in-process cache, so Docker is optional.

```powershell
docker compose up --build
```

That starts the API, PostgreSQL 16, and Redis 7. Host ports are `8000`, `54329`, and `63799`. Compose keeps `ENABLED_PROVIDERS=mock` and runs `alembic upgrade head` before uvicorn. The Compose database password is a local default for this stack.

## Continuous integration

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) installs the package, then runs Ruff, pytest, Alembic, and the mock benchmark. The workflow does not use provider API keys.

## Limitations

- The mock pass rate measures the fixture and the router, not a live model.
- Live provider prices are intentionally unset.
- The circuit breaker is per process.
- The memory cache is per process.
- Chat prompts are not stored, so the usage API cannot replay a conversation.
- `GET /v1/agents/{run_id}` returns a placeholder routing block. The original rationale is on the usage rows for that request id.
- Streaming is not implemented.
- There is no dashboard. The comparison chart is `benchmarks/results/charts.svg`.
- Compose is included for Postgres and Redis. A public cloud deployment is not part of this repository.

## Further reading

- [docs/architecture.md](docs/architecture.md)
- [docs/routing.md](docs/routing.md)
- [docs/evaluation.md](docs/evaluation.md)
- [docs/cost-calculation.md](docs/cost-calculation.md)
- [docs/design-decisions.md](docs/design-decisions.md)
- [docs/troubleshooting.md](docs/troubleshooting.md)
