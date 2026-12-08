"""Download a dated, local-only projection of the M0 study references."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from trial_prescreening.clinicaltrials import parse_study_record

ROOT = Path(__file__).resolve().parents[1]
API = "https://clinicaltrials.gov/api/v2"


def fetch_json(url: str) -> Any:
    with urlopen(url, timeout=30) as response:
        return json.load(response)


def main() -> None:
    manifest = json.loads((ROOT / "m0-fixtures.json").read_text(encoding="utf-8"))
    registry_timestamp = fetch_json(f"{API}/version")["dataTimestamp"]
    studies = []
    for reference in manifest["registry_references"]:
        study_id = reference["id"]
        if not re.fullmatch(r"NCT[0-9]{8}", study_id):
            raise ValueError(f"Invalid study ID in manifest: {study_id}")
        url = f"{API}/studies/{study_id}"
        record = parse_study_record(fetch_json(url), study_id)
        studies.append(
            {
                "id": record.canonical_id,
                "requested_id": record.requested_id,
                "source_url": reference["url"],
                "api_url": url,
                "retrieved_at": datetime.now(UTC).isoformat(),
                "overall_status": record.overall_status,
                "last_update_posted": record.last_update_posted,
                "age_bounds": {
                    field: value
                    for field, value in (
                        ("minimumAge", record.minimum_age),
                        ("maximumAge", record.maximum_age),
                    )
                    if value is not None
                },
            }
        )

    if fetch_json(f"{API}/version")["dataTimestamp"] != registry_timestamp:
        raise RuntimeError(
            "Registry refreshed during download. Run again for a consistent snapshot."
        )

    directory = ROOT / ".local-trial-snapshots"
    directory.mkdir(exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    path = directory / f"clinicaltrials-{timestamp}.json"
    snapshot = {
        "source": "ClinicalTrials.gov",
        "terms_url": manifest["registry_terms_url"],
        "registry_data_timestamp": registry_timestamp,
        "modifications": "Selected structured fields only. Absent age fields remain absent.",
        "studies": studies,
    }
    with path.open("x", encoding="utf-8") as output:
        json.dump(snapshot, output, indent=2)
        output.write("\n")
    print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
