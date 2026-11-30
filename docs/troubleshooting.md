# Troubleshooting

## The server imports the wrong environment

`GATEWAY_LOAD_DOTENV` defaults to `1` for `uvicorn`, so a `.env` file is read. Tests and Docker set it to `0`. `GATEWAY_SKIP_APP=1` stops `app.main` from building an app at import time. If a test sees a key or a database URL you did not pass, check those two variables and call `clear_settings_cache()` after changing the environment. Settings constructed with explicit arguments override the environment for those fields.

## `/ready` returns 503

Readiness runs `SELECT 1` and a cache ping. For SQLite, the directory in `DATABASE_URL` must be creatable. For Postgres, the URL must use the `postgresql+asyncpg` driver. `CACHE_BACKEND=redis` with a down Redis fails readiness. `auto` falls back to memory when `REDIS_URL` is empty, which is the laptop default.

## Chat returns 401

`GATEWAY_API_KEY` is set. Send `Authorization: Bearer <that value>`. `/health` and `/ready` do not require it. An empty value turns the check off. Restart the process after changing the value.

## Chat returns 502 or 504

502 means every model in the fallback chain failed with something other than a final timeout. 504 means the last error was a timeout. The response message is generic. The structured log has `provider_retry` and fallback events with status codes, not response bodies. Authentication failures (401) do not fall back; fix the key or remove that provider from `ENABLED_PROVIDERS`.

## A provider you configured is missing from `/v1/models`

The model is listed as unavailable when its provider was not constructed. Groq and Gemini require both the allowlist entry and a non-empty key. Ollama requires the allowlist and a reachable base URL at call time; startup does not dial it. The mock is enough for every test and for the published benchmark.

## Cost is null

`cost_kind` `unpriced` means `config/pricing.json` has null rates or no row for that model id. The call can still have succeeded. Fill the rate or accept a null. Do not treat null as zero. `cache_hit` and `not_charged` store a numeric zero and say why.

## The cache never hits

Hits require `temperature` 0, `cache` not false, endpoint `chat`, no tool message, and no sensitive substring. A fallback response is not stored. Two different `routing_policy` values do not share a key. `X-Cache: bypass` is the header value when the request was not eligible. The header uses the same lowercase tokens as the database: `hit`, `miss`, `bypass`.

## The agent loops or stops early

The cap is `AGENT_MAX_STEPS` (default 6, allowed 1–12) and `AGENT_MAX_TOOL_CALLS` (default 4, allowed 0–8). A repeated identical tool call stops the run. Invalid calculator input becomes a tool observation with `invalid_arguments` and does not execute the text. Two protocol replies that are not the expected JSON fail the run. The model must return a single JSON object, either a tool call or a final answer, as described in `app/agents/protocol.py`.

`GET /v1/agents/{run_id}` shows the trace and the final answer. Its routing block is a placeholder (`tier` `unknown`). Use `GET /v1/usage` and the request id prefix to see the original rationale.

## The benchmark refuses to start

- `tasks.json` missing: run `python -m app.evaluation.dataset_builder`.
- Validation error about a parametric phrase or a derivation: the file drifted from the builder. Regenerate it. Do not hand-edit expected answers.
- "not mock-only": the CLI was started with `--allow-live` or `require_mock` was turned off while a live provider was enabled. The default command forces mock.
- Mixed providers: one arm used mock and another did not. The runner will not write that report.

## Numbers in the README do not match a new run

Pass rate and synthetic cost should match while the dataset version, mock rules, routing file, and pricing file are unchanged. Latency is wall-clock and will move. If pass rate moves, read `comparison.md` and the failed task ids, then the mock policy. Update the README from the new file. Do not type a percentage that the file does not contain.

## Alembic

```powershell
$env:GATEWAY_LOAD_DOTENV = "0"
$env:DATABASE_URL = "sqlite+aiosqlite:///./data/gateway.db"
python -m alembic upgrade head
```

Compose sets `AUTO_CREATE_SCHEMA=false` and the entrypoint runs the upgrade. Local uvicorn with the example env uses `AUTO_CREATE_SCHEMA=true` and SQLite, so you can skip Alembic until you want the migration itself. `alembic.ini` sets `path_separator = os`.

## Docker

Local development does not require Docker. When you want the Compose stack:

```powershell
docker compose up --build
```

The API listens on port 8000 inside the container and on the host. Postgres is published on 54329 and Redis on 63799 to reduce clashes with local installs. If the container exits immediately, check that `docker/entrypoint.sh` still has Unix newlines. A CRLF shebang fails in Linux with an error that mentions `^M` or a missing interpreter.

The image runs as `appuser` and does not copy `.env`. Provider keys would be environment variables on the service, not files in the image. The published Compose file does not set any.

## Tests fail at import with greenlet

SQLAlchemy's asyncio support needs `greenlet`. Install with `python -m pip install -e ".[dev]"`, which depends on `sqlalchemy[asyncio]`.

## Ruff

Line length is 120. `python -m ruff check .` and `python -m ruff format --check .` match CI. `B008` is ignored because FastAPI uses `Depends()` in argument defaults.

## GitHub Actions

The workflow file is `.github/workflows/ci.yml`. It runs on push and pull request: Ruff, pytest, Alembic, and the mock benchmark. A green local pytest run and the GitHub check are separate results. The workflow does not use provider API keys.
