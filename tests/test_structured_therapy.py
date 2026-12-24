from datetime import UTC, date, datetime
from uuid import UUID

import pytest
from pydantic import HttpUrl, ValidationError

from trial_prescreening.structured_therapy import (
    CaseTherapyEvidence,
    DenialPeriod,
    LookbackWindow,
    PartialDate,
    TherapyCriterion,
    TherapyTarget,
    TreatmentDenial,
    TreatmentEvent,
    TrialCriterionSource,
)


def test_criterion_preserves_unresolved_anchor_and_source() -> None:
    source = TrialCriterionSource(
        study_id="NCT00000001",
        url=HttpUrl("https://example.org/study/NCT00000001"),
        retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
        quote="  No systemic platinum therapy in the previous two years.\n",
    )
    criterion = TherapyCriterion(
        target=TherapyTarget(kind="class", name="platinum", delivery="systemic"),
        exposure="prohibited",
        source=source,
        window=LookbackWindow(amount=2, unit="years"),
    )

    assert criterion.window is not None
    assert criterion.window.anchor is None
    assert criterion.source.quote == source.quote
    assert (
        TherapyCriterion.model_validate_json(criterion.model_dump_json()) == criterion
    )


def test_case_evidence_round_trip_preserves_event_and_scoped_denial() -> None:
    evidence = CaseTherapyEvidence.model_validate(
        {
            "case_id": "da6f30d1-7ed3-4a54-8fc8-5accd56137af",
            "case_revision": 2,
            "evidence": [
                {
                    "kind": "event",
                    "target": {"kind": "agent", "name": "carboplatin"},
                    "source": {"passage_id": "p1", "quote": "Carboplatin in May 2023."},
                    "occurred_on": {"year": 2023, "month": 5},
                },
                {
                    "kind": "denial",
                    "target": {"kind": "agent", "name": "carboplatin"},
                    "source": {
                        "passage_id": "p2",
                        "quote": "No carboplatin at Clinic A in 2024.",
                    },
                    "time_scope": {"start": "2024-01-01", "end": "2024-12-31"},
                    "setting_scope": "specific",
                    "setting": "Clinic A",
                },
            ],
        }
    )
    event, denial = evidence.evidence

    assert evidence.case_id == UUID("da6f30d1-7ed3-4a54-8fc8-5accd56137af")
    assert evidence.case_revision == 2
    assert isinstance(event, TreatmentEvent)
    assert event.occurred_on == PartialDate(year=2023, month=5)
    assert isinstance(denial, TreatmentDenial)
    assert denial.time_scope == DenialPeriod(
        start=date(2024, 1, 1), end=date(2024, 12, 31)
    )
    assert denial.setting == "Clinic A"
    assert (
        CaseTherapyEvidence.model_validate_json(evidence.model_dump_json()) == evidence
    )


def test_incomplete_or_invalid_scope_is_not_silently_widened() -> None:
    fields = {
        "target": {"kind": "agent", "name": "carboplatin"},
        "source": {"passage_id": "p1", "quote": "Denies carboplatin."},
    }
    denial = TreatmentDenial.model_validate(fields)
    assert denial.time_scope == "unspecified"
    assert denial.setting_scope == "unspecified"

    with pytest.raises(ValidationError, match="specific setting scope"):
        TreatmentDenial.model_validate({**fields, "setting_scope": "specific"})
    with pytest.raises(ValidationError, match="on or after start"):
        DenialPeriod(start=date(2024, 12, 31), end=date(2024, 1, 1))


def test_invalid_dates_and_windows_are_rejected() -> None:
    with pytest.raises(ValidationError, match="requires a month"):
        PartialDate(year=2024, day=1)
    with pytest.raises(ValidationError, match="day is out of range"):
        PartialDate(year=2023, month=2, day=29)
    with pytest.raises(ValidationError, match="greater than 0"):
        LookbackWindow(amount=0, unit="months")
