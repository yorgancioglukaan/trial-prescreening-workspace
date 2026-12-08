import pytest

from trial_prescreening import clinicaltrials
from trial_prescreening.age_assessment import AgeAssessment
from trial_prescreening.findings import FindingCode
from trial_prescreening.prescreening import prescreen_recruiting_studies


def test_prescreening_keeps_all_candidates_with_source_and_assessment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bounds = [
        {"minimumAge": "18 Years", "maximumAge": "75 Years"},
        {"maximumAge": "40 Years"},
        {"minimumAge": "18 Years"},
    ]

    def fake_fetch(url: str) -> dict[str, object]:
        return {
            "studies": [
                {
                    "protocolSection": {
                        "identificationModule": {"nctId": f"NCT{index:08d}"},
                        "eligibilityModule": age_bounds,
                        "statusModule": {"overallStatus": "RECRUITING"},
                    }
                }
                for index, age_bounds in enumerate(bounds, start=1)
            ]
        }

    monkeypatch.setattr(clinicaltrials, "fetch_json", fake_fetch)

    candidates = prescreen_recruiting_studies("breast cancer", age=45)

    assert [candidate.study.source_url for candidate in candidates] == [
        "https://clinicaltrials.gov/study/NCT00000001",
        "https://clinicaltrials.gov/study/NCT00000002",
        "https://clinicaltrials.gov/study/NCT00000003",
    ]
    assert [candidate.age_assessment for candidate in candidates] == [
        AgeAssessment("supported", []),
        AgeAssessment(
            "contradicted",
            [FindingCode.MISSING_LOWER_BOUND, FindingCode.ABOVE_MAXIMUM_AGE],
        ),
        AgeAssessment("unknown", [FindingCode.MISSING_UPPER_BOUND]),
    ]
