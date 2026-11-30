"""Offline benchmark command.

By default this forces the mock provider after .env is loaded, so a copied API
key cannot be used accidentally. `--allow-live` is an explicit opt-in and may
consume a provider's free quota.
"""

from __future__ import annotations

import argparse
import asyncio
import os


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the fixed agent benchmark.")
    parser.add_argument(
        "--allow-live",
        action="store_true",
        help="Allow configured non-mock providers. This can consume free-tier quota.",
    )
    args = parser.parse_args(argv)
    os.environ["GATEWAY_SKIP_APP"] = "1"
    if os.environ.get("GATEWAY_LOAD_DOTENV", "1") == "1":
        from dotenv import load_dotenv

        load_dotenv()
    if not args.allow_live:
        os.environ["ENABLED_PROVIDERS"] = "mock"
        os.environ["GROQ_API_KEY"] = ""
        os.environ["GEMINI_API_KEY"] = ""
    from app.core.config import Settings, clear_settings_cache
    from app.main import create_app

    clear_settings_cache()
    settings = Settings()
    asyncio.run(_execute(create_app(settings)))
    return 0


async def _execute(application) -> None:
    from app.evaluation.benchmark import persist_comparison, run_comparison
    from app.evaluation.reports import write_report

    async with application.router.lifespan_context(application):
        container = application.state.container
        async with container.session_factory() as session:
            comparison = await run_comparison(
                agent=container.agent,
                session=session,
                dataset=container.load_dataset(),
                policies=["cost", "quality", "balanced"],
                require_mock=True,
            )
            await persist_comparison(session, comparison)
            report = comparison.to_dict(include_tasks=True)
            paths = write_report(report, container.settings.path(container.settings.results_dir))
    for policy in comparison.policies:
        print(
            f"{policy.policy}: passed {policy.passed}/{policy.tasks} "
            f"cost_usd={policy.total_cost_usd} pass_rate={policy.pass_rate}"
        )
    print(f"provider_mode={comparison.provider_mode}")
    print(f"wrote {paths['markdown']}")


if __name__ == "__main__":
    raise SystemExit(main())
