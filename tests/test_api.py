from fastapi.testclient import TestClient

from trial_prescreening.api import app


def test_health_reports_api_is_running() -> None:
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
