"""Write a benchmark comparison as JSON, Markdown, and a small SVG.

The SVG is a view of the same numbers as the JSON. It does not contain a
hand-written percentage.
"""

from __future__ import annotations

import json
from pathlib import Path


def write_report(report: dict[str, object], directory: Path) -> dict[str, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / "comparison.json"
    markdown_path = directory / "comparison.md"
    chart_path = directory / "charts.svg"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    chart_path.write_text(render_svg(report), encoding="utf-8")
    return {"json": json_path, "markdown": markdown_path, "svg": chart_path}


def render_markdown(report: dict[str, object]) -> str:
    policies = report["policies"]
    if not isinstance(policies, list):
        raise ValueError("report policies must be a list")
    lines = [
        "# Benchmark comparison",
        "",
        f"Dataset: `{report['dataset_name']}` {report['dataset_version']}",
        f"Dataset sha256: `{report['dataset_sha256']}`",
        f"Provider mode: `{report['provider_mode']}`",
        "",
        str(report["warning"]),
        "",
        "Latency is the wall clock of the agent loop on the machine that ran this command.",
        "On the mock provider it is not a provider service-level measurement.",
        "Cost is the ledger total for the arm, using the pricing file and the token source recorded for each call.",
        "",
        (
            "| Policy | Passed | Pass rate | Total cost USD | Average cost USD | "
            "Average latency ms | P95 latency ms | Tool selection | Failure rate |"
        ),
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for policy in policies:
        if not isinstance(policy, dict):
            continue
        lines.append(
            (
                "| {policy} | {passed}/{tasks} | {pass_rate} | {total_cost_usd} | "
                "{average_cost_usd} | {average_latency_ms} | {p95_latency_ms} | "
                "{tool_selection_accuracy} | {failure_rate} |"
            ).format(**policy)
        )
    comparison = report.get("comparison", {})
    lines.extend(
        [
            "",
            "## Comparison",
            "",
            f"Intelligent arm: `{comparison.get('intelligent_policy')}`.",
            f"Quality baseline: `{comparison.get('quality_baseline_policy')}`.",
            f"Cost baseline: `{comparison.get('cost_baseline_policy')}`.",
            f"Cost reduction versus the strong arm: `{comparison.get('cost_reduction_vs_strong')}`.",
            f"Pass-rate delta versus the cheap arm: `{comparison.get('pass_rate_delta_vs_cheap')}`.",
            "",
            "A cost reduction is `(strong cost - intelligent cost) / strong cost` using the measured micro-USD totals.",
            "It is omitted when either total is unpriced.",
            "",
            "## Model mix",
            "",
        ]
    )
    for policy in policies:
        if isinstance(policy, dict):
            lines.append(f"- `{policy['policy']}`: {json.dumps(policy['model_usage'], sort_keys=True)}")
    lines.extend(["", "## Category pass rates", ""])
    for policy in policies:
        if not isinstance(policy, dict):
            continue
        lines.append(f"### {policy['policy']}")
        lines.append("")
        rates = policy["category_pass_rates"]
        if isinstance(rates, dict):
            for name, counts in rates.items():
                if isinstance(counts, dict):
                    lines.append(f"- {name}: {counts['passed']}/{counts['tasks']} ({counts['pass_rate']})")
        lines.append("")
        lines.append(f"Failed task ids: {', '.join(policy['failed_task_ids']) or 'none'}")
        lines.append("")
    lines.append("")
    return "\n".join(lines)


def render_svg(report: dict[str, object]) -> str:
    policies = [item for item in report["policies"] if isinstance(item, dict)]  # type: ignore[index]
    width = 720
    height = 360
    max_cost = max((float(item["total_cost_usd"] or 0) for item in policies), default=1) or 1
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" role="img">',
        "<title>Measured mock or recorded benchmark comparison</title>",
        '<rect width="100%" height="100%" fill="#f7f4ef"/>',
        ('<text x="24" y="32" font-family="Segoe UI, sans-serif" font-size="18">Measured pass rate and cost</text>'),
        (
            '<text x="24" y="54" font-family="Segoe UI, sans-serif" font-size="12">'
            f"provider mode: {report['provider_mode']}</text>"
        ),
    ]
    for index, policy in enumerate(policies):
        passed = int(policy["passed"])
        tasks = int(policy["tasks"]) or 1
        rate = passed / tasks
        cost = float(policy["total_cost_usd"] or 0)
        x = 40 + index * 220
        pass_height = round(rate * 160, 2)
        cost_height = round((cost / max_cost) * 160, 2)
        parts.append(f'<rect x="{x}" y="{230 - pass_height}" width="48" height="{pass_height}" fill="#1f6f5b"/>')
        parts.append(f'<rect x="{x + 60}" y="{230 - cost_height}" width="48" height="{cost_height}" fill="#b45309"/>')
        parts.append(
            f'<text x="{x}" y="252" font-family="Segoe UI, sans-serif" font-size="13">{policy["policy"]}</text>'
        )
        parts.append(
            f'<text x="{x}" y="272" font-family="Segoe UI, sans-serif" font-size="12">'
            f"{passed}/{tasks} pass, ${policy['total_cost_usd']}</text>"
        )
    parts.append(
        '<text x="24" y="320" font-family="Segoe UI, sans-serif" font-size="12">'
        "Green is pass rate. Amber is cost scaled to the most expensive arm in this file.</text>"
    )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"
