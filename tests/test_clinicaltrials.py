from trial_prescreening.clinicaltrials import StudyRecord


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
