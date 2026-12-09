from unittest.mock import Mock
from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient

from trial_prescreening import clinicaltrials
from trial_prescreening.api import app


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
