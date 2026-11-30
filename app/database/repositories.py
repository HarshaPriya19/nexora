"""Persistence helpers.

Each save commits its own transaction. A usage row for a provider call should
survive even when the HTTP handler later returns an error.
"""

from __future__ import annotations

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    AgentRunRecord,
    EvaluationResultRecord,
    EvaluationRunRecord,
    UsageRecord,
)


class UsageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, record: UsageRecord) -> UsageRecord:
        self._session.add(record)
        await self._session.commit()
        return record

    async def list_recent(self, *, limit: int, offset: int) -> list[UsageRecord]:
        statement: Select[tuple[UsageRecord]] = (
            select(UsageRecord).order_by(UsageRecord.id.desc()).limit(limit).offset(offset)
        )
        result = await self._session.execute(statement)
        return list(result.scalars().all())

    async def count(self) -> int:
        result = await self._session.execute(select(func.count()).select_from(UsageRecord))
        return int(result.scalar_one())


class AgentRunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, record: AgentRunRecord) -> AgentRunRecord:
        self._session.add(record)
        await self._session.commit()
        return record

    async def get(self, run_id: str) -> AgentRunRecord | None:
        statement = select(AgentRunRecord).where(AgentRunRecord.run_id == run_id)
        result = await self._session.execute(statement)
        return result.scalar_one_or_none()


class EvaluationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_run(self, record: EvaluationRunRecord) -> EvaluationRunRecord:
        self._session.add(record)
        await self._session.flush()
        return record

    async def add_results(self, records: list[EvaluationResultRecord]) -> None:
        self._session.add_all(records)

    async def commit(self) -> None:
        await self._session.commit()

    async def get(self, run_id: str) -> EvaluationRunRecord | None:
        statement = select(EvaluationRunRecord).where(EvaluationRunRecord.run_id == run_id)
        result = await self._session.execute(statement)
        return result.scalar_one_or_none()
