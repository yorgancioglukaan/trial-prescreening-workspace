import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from trial_prescreening.api import app
from trial_prescreening.ollama import OllamaAssessmentModel, OllamaError


def test_saved_therapy_excerpts_are_versioned_and_used_for_assessment(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    quote = "The infusion log confirms prior IV carboplatin administration."
    complete = Mock(
        return_value=json.dumps({"support_quote": quote, "denial_quote": None})
    )
    monkeypatch.setattr(OllamaAssessmentModel, "complete", complete)
    engine = create_engine(database_url)
    try:
        with TestClient(app) as client:
            profile = {"condition": "breast cancer", "age": 45}
            created = client.post(
                "/cases", json={**profile, "therapy_excerpts": [quote]}
            )
            assert created.status_code == 201
            case_id = created.json()["case_id"]
            path = f"/cases/{case_id}"
            endpoint = f"{path}/therapy-assessment"
            try:
                edited = client.put(
                    path, json={**profile, "age": 46, "expected_revision": 1}
                )
                assert edited.status_code == 200
                assert edited.json()["therapy_excerpts"] == [quote]
                assessed = client.post(endpoint)
                assert assessed.status_code == 200
                review = assessed.json()
                assert review["case_revision"] == review["current_case_revision"] == 2
                assert review["out_of_date"] is False
                assert review["assessment"] == "supported"
                assert review["passages"] == [{"id": "passage-1", "text": quote}]
                complete.assert_called_once()
                assert json.loads(complete.call_args.args[0])["profile_excerpts"] == [
                    quote
                ]

                complete.side_effect = OllamaError("private provider details")
                failed = client.post(endpoint)
                assert failed.status_code == 502
                assert failed.json()["code"] == "therapy_review_unavailable"
                assert "private provider details" not in failed.text
                complete.reset_mock()

                cleared = client.put(
                    path,
                    json={
                        **profile,
                        "expected_revision": 2,
                        "therapy_excerpts": [],
                    },
                )
                assert cleared.status_code == 200
                unknown = client.post(endpoint)
                assert unknown.status_code == 200
                assert unknown.json()["assessment"] == "unknown"
                assert unknown.json()["case_revision"] == 3
                assert unknown.json()["passages"] == []
                complete.assert_not_called()
                with engine.connect() as connection:
                    original = connection.execute(
                        text(
                            "SELECT therapy_excerpts FROM synthetic_case_revisions "
                            "WHERE case_id = :id AND revision = 1"
                        ),
                        {"id": case_id},
                    ).scalar_one()
                assert original == [quote]
            finally:
                with engine.begin() as connection:
                    connection.execute(
                        text("DELETE FROM synthetic_cases WHERE id = :id"),
                        {"id": case_id},
                    )
    finally:
        engine.dispose()
