import pytest

from trial_prescreening.clinicaltrials import (
    StudyParseError,
    StudyRecord,
    parse_study_record,
)


def test_study_record_preserves_alias_and_raw_age_units() -> None:
    record = StudyRecord(
        canonical_id="NCT00000001",
        requested_id="NCT00000002",
        source_url="https://clinicaltrials.gov/study/NCT00000001",
        overall_status="RECRUITING",
        minimum_age="216 Months",
        maximum_age="75 Years",
    )

    assert record.canonical_id == "NCT00000001"
    assert record.requested_id == "NCT00000002"
    assert record.minimum_age == "216 Months"
    assert record.maximum_age == "75 Years"


def test_study_record_preserves_absent_upper_bound() -> None:
    record = StudyRecord(
        canonical_id="NCT00000001",
        requested_id="NCT00000001",
        source_url="https://clinicaltrials.gov/study/NCT00000001",
        minimum_age="18 Years",
    )

    assert record.minimum_age == "18 Years"
    assert record.maximum_age is None
    assert record.overall_status is None


def test_parse_study_record_accepts_alias_and_preserves_raw_fields() -> None:
    record = parse_study_record(
        {
            "protocolSection": {
                "identificationModule": {
                    "nctId": "NCT00000001",
                    "nctIdAliases": ["NCT00000002"],
                },
                "eligibilityModule": {"minimumAge": "216 Months"},
                "statusModule": {
                    "overallStatus": "RECRUITING",
                    "lastUpdatePostDateStruct": {"date": "2026-12-01"},
                },
            },
        },
        "NCT00000002",
    )

    assert record == StudyRecord(
        canonical_id="NCT00000001",
        requested_id="NCT00000002",
        source_url="https://clinicaltrials.gov/study/NCT00000002",
        overall_status="RECRUITING",
        minimum_age="216 Months",
        last_update_posted="2026-12-01",
    )


def test_parse_study_record_allows_missing_optional_modules() -> None:
    record = parse_study_record(
        {"protocolSection": {"identificationModule": {"nctId": "NCT00000001"}}},
        "NCT00000001",
    )

    assert record.minimum_age is None
    assert record.maximum_age is None
    assert record.overall_status is None


@pytest.mark.parametrize(
    ("protocol", "error"),
    [
        ([], "protocolSection"),
        ({}, "identificationModule"),
        ({"identificationModule": {"nctId": "invalid"}}, "nctId"),
        (
            {"identificationModule": {"nctId": "NCT00000002"}},
            "wrong study",
        ),
        (
            {
                "identificationModule": {"nctId": "NCT00000001"},
                "eligibilityModule": {"maximumAge": 75},
            },
            "maximumAge",
        ),
    ],
)
def test_parse_study_record_rejects_invalid_response(
    protocol: object, error: str
) -> None:
    with pytest.raises(StudyParseError, match=error):
        parse_study_record({"protocolSection": protocol}, "NCT00000001")
