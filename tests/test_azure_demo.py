from collections import deque

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from trial_prescreening import azure_demo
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


def test_demo_rate_limit_recovers_after_the_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 100.0
    monkeypatch.setattr(azure_demo, "monotonic", lambda: now)
    monkeypatch.setattr(azure_demo, "_REQUEST_LIMIT", 2)
    monkeypatch.setattr(azure_demo, "_request_times", deque())

    with TestClient(app) as client:
        assert client.get("/demo/cases").status_code == 200
        assert client.get("/docs").status_code == 200
        response = client.get("/demo/cases")
        assert response.status_code == 429
        assert response.headers["Retry-After"] == "60"
        assert client.get("/health").status_code == 200

        now += 60
        assert client.get("/demo/cases").status_code == 200


def test_public_demo_enforces_the_daily_quota(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    from trial_prescreening.demo_daily_limit import DailyQuotaUnavailable

    quota = Mock()
    quota.reserve.side_effect = [None, 7200, DailyQuotaUnavailable()]
    monkeypatch.setattr(azure_demo, "configured_daily_limiter", lambda: quota)
    monkeypatch.setattr(azure_demo, "_request_times", deque())
    with TestClient(app) as client:
        assert client.get("/demo/cases").status_code == 200
        response = client.get("/health")
        assert response.status_code == 429
        assert response.headers["Retry-After"] == "7200"
        assert client.get("/demo/cases").status_code == 503
