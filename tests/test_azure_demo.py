import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from trial_prescreening.azure_demo import app


@pytest.mark.parametrize(
    ("case_id", "assessment", "findings"),
    [
        ("within-age-bounds", "supported", []),
        ("above-maximum-age", "contradicted", ["above_maximum_age"]),
        ("missing-maximum-age", "unknown", ["missing_upper_bound"]),
    ],
)
def test_demo_serves_predefined_assessments(
    case_id: str, assessment: str, findings: list[str]
) -> None:
    with TestClient(app) as client:
        listed = client.get("/demo/cases").json()
        response: Response = client.get(f"/demo/cases/{case_id}")

    assert response.status_code == 200
    assert response.json() == {
        "synthetic": True,
        "case": next(case for case in listed if case["id"] == case_id),
        "age_assessment": {"assessment": assessment, "findings": findings},
    }


def test_demo_exposes_read_only_cases_and_health() -> None:
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/demo/cases/arbitrary-profile").status_code == 404
        assert client.post("/demo/cases").status_code == 405
        assert client.post("/search").status_code == 404
