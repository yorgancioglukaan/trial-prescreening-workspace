from datetime import UTC, datetime
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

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
    clock.now.side_effect = [first_page_time, second_page_time]
    monkeypatch.setattr(clinicaltrials, "datetime", clock)

    candidates = prescreen_recruiting_studies("breast cancer", age=45, limit=3)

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
