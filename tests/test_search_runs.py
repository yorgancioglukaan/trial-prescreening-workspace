from os import getenv
from uuid import uuid4

import pytest
from pydantic import JsonValue
from sqlalchemy import create_engine, text

from trial_prescreening.search_runs import get_search_run, save_search_run


def test_search_run_round_trip_in_postgresql() -> None:
    url = getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a migrated test PostgreSQL database")

    engine = create_engine(url)
    profile: dict[str, JsonValue] = {"condition": "breast cancer", "age": None}
    candidates: list[dict[str, JsonValue]] = [
        {
            "study": {
                "source_url": "https://clinicaltrials.gov/study/NCT00000001",
                "retrieved_at": "2026-12-09T10:00:00Z",
                "minimum_age": "18 Years",
                "maximum_age": None,
            },
            "age_assessment": {
                "assessment": "unknown",
                "findings": ["missing_profile_age", "missing_upper_bound"],
            },
        }
    ]
    try:
        run_id = save_search_run(
            engine, profile=profile, result_limit=1, candidates=candidates
        )
        try:
            saved = get_search_run(engine, run_id)
            assert saved is not None
            assert saved.id == run_id
            assert saved.created_at.utcoffset() is not None
            assert saved.profile == profile
            assert saved.result_limit == 1
            assert saved.candidates == candidates
            assert get_search_run(engine, uuid4()) is None
        finally:
            with engine.begin() as connection:
                connection.execute(
                    text("DELETE FROM search_runs WHERE id = :run_id"),
                    {"run_id": run_id},
                )
    finally:
        engine.dispose()
