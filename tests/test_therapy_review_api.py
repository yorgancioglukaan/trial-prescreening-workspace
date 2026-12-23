import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from trial_prescreening.api import app
from trial_prescreening.ollama import OllamaAssessmentModel, OllamaError
from trial_prescreening.therapy_review import SYNTHETIC_THERAPY_CASES


def test_review_returns_supported_evidence_without_a_verifier_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (passage,) = SYNTHETIC_THERAPY_CASES["documented-treatment"]
    complete = Mock(
        return_value=json.dumps({"support_quote": passage.text, "denial_quote": None})
    )
    monkeypatch.setattr(OllamaAssessmentModel, "complete", complete)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with TestClient(app) as client:
        response = client.post("/demo/therapy/cases/documented-treatment/review")

    assert response.status_code == 200
    review = response.json()
    assert review["passages"] == [passage.model_dump()]
    assert review["extraction"] == {"support_quote": passage.text, "denial_quote": None}
    assert review["denial_verified"] is None
    assert review["assessment"] == "supported"
    assert review["review_required"] is False
    complete.assert_called_once()


def test_review_keeps_a_disputed_denial_visible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    support, denial = SYNTHETIC_THERAPY_CASES["conflicting-history"]
    complete = Mock(
        side_effect=[
            json.dumps({"support_quote": support.text, "denial_quote": denial.text}),
            '{"covers_prior_platinum_history":false}',
        ]
    )
    monkeypatch.setattr(OllamaAssessmentModel, "complete", complete)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with TestClient(app) as client:
        assert "conflicting-history" in client.get("/demo/therapy/cases").json()
        response = client.post("/demo/therapy/cases/conflicting-history/review")

    assert response.status_code == 200
    review = response.json()
    assert review["synthetic"] is True
    assert review["passages"] == [support.model_dump(), denial.model_dump()]
    assert review["extraction"]["denial_quote"] == denial.text
    assert review["denial_verified"] is False
    assert review["initial_assessment"]["assessment"] == "unknown"
    assert review["verified_assessment"]["assessment"] == "supported"
    assert review["assessment"] == "unknown"
    assert review["review_required"] is True
    assert complete.call_count == 2


def test_review_only_accepts_predefined_ids_and_reports_provider_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    complete = Mock(side_effect=OllamaError("private provider details"))
    monkeypatch.setattr(OllamaAssessmentModel, "complete", complete)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with TestClient(app) as client:
        assert client.post("/demo/therapy/cases/arbitrary/review").status_code == 404
        complete.assert_not_called()
        response = client.post("/demo/therapy/cases/documented-treatment/review")

    assert response.status_code == 502
    assert response.json()["code"] == "therapy_review_unavailable"
    assert "private provider details" not in response.text
