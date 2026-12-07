import json
from pathlib import Path

from pytest import MonkeyPatch

from trial_prescreening import fetch_trial_snapshots


def test_snapshot_keeps_only_selected_fields_and_preserves_missing_bound(
    tmp_path: Path, monkeypatch: MonkeyPatch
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
                    "minimumAge": "18 Years",
                    "eligibilityCriteria": "Synthetic text excluded from the snapshot",
                },
                "statusModule": {"overallStatus": "RECRUITING"},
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
        "last_update_posted": None,
        "age_bounds": {"minimumAge": "18 Years"},
    }
