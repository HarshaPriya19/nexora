"""Run the fixed benchmark through the same agent the API exposes."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session
from app.api.schemas.models import EvaluationRequest
from app.core.exceptions import BadRequestError, NotFoundError
from app.database.repositories import EvaluationRepository
from app.evaluation.benchmark import persist_comparison, run_comparison
from app.evaluation.reports import write_report

router = APIRouter(prefix="/v1", tags=["evaluation"])


@router.post("/evaluations")
async def create_evaluation(
    body: EvaluationRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    container = request.app.state.container
    if not container.dataset_path_ready:
        raise BadRequestError("Benchmark dataset file is missing", code="dataset_missing")
    try:
        dataset = container.load_dataset()
        comparison = await run_comparison(
            agent=container.agent,
            session=session,
            dataset=dataset,
            policies=list(body.policies),
            limit=body.limit,
            require_mock=body.require_mock,
        )
    except ValueError as exc:
        raise BadRequestError(str(exc), code="evaluation_error") from exc
    await persist_comparison(session, comparison)
    report = comparison.to_dict(include_tasks=True)
    paths = write_report(report, container.settings.path(container.settings.results_dir))
    report["files"] = {name: str(path) for name, path in paths.items()}
    return report


@router.get("/evaluations/{run_id}")
async def get_evaluation(
    run_id: str,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    row = await EvaluationRepository(session).get(run_id)
    if row is None:
        raise NotFoundError(f"Evaluation run '{run_id}' was not found")
    summary = json.loads(row.summary_json)
    if not isinstance(summary, dict):
        raise BadRequestError("Stored evaluation summary is invalid", code="corrupt_evaluation")
    return summary
