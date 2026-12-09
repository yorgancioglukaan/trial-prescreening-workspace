from os import getenv
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import JsonValue
from sqlalchemy import create_engine, text

from trial_prescreening import clinicaltrials
from trial_prescreening.api import app
from trial_prescreening.search_runs import get_search_run, save_search_run


@pytest.fixture
def database_url() -> str:
    url = getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a migrated test PostgreSQL database")
    return url


def test_search_run_round_trip_in_postgresql(database_url: str) -> None:
    engine = create_engine(database_url)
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


def test_api_search_round_trip_in_postgresql(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    fetch = Mock(
        return_value={
            "studies": [
                {
                    "protocolSection": {
                        "identificationModule": {"nctId": "NCT00000001"},
                        "eligibilityModule": {"minimumAge": "18 Years"},
                        "statusModule": {"overallStatus": "RECRUITING"},
                    }
                }
            ]
        }
    )
    monkeypatch.setattr(clinicaltrials, "fetch_json", fetch)
    profile = {"condition": "breast cancer", "age": 45}

    with TestClient(app) as client:
        submitted = client.post("/search", json={**profile, "limit": 1})
        assert submitted.status_code == 200
        result = submitted.json()
        run_id = result["run_id"]
        assert run_id is not None
        try:
            retrieved = client.get(f"/search/{run_id}")
            assert retrieved.status_code == 200
            saved = retrieved.json()
            assert saved.pop("created_at")
            assert saved.pop("result_limit") == 1
            assert saved == result
            assert saved["profile"] == profile
            [candidate] = saved["candidates"]
            assert candidate["study"]["retrieved_at"]
            assert candidate["age_assessment"]["findings"] == ["missing_upper_bound"]
            fetch.assert_called_once()
        finally:
            with app.state.search_engine.begin() as connection:
                connection.execute(
                    text("DELETE FROM search_runs WHERE id = :run_id"),
                    {"run_id": run_id},
                )
