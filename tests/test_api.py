from datetime import UTC, datetime
from unittest.mock import Mock
from urllib.error import URLError
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import JsonValue
from sqlalchemy.exc import SQLAlchemyError

from trial_prescreening import api, clinicaltrials
from trial_prescreening.api import app
from trial_prescreening.search_runs import SearchRun


@pytest.fixture(autouse=True)
def clear_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)


def test_health_reports_api_is_running() -> None:
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_search_returns_profile_once_and_source_linked_assessment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        clinicaltrials,
        "fetch_json",
        Mock(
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
        ),
    )
    with TestClient(app) as client:
        response = client.post(
            "/search", json={"condition": " breast cancer ", "age": 45, "limit": 1}
        )

    assert response.status_code == 200
    result = response.json()
    assert result["run_id"] is None
    assert result["profile"] == {"condition": "breast cancer", "age": 45}
    [candidate] = result["candidates"]
    assert set(candidate) == {"study", "age_assessment"}
    assert (
        candidate["study"]["source_url"]
        == "https://clinicaltrials.gov/study/NCT00000001"
    )
    assert candidate["study"]["retrieved_at"]
    assert candidate["age_assessment"] == {
        "assessment": "unknown",
        "findings": ["missing_upper_bound"],
    }


@pytest.mark.parametrize(
    "payload",
    [
        {"condition": " "},
        {"condition": "breast cancer", "age": 17},
        {"condition": "breast cancer", "age": "45"},
        {"condition": "breast cancer", "limit": 101},
    ],
)
def test_search_rejects_invalid_input_before_fetching(
    monkeypatch: pytest.MonkeyPatch, payload: dict[str, object]
) -> None:
    fetch = Mock()
    monkeypatch.setattr(clinicaltrials, "fetch_json", fetch)
    with TestClient(app) as client:
        response = client.post("/search", json=payload)

    assert response.status_code == 422
    fetch.assert_not_called()


def test_search_reports_registry_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        clinicaltrials, "fetch_json", Mock(side_effect=URLError("upstream failure"))
    )
    with TestClient(app) as client:
        response = client.post("/search", json={"condition": "breast cancer"})

    assert response.status_code == 502
    assert response.json() == {"detail": "ClinicalTrials.gov search is unavailable"}


def test_search_saves_and_retrieves_run(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = Mock()
    run_id = uuid4()
    profile: dict[str, JsonValue] = {"condition": "breast cancer", "age": None}
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://localhost/test")
    monkeypatch.setattr(api, "create_engine", Mock(return_value=engine))
    fetch = Mock(return_value={"studies": []})
    monkeypatch.setattr(clinicaltrials, "fetch_json", fetch)
    save = Mock(return_value=run_id)
    monkeypatch.setattr(api, "save_search_run", save)
    retrieve = Mock(
        side_effect=[
            SearchRun(run_id, datetime(2026, 12, 9, tzinfo=UTC), profile, 1, []),
            None,
            SQLAlchemyError("storage failure"),
        ]
    )
    monkeypatch.setattr(api, "get_search_run", retrieve)

    with TestClient(app) as client:
        submitted = client.post("/search", json={**profile, "limit": 1})
        saved = client.get(f"/search/{run_id}")
        missing = client.get(f"/search/{uuid4()}")
        unavailable = client.get(f"/search/{run_id}")

    assert submitted.status_code == 200
    assert submitted.json() == {
        "run_id": str(run_id),
        "profile": profile,
        "candidates": [],
    }
    save.assert_called_once_with(engine, profile=profile, result_limit=1, candidates=[])
    assert saved.status_code == 200
    assert saved.json() == {
        **submitted.json(),
        "created_at": "2026-12-09T00:00:00Z",
        "result_limit": 1,
    }
    assert missing.status_code == 404
    assert unavailable.status_code == 503
    fetch.assert_called_once()
    engine.dispose.assert_called_once()


def test_retrieve_search_requires_storage() -> None:
    with TestClient(app) as client:
        response = client.get(f"/search/{uuid4()}")

    assert response.status_code == 503
