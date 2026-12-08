import json
from pathlib import Path

from pytest import MonkeyPatch, mark

from trial_prescreening import fetch_trial_snapshots
from trial_prescreening.age_assessment import AgeAssessment, assess_age
from trial_prescreening.findings import FindingCode


@mark.parametrize(
    ("age_bounds", "expected_assessment"),
    [
        (
            {"minimumAge": "18 Years", "maximumAge": "75 Years"},
            AgeAssessment("supported", []),
        ),
        (
            {"minimumAge": "18 Years"},
            AgeAssessment("unknown", [FindingCode.MISSING_UPPER_BOUND]),
        ),
        (
            {"minimumAge": "18 Years", "maximumAge": "900 Months"},
            AgeAssessment("unknown", [FindingCode.UNSUPPORTED_UPPER_BOUND]),
        ),
    ],
    ids=["bounded", "missing-maximum", "unsupported-maximum"],
)
def test_snapshot_preserves_study_fields_for_age_assessment(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
    age_bounds: dict[str, str],
    expected_assessment: AgeAssessment,
) -> None:
    source_url = "https://clinicaltrials.gov/study/NCT00000001"
    manifest = {
        "registry_terms_url": "https://clinicaltrials.gov/terms-conditions",
        "registry_references": [{"id": "NCT00000001", "url": source_url}],
    }
    (tmp_path / "m0-fixtures.json").write_text(json.dumps(manifest), encoding="utf-8")

    def fake_fetch(url: str) -> dict[str, object]:
        if url.endswith("/version"):
            return {"dataTimestamp": "2026-12-06T00:00:00Z"}
        assert url.endswith("/studies/NCT00000001")
        return {
            "protocolSection": {
                "identificationModule": {
                    "nctId": "NCT00000002",
                    "nctIdAliases": ["NCT00000001"],
                },
                "eligibilityModule": {
                    **age_bounds,
                    "eligibilityCriteria": "Synthetic text excluded from the snapshot",
                },
                "statusModule": {
                    "overallStatus": "RECRUITING",
                    "lastUpdatePostDateStruct": {"date": "2026-12-01"},
                },
                "contactsLocationsModule": {
                    "centralContacts": [{"name": "Fictional contact"}]
                },
            }
        }

    monkeypatch.setattr(fetch_trial_snapshots, "ROOT", tmp_path)
    monkeypatch.setattr(fetch_trial_snapshots, "fetch_json", fake_fetch)

    fetch_trial_snapshots.main()

    [path] = (tmp_path / ".local-trial-snapshots").glob("*.json")
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    assert snapshot["registry_data_timestamp"] == "2026-12-06T00:00:00Z"
    [study] = snapshot["studies"]
    assert study == {
        "id": "NCT00000002",
        "requested_id": "NCT00000001",
        "source_url": source_url,
        "api_url": "https://clinicaltrials.gov/api/v2/studies/NCT00000001",
        "retrieved_at": study["retrieved_at"],
        "overall_status": "RECRUITING",
        "last_update_posted": "2026-12-01",
        "age_bounds": age_bounds,
    }
    saved_bounds = study["age_bounds"]
    assert (
        assess_age(45, saved_bounds.get("minimumAge"), saved_bounds.get("maximumAge"))
        == expected_assessment
    )
