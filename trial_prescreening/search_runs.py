"""Store and retrieve completed searches in PostgreSQL."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import DateTime, Engine, Integer, Uuid, column, insert, select, table
from sqlalchemy.dialects.postgresql import JSONB

from trial_prescreening.synthetic_cases import SyntheticCaseRevision, case_revisions

_search_runs = table(
    "search_runs",
    column("id", Uuid()),
    column("created_at", DateTime(timezone=True)),
    column("profile", JSONB()),
    column("result_limit", Integer()),
    column("candidates", JSONB()),
    column("case_id", Uuid()),
    column("case_revision", Integer()),
)


@dataclass(frozen=True)
class SearchCaseRevision:
    case_id: UUID
    revision: int
    current_revision: int


@dataclass(frozen=True)
class SearchRun:
    id: UUID
    created_at: datetime
    profile: dict[str, JsonValue]
    result_limit: int
    candidates: list[dict[str, JsonValue]]
    case: SearchCaseRevision | None = None


def save_search_run(
    engine: Engine,
    *,
    profile: dict[str, JsonValue],
    result_limit: int,
    candidates: list[dict[str, JsonValue]],
    case: SyntheticCaseRevision | None = None,
) -> UUID:
    run_id = uuid4()
    statement = insert(_search_runs).values(
        id=run_id,
        profile=profile,
        result_limit=result_limit,
        candidates=candidates,
        case_id=case.case_id if case else None,
        case_revision=case.revision if case else None,
    )
    with engine.begin() as connection:
        connection.execute(statement)
    return run_id


def get_search_run(engine: Engine, run_id: UUID) -> SearchRun | None:
    current_revision = (
        select(case_revisions.c.revision)
        .where(case_revisions.c.case_id == _search_runs.c.case_id)
        .order_by(case_revisions.c.revision.desc())
        .limit(1)
        .scalar_subquery()
    )
    statement = select(_search_runs, current_revision.label("current_revision")).where(
        _search_runs.c.id == run_id
    )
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
        case=SearchCaseRevision(row.case_id, row.case_revision, row.current_revision)
        if row.case_id is not None
        else None,
    )
