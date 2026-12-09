"""Store and retrieve completed searches in PostgreSQL."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import DateTime, Engine, Integer, Uuid, column, insert, select, table
from sqlalchemy.dialects.postgresql import JSONB

_search_runs = table(
    "search_runs",
    column("id", Uuid()),
    column("created_at", DateTime(timezone=True)),
    column("profile", JSONB()),
    column("result_limit", Integer()),
    column("candidates", JSONB()),
)


@dataclass(frozen=True)
class SearchRun:
    id: UUID
    created_at: datetime
    profile: dict[str, JsonValue]
    result_limit: int
    candidates: list[dict[str, JsonValue]]


def save_search_run(
    engine: Engine,
    *,
    profile: dict[str, JsonValue],
    result_limit: int,
    candidates: list[dict[str, JsonValue]],
) -> UUID:
    run_id = uuid4()
    statement = insert(_search_runs).values(
        id=run_id, profile=profile, result_limit=result_limit, candidates=candidates
    )
    with engine.begin() as connection:
        connection.execute(statement)
    return run_id


def get_search_run(engine: Engine, run_id: UUID) -> SearchRun | None:
    statement = select(_search_runs).where(_search_runs.c.id == run_id)
    with engine.connect() as connection:
        row = connection.execute(statement).one_or_none()
    if row is None:
        return None
    return SearchRun(
        id=row.id,
        created_at=row.created_at,
        profile=row.profile,
        result_limit=row.result_limit,
        candidates=row.candidates,
    )
