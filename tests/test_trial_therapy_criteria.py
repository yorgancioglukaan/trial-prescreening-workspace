import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from trial_prescreening import clinicaltrials
from trial_prescreening.api import app
from trial_prescreening.ollama import OllamaAssessmentModel
from trial_prescreening.trial_therapy_criteria import supported_trial_therapy_excerpts

CRITERION = "- At least one prior platinum-containing systemic therapy."


@pytest.mark.parametrize(
    ("eligibility", "expected"),
    [
        (f"## Inclusion Criteria\n{CRITERION}\n- Age 18 years or older.", [CRITERION]),
        (f"Exclusion Criteria:\n{CRITERION}", []),
        (f"Inclusion Criteria:\n{CRITERION[:-1]} within the past year.", []),
        (
            f"Inclusion Criteria:\n{CRITERION}\n  Only the most recent course counts.",
            [],
        ),
        (f"Inclusion Criteria:\n- Either of the following:\n  {CRITERION}", []),
        (CRITERION, []),
    ],
)
def test_only_standalone_supported_inclusion_bullets_are_selectable(
    eligibility: str, expected: list[str]
) -> None:
    assert supported_trial_therapy_excerpts(eligibility) == expected


def test_assess_selected_trial_criterion_from_a_saved_search(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    study = {
        "protocolSection": {
            "identificationModule": {"nctId": "NCT00000001"},
            "statusModule": {"overallStatus": "RECRUITING"},
            "eligibilityModule": {
                "eligibilityCriteria": f"Inclusion Criteria:\n{CRITERION}"
            },
        }
    }
    fetch = Mock(
        side_effect=lambda url: {"studies": [study]} if "/studies?" in url else study
    )
    monkeypatch.setattr(clinicaltrials, "fetch_json", fetch)
    quote = "The infusion log confirms prior IV carboplatin administration."
    complete = Mock(
        return_value=json.dumps({"support_quote": quote, "denial_quote": None})
    )
    monkeypatch.setattr(OllamaAssessmentModel, "complete", complete)
    engine = create_engine(database_url)
    try:
        with TestClient(app) as client:
            profile = {"condition": "breast cancer", "therapy_excerpts": [quote]}
            created = client.post("/cases", json=profile)
            assert created.status_code == 201
            case_id = created.json()["case_id"]
            try:
                saved = client.post(f"/cases/{case_id}/search", json={"limit": 1})
                assert saved.status_code == 201
                run_id = saved.json()["run_id"]
                path = f"/cases/{case_id}/searches/{run_id}/studies/NCT00000001"
                source = client.get(f"{path}/eligibility")
                assert source.status_code == 200
                assert source.json()["supported_excerpts"] == [CRITERION]
                endpoint = f"{path}/therapy-assessment"
                unsupported = client.post(
                    endpoint, json={"excerpt": "Not in the registry"}
                )
                assert unsupported.status_code == 422
                wrong_study = client.get(
                    path.replace("NCT00000001", "NCT00000002") + "/eligibility"
                )
                assert wrong_study.status_code == 404
                complete.assert_not_called()
                result = client.post(endpoint, json={"excerpt": CRITERION})
                assert result.status_code == 200
                review = result.json()
                assert review["assessment"] == "supported"
                assert review["criterion"] == CRITERION
                assert review["study_id"] == "NCT00000001"
                assert (
                    review["source_url"]
                    == "https://clinicaltrials.gov/study/NCT00000001"
                )
                assert review["run_id"] == run_id
                assert review["case_revision"] == 1
                assert json.loads(complete.call_args.args[0])["criterion"] == CRITERION
                edited = client.put(
                    f"/cases/{case_id}", json={**profile, "expected_revision": 1}
                )
                assert edited.status_code == 200
                assert (
                    client.post(endpoint, json={"excerpt": CRITERION}).status_code
                    == 409
                )
                complete.assert_called_once()
            finally:
                with engine.begin() as connection:
                    connection.execute(
                        text("DELETE FROM synthetic_cases WHERE id=:id"),
                        {"id": case_id},
                    )
    finally:
        engine.dispose()
