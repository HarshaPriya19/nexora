from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from app.database.models import (
    AgentRunRecord,
    EvaluationResultRecord,
    EvaluationRunRecord,
    UsageRecord,
)


def test_migration_matches_model_columns(tmp_path, monkeypatch) -> None:
    database = tmp_path / "migrated.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{database.as_posix()}")
    monkeypatch.setenv("GATEWAY_LOAD_DOTENV", "0")
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(f"sqlite:///{database.as_posix()}")
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {"usage_records", "agent_runs", "evaluation_runs", "evaluation_results"} <= tables
    expected = {
        "usage_records": UsageRecord,
        "agent_runs": AgentRunRecord,
        "evaluation_runs": EvaluationRunRecord,
        "evaluation_results": EvaluationResultRecord,
    }
    for table_name, model in expected.items():
        migrated = {column["name"] for column in inspector.get_columns(table_name)}
        declared = {column.name for column in model.__table__.columns}
        assert migrated == declared
    engine.dispose()
