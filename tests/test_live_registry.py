import re

import pytest

from trial_prescreening.age_assessment import assess_age
from trial_prescreening.prescreening import prescreen_recruiting_studies


def test_live_registry_prescreening(request: pytest.FixtureRequest) -> None:
    if not request.config.getoption("--live-registry"):
        pytest.skip("Pass --live-registry to query ClinicalTrials.gov")

    fictional_age = 45
    try:
        candidates = prescreen_recruiting_studies(
            "breast cancer", age=fictional_age, limit=1
        )
    except (OSError, ValueError) as error:
        pytest.fail(f"Live ClinicalTrials.gov search failed: {error}")

    assert len(candidates) == 1, "Expected one recruiting study for the smoke query"
    [candidate] = candidates
    study = candidate.study
    assert re.fullmatch(r"NCT[0-9]{8}", study.canonical_id)
    assert study.source_url == f"https://clinicaltrials.gov/study/{study.canonical_id}"
    assert study.overall_status == "RECRUITING"
    assert candidate.age_assessment == assess_age(
        fictional_age, study.minimum_age, study.maximum_age
    )
