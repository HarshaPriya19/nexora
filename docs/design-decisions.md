# Design decisions

Each choice below is the one in the code today, and the reason it is there. The alternatives are real options that were considered for this project.

## A small gateway instead of a framework stack

The agent loop, router, and provider client are ordinary Python modules. LangChain or a similar framework would hide the retry and tool loop behind its own abstractions. The point of this repository is that a reader can open `ReliableCaller` or `AgentExecutor` and explain the control flow. The cost is that tool schemas and provider quirks are written by hand.

## Rule router first

A learned router needs labeled traffic and a way to explain a wrong decision in an interview or a postmortem. The heuristic is short, configured in JSON, and covered by unit tests. `RoutingEngine.decide()` is the seam a later model would implement. Shipping a keyword list and calling it a classifier would overclaim, so the docs and the module docstring say it is ordered rules.

## Route the agent once

The system prompt lists tool names. Classifying that prompt, or classifying a later tool result, would change the model in the middle of a task and make the benchmark unreadable. The executor classifies the original user text and passes that `RoutingDecision` into every gateway call for the run.

## One OpenAI-compatible HTTP client

Groq and Gemini both expose an OpenAI-style chat-completions URL. One client keeps timeout, redirect, and error handling in one place. Ollama uses the same shape. The mock does not, because it must stay deterministic and offline. Provider errors omit the response body so a key or a prompt fragment in an error page is not logged.

`follow_redirects` is false. A redirect to another host should fail the call rather than send the bearer token onward.

## Integer micro-USD

Vendor prices are "USD per million tokens," which becomes a fraction of a cent per request. Binary floats accumulate error across a benchmark. Integer micro-USD (1 USD = 1e8) plus half-up rounding gives a total you can recompute with a calculator. The awkward unit is documented next to the formula. A missing price stays null. Substituting zero would make an unconfigured model look free.

## Synthetic mock prices, unset live prices

The mock needs a price gap or the cost-versus-quality chart is a flat line. Those numbers are labeled `synthetic`. Copying a public Groq or Gemini rate into the repo would go stale and could be quoted as if this project had been billed. The placeholders are null until you fill them.

## Do not store prompts

Usage rows are for cost and latency. Storing prompts would copy user content into SQLite and into logs. `LOG_PROMPTS` cannot be enabled. The trade-off is that you cannot reconstruct a request from the ledger; you get the request id, the route, and the accounting. Agent task text is stored only when `STORE_AGENT_TASKS` is true, because the evaluation report needs the run record during development. Turn it off if the task text is sensitive.

## Cache identity includes the policy

Two policies can select the same model and still be different experiments. Sharing a cache entry would let the balanced arm reuse a quality-arm response and under-count cost. The key also includes temperature and `max_tokens`. Temperature other than 0 is not cached, because a non-zero temperature is not a pure function of the prompt. Agent and tool traffic is not cached: a tool result depends on local state, and a cached tool turn could skip a side effect or repeat a stale observation.

## SQLite for learning, Alembic for Postgres

Creating tables with `create_all` is enough for a file database on a laptop. Compose runs Postgres and applies `0001_initial` so the migration path is the one you would use when the schema changes. The application code uses the same models either way. SQLite-specific settings (WAL, NullPool, foreign keys) are selected from the URL.

## In-process circuit breaker

A breaker in Redis would survive several workers and is more moving parts than this project needs. The class documents that two processes do not share state. One container, which is what Compose starts, is the intended scope.

## Fallback does not retry bad requests

Retrying HTTP 401 or 400 burns time and can lock an account. Those errors stop the chain. Retryable 503 and 429 may move to the next model after the retry budget. A long `Retry-After` is not honored past the configured cap, because an unbounded sleep would pin a worker.

## The mock is a fixture with two tiers

An offline test that calls a real free-tier API is not stable and can cost quota. A mock that returns one canned string cannot show that routing changes task success. The cheap and strong fixtures differ only in tool chaining and in which tool they pick when the task is ambiguous. The benchmark is allowed to show a large pass-rate gap for that reason, and the report says the provider mode is `mock`. Mixing that table with a live run is refused in code.

## Three arms, not a single score

"Always cheap," "always strong," and "the router" are the comparison that can support or reject the claim that routing saves cost at an acceptable pass rate. On the mock fixture, the measured run supports it under synthetic prices. That is a property of this fixture. It is not evidence about a production model pair until the same runner is pointed at live models with real prices.

## Evaluation without a judge model

Deterministic checks can be wrong if the expected answer is wrong, which is why expected answers are derived. They cannot grade an open essay. This dataset was written so that every task has a checkable outcome. A judge can be added later as an optional column. It should not replace the pass bit.

## Free by default

`ENABLED_PROVIDERS=mock` is the default in `.env.example`, Compose, CI, and the benchmark CLI. Opting into Groq or Gemini is a one-line config change plus a key, and the benchmark still will not use them unless `--allow-live` is passed. No run in this repository's results file used a paid or free-tier network call.
