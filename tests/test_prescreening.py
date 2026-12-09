from datetime import UTC, datetime
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest

from trial_prescreening import clinicaltrials
from trial_prescreening.age_assessment import AgeAssessment
from trial_prescreening.findings import FindingCode
from trial_prescreening.prescreening import (
    FictionalProfile,
    prescreen_recruiting_studies,
)


def test_prescreening_keeps_all_candidates_with_source_and_assessment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bounds = [
        {"minimumAge": "18 Years", "maximumAge": "75 Years"},
        {"maximumAge": "40 Years"},
        {"minimumAge": "18 Years"},
        {"minimumAge": "18 Years", "maximumAge": "90 Years"},
    ]
    requests: list[dict[str, list[str]]] = []

    def fake_fetch(url: str) -> dict[str, object]:
        query = parse_qs(urlsplit(url).query)
        requests.append(query)
        page_indices = [0] if "pageToken" not in query else [1, 2, 3]
        return {
            "studies": [
                {
                    "protocolSection": {
                        "identificationModule": {"nctId": f"NCT{index + 1:08d}"},
                        "eligibilityModule": bounds[index],
                        "statusModule": {"overallStatus": "RECRUITING"},
                    }
                }
                for index in page_indices
            ],
            "nextPageToken": "next page" if page_indices == [0] else "unused",
        }

    monkeypatch.setattr(clinicaltrials, "fetch_json", fake_fetch)
    first_page_time = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)
    second_page_time = datetime(2026, 12, 9, 10, 0, 1, tzinfo=UTC)
    clock = Mock()
    clock.now.side_effect = [first_page_time, second_page_time, second_page_time]
    monkeypatch.setattr(clinicaltrials, "datetime", clock)

    candidates = prescreen_recruiting_studies(" breast cancer ", age=45, limit=3)

    assert [candidate.profile for candidate in candidates] == [
        FictionalProfile(condition="breast cancer", age=45)
    ] * 3
    assert [
        (candidate.study.minimum_age, candidate.study.maximum_age)
        for candidate in candidates
    ] == [("18 Years", "75 Years"), (None, "40 Years"), ("18 Years", None)]

    assert len(requests) == 2
    assert requests[1] == {**requests[0], "pageToken": ["next page"]}
    assert [candidate.study.retrieved_at for candidate in candidates] == [
        first_page_time,
        second_page_time,
        second_page_time,
    ]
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

    candidate = prescreen_recruiting_studies("breast cancer", age=None, limit=1)[0]
    assert candidate.profile.age is None
    assert candidate.study.minimum_age == "18 Years"
    assert candidate.study.maximum_age == "75 Years"
    assert candidate.age_assessment == AgeAssessment(
        "unknown", [FindingCode.MISSING_PROFILE_AGE]
    )


def test_prescreening_rejects_invalid_age_before_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fetch = Mock()
    monkeypatch.setattr(clinicaltrials, "fetch_json", fetch)

    with pytest.raises(ValueError, match="at least 18"):
        prescreen_recruiting_studies("breast cancer", age=17)

    fetch.assert_not_called()
