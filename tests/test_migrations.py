from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config


def test_initial_migration_generates_postgresql_sql() -> None:
    output = StringIO()
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"), output_buffer=output)

    command.upgrade(config, "head", sql=True)

    sql = output.getvalue()
    assert "CREATE TABLE search_runs" in sql
    assert "TIMESTAMP WITH TIME ZONE" in sql
    assert "profile JSONB NOT NULL" in sql
    assert "candidates JSONB NOT NULL" in sql
    assert "result_limit BETWEEN 1 AND 100" in sql
