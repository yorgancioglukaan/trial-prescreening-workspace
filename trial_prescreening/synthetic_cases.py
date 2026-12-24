"""Persist fictional cases and their versioned profiles in PostgreSQL."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Connection,
    DateTime,
    Engine,
    Integer,
    Row,
    String,
    Uuid,
    column,
    func,
    insert,
    select,
    table,
)
from sqlalchemy.dialects.postgresql import JSONB

from trial_prescreening.age_assessment import validate_profile_age
from trial_prescreening.prescreening import FictionalProfile

_cases = table("synthetic_cases", column("id", Uuid()))
case_revisions = table(
    "synthetic_case_revisions",
    column("case_id", Uuid()),
    column("revision", Integer()),
    column("created_at", DateTime(timezone=True)),
    column("condition", String(200)),
    column("age", Integer()),
    column("therapy_excerpts", JSONB()),
)


@dataclass(frozen=True)
class SyntheticCaseRevision:
    case_id: UUID
    revision: int
    created_at: datetime
    profile: FictionalProfile
    therapy_excerpts: tuple[str, ...] = ()


class StaleCaseRevision(ValueError):
    """The case changed after the caller read it."""


def _normalize_profile(profile: FictionalProfile) -> FictionalProfile:
    condition = profile.condition.strip()
    if not 1 <= len(condition) <= 200:
        raise ValueError("Condition must contain between 1 and 200 characters")
    validate_profile_age(profile.age)
    return FictionalProfile(condition=condition, age=profile.age)


def _insert_revision(
    connection: Connection,
    case_id: UUID,
    revision: int,
    profile: FictionalProfile,
    therapy_excerpts: tuple[str, ...],
) -> SyntheticCaseRevision:
    created_at = connection.execute(
        insert(case_revisions)
        .values(
            case_id=case_id,
            revision=revision,
            condition=profile.condition,
            age=profile.age,
            therapy_excerpts=list(therapy_excerpts),
        )
        .returning(case_revisions.c.created_at)
    ).scalar_one()
    return SyntheticCaseRevision(
        case_id, revision, created_at, profile, therapy_excerpts
    )


def create_synthetic_case(
    engine: Engine, profile: FictionalProfile, *, therapy_excerpts: tuple[str, ...] = ()
) -> SyntheticCaseRevision:
    """Create the case and its first revision in one transaction."""
    profile = _normalize_profile(profile)
    case_id = uuid4()
    with engine.begin() as connection:
        connection.execute(insert(_cases).values(id=case_id))
        return _insert_revision(connection, case_id, 1, profile, therapy_excerpts)


def revise_synthetic_case(
    engine: Engine,
    case_id: UUID,
    profile: FictionalProfile,
    *,
    expected_revision: int,
    therapy_excerpts: tuple[str, ...] | None = None,
) -> SyntheticCaseRevision | None:
    """Append a revision only if the caller still has the latest version."""
    profile = _normalize_profile(profile)
    with engine.begin() as connection:
        # Serialize edits to this case before reading its latest revision.
        locked = connection.execute(
            select(_cases.c.id).where(_cases.c.id == case_id).with_for_update()
        ).scalar_one_or_none()
        if locked is None:
            return None
        latest = connection.execute(
            select(case_revisions.c.revision, case_revisions.c.therapy_excerpts)
            .where(case_revisions.c.case_id == case_id)
            .order_by(case_revisions.c.revision.desc())
            .limit(1)
        ).one()
        if latest.revision != expected_revision:
            raise StaleCaseRevision("Case changed. Reopen it before editing again.")
        if therapy_excerpts is None:
            therapy_excerpts = tuple(latest.therapy_excerpts)
        return _insert_revision(
            connection, case_id, latest.revision + 1, profile, therapy_excerpts
        )


def get_synthetic_case(engine: Engine, case_id: UUID) -> SyntheticCaseRevision | None:
    """Reopen a case at its most recent revision."""
    statement = (
        select(case_revisions)
        .where(case_revisions.c.case_id == case_id)
        .order_by(case_revisions.c.revision.desc())
        .limit(1)
    )
    with engine.connect() as connection:
        row = connection.execute(statement).one_or_none()
    return _saved_revision(row) if row is not None else None


def list_synthetic_cases(
    engine: Engine, *, limit: int, offset: int
) -> list[SyntheticCaseRevision]:
    """Return the latest profile for each saved case, most recently edited first."""
    latest = (
        select(
            case_revisions.c.case_id,
            func.max(case_revisions.c.revision).label("revision"),
        )
        .group_by(case_revisions.c.case_id)
        .subquery()
    )
    statement = (
        select(case_revisions)
        .join(
            latest,
            (latest.c.case_id == case_revisions.c.case_id)
            & (latest.c.revision == case_revisions.c.revision),
        )
        .order_by(case_revisions.c.created_at.desc(), case_revisions.c.case_id)
        .limit(limit)
        .offset(offset)
    )
    with engine.connect() as connection:
        return [_saved_revision(row) for row in connection.execute(statement)]


def _saved_revision(row: Row[Any]) -> SyntheticCaseRevision:
    return SyntheticCaseRevision(
        case_id=row.case_id,
        revision=row.revision,
        created_at=row.created_at,
        profile=FictionalProfile(condition=row.condition, age=row.age),
        therapy_excerpts=tuple(row.therapy_excerpts),
    )
