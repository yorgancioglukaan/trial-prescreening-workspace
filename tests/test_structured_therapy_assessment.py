from datetime import UTC, date, datetime
from uuid import UUID

import pytest
from pydantic import HttpUrl

from trial_prescreening.findings import FindingCode
from trial_prescreening.structured_therapy import (
    CaseEvidenceSource,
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
from trial_prescreening.structured_therapy_assessment import assess_structured_therapy

_TARGET = TherapyTarget(kind="agent", name="carboplatin")
_RULE = TherapyCriterion(
    target=_TARGET,
    exposure="prohibited",
    window=LookbackWindow(amount=1, unit="months", anchor="screening"),
    source=TrialCriterionSource(
        study_id="NCT00000001",
        url=HttpUrl("https://example.org/study/NCT00000001"),
        retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
        quote="Exclude prior carboplatin within one month before screening.",
    ),
)
_DATES = {"screening": date(2024, 3, 31)}
_FULL_DENIAL = TreatmentDenial(
    target=_TARGET,
    source=CaseEvidenceSource(
        passage_id="p2", quote="No carboplatin anywhere from February 29 to March 30."
    ),
    time_scope=DenialPeriod(start=date(2024, 2, 29), end=date(2024, 3, 30)),
    setting_scope="all",
)


def _case(*items: TreatmentEvent | TreatmentDenial) -> CaseTherapyEvidence:
    return CaseTherapyEvidence(case_id=UUID(int=1), case_revision=1, evidence=items)


def _event(month: int, day: int | None = None) -> TreatmentEvent:
    return TreatmentEvent(
        target=_TARGET,
        source=CaseEvidenceSource(passage_id="p1", quote="Received carboplatin."),
        occurred_on=PartialDate(year=2024, month=month, day=day),
    )


@pytest.mark.parametrize(("month", "day"), [(2, 29), (3, 30)])
def test_exposure_at_included_boundaries(month: int, day: int) -> None:
    case = _case(_event(month, day))
    prohibited = assess_structured_therapy(_RULE, case, anchor_dates=_DATES)
    required = assess_structured_therapy(
        _RULE.model_copy(update={"exposure": "required"}), case, anchor_dates=_DATES
    )
    assert prohibited.assessment == "contradicted"
    assert required.assessment == "supported"
    assert prohibited.citations == (case.evidence[0].source,)


@pytest.mark.parametrize(("month", "day"), [(2, 28), (3, 31), (3, None)])
def test_outside_or_partially_overlapping_event_cannot_clear_window(
    month: int, day: int | None
) -> None:
    result = assess_structured_therapy(
        _RULE, _case(_event(month, day)), anchor_dates=_DATES
    )
    assert result.assessment == "unknown"
    assert result.findings == (FindingCode.MISSING_PRIOR_THERAPY_DETAILS,)


def test_missing_anchor_date_leaves_window_unresolved() -> None:
    result = assess_structured_therapy(_RULE, _case(_event(3, 1)))
    assert result.assessment == "unknown"
    assert result.findings == (FindingCode.UNRESOLVED_THERAPY_WINDOW,)


def test_only_full_coverage_supports_prohibition() -> None:
    narrow = _FULL_DENIAL.model_copy(
        update={"setting_scope": "specific", "setting": "Clinic A"}
    )
    short = _FULL_DENIAL.model_copy(
        update={
            "time_scope": DenialPeriod(start=date(2024, 3, 1), end=date(2024, 3, 30))
        }
    )
    for denial in (narrow, short):
        assert (
            assess_structured_therapy(
                _RULE, _case(denial), anchor_dates=_DATES
            ).assessment
            == "unknown"
        )

    result = assess_structured_therapy(_RULE, _case(_FULL_DENIAL), anchor_dates=_DATES)
    assert result.assessment == "supported"
    assert result.citations == (_FULL_DENIAL.source,)


def test_conflicting_exposure_and_denial_are_cited() -> None:
    event = _event(3, 1)
    result = assess_structured_therapy(
        _RULE, _case(event, _FULL_DENIAL), anchor_dates=_DATES
    )
    assert result.assessment == "unknown"
    assert result.findings == (FindingCode.CONFLICTING_PROFILE_EVIDENCE,)
    assert result.citations == (event.source, _FULL_DENIAL.source)


def test_unbounded_rule_requires_all_prior_denial() -> None:
    rule = _RULE.model_copy(update={"window": None, "exposure": "required"})
    denial = _FULL_DENIAL.model_copy(update={"time_scope": "all_prior"})
    assert assess_structured_therapy(rule, _case(_FULL_DENIAL)).assessment == "unknown"
    assert assess_structured_therapy(rule, _case(denial)).assessment == "contradicted"


def test_agent_is_not_automatically_mapped_to_class() -> None:
    rule = _RULE.model_copy(
        update={"target": TherapyTarget(kind="class", name="platinum")}
    )
    result = assess_structured_therapy(rule, _case(_event(3, 1)), anchor_dates=_DATES)
    assert result.assessment == "unknown"
