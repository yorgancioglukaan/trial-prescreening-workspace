import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from trial_prescreening import api
from trial_prescreening.clinicaltrials import StudyEligibility
from trial_prescreening.prescreening import FictionalProfile
from trial_prescreening.search_runs import SearchCaseRevision, SearchRun
from trial_prescreening.synthetic_cases import SyntheticCaseRevision

_NOW = datetime(2026, 1, 1, tzinfo=UTC)
_CASE = SyntheticCaseRevision(
    UUID(int=1),
    2,
    _NOW,
    FictionalProfile(condition="fictional condition", age=45),
    ("Received carboplatin on May 1, 2023.",),
)
_STUDY = StudyEligibility(
    "NCT00000001",
    "https://example.org/study/NCT00000001",
    _NOW,
    None,
    "Prior carboplatin within one year before screening is required.",
)
_RUN = SearchRun(
    UUID(int=2),
    _NOW,
    {},
    1,
    [{"study": {"canonical_id": _STUDY.study_id}}],
    SearchCaseRevision(_CASE.case_id, _CASE.revision, _CASE.revision),
)
_ENDPOINT = (
    f"/cases/{_CASE.case_id}/searches/{_RUN.id}/studies/"
    f"{_STUDY.study_id}/structured-therapy-reviews"
)


@pytest.fixture
def review_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, Mock, Mock]]:
    target = {"kind": "agent", "name": "carboplatin"}
    complete = Mock(
        side_effect=[
            json.dumps(
                {
                    "rule": {
                        "target": target,
                        "exposure": "required",
                        "window": {"amount": 1, "unit": "years", "anchor": "screening"},
                        "quote": _STUDY.eligibility_text,
                    },
                    "review_quote": None,
                }
            ),
            json.dumps(
                {
                    "evidence": [
                        {
                            "kind": "event",
                            "target": target,
                            "occurred_on": {"year": 2023, "month": 5, "day": 1},
                            "source": {
                                "passage_id": "passage-1",
                                "quote": _CASE.therapy_excerpts[0],
                            },
                        }
                    ]
                }
            ),
        ]
    )
    load_case = Mock(return_value=_CASE)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(api, "_load_search_run", Mock(return_value=_RUN))
    monkeypatch.setattr(api, "_load_synthetic_case", load_case)
    monkeypatch.setattr(api, "fetch_study_eligibility", Mock(return_value=_STUDY))
    monkeypatch.setattr(api.OllamaAssessmentModel, "complete", complete)
    with TestClient(api.app) as client:
        yield client, complete, load_case


def test_approval_is_bound_to_the_proposal_and_consumes_review_id(
    review_client: tuple[TestClient, Mock, Mock],
) -> None:
    client, complete, _ = review_client
    proposed = client.post(
        _ENDPOINT, json={"anchor_dates": {"screening": "2024-01-01"}}
    )
    assert proposed.status_code == 200, proposed.text
    pending = proposed.json()
    assert pending["status"] == "awaiting_review"
    assert (
        pending["proposal"]["criterion"]["source"]["quote"] == _STUDY.eligibility_text
    )
    assert pending["evidence"] is None
    complete.assert_called_once()

    decision = f"{_ENDPOINT}/{pending['review_id']}/decision"
    wrong_study = decision.replace(_STUDY.study_id, "NCT00000002")
    assert client.post(wrong_study, json={"accepted": True}).status_code == 404
    assert client.post(decision, json={"accepted": "true"}).status_code == 422

    accepted = client.post(decision, json={"accepted": True})
    assert accepted.status_code == 200, accepted.text
    result = accepted.json()
    assert result["status"] == "assessed"
    assert result["assessment"]["assessment"] == "supported"
    assert result["evidence"]["case_revision"] == _CASE.revision
    assert result["current_case_revision"] == _CASE.revision
    assert result["proposal"] == pending["proposal"]
    assert client.post(decision, json={"accepted": True}).status_code == 404
    assert complete.call_count == 2


def test_case_edit_blocks_pending_review(
    review_client: tuple[TestClient, Mock, Mock],
) -> None:
    client, complete, load_case = review_client
    proposed = client.post(_ENDPOINT)
    assert proposed.status_code == 200, proposed.text
    load_case.return_value = replace(_CASE, revision=_CASE.revision + 1)
    review_id = proposed.json()["review_id"]
    response = client.post(f"{_ENDPOINT}/{review_id}/decision", json={"accepted": True})
    assert response.status_code == 409
    assert response.json()["code"] == "stale_case_revision"
    complete.assert_called_once()


def test_expired_review_needs_a_new_proposal(
    review_client: tuple[TestClient, Mock, Mock], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, complete, _ = review_client
    clock = Mock(return_value=100)
    monkeypatch.setattr(api, "monotonic", clock)
    proposed = client.post(_ENDPOINT)
    assert proposed.status_code == 200, proposed.text
    review_id = proposed.json()["review_id"]
    clock.return_value += api._THERAPY_REVIEW_TTL
    response = client.post(
        f"{_ENDPOINT}/{review_id}/decision", json={"accepted": False}
    )
    assert response.status_code == 404
    complete.assert_called_once()
