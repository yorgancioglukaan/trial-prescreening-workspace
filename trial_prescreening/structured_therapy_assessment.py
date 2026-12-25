"""Compare a confirmed therapy rule with structured fictional case evidence."""

from calendar import monthrange
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from trial_prescreening.findings import AssessmentOutcome, FindingCode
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
)


@dataclass(frozen=True)
class StructuredTherapyAssessment:
    assessment: AssessmentOutcome
    findings: tuple[FindingCode, ...] = ()
    citations: tuple[CaseEvidenceSource, ...] = ()


def _window_dates(window: LookbackWindow, anchor: date) -> tuple[date, date]:
    """Include the lower boundary and exclude the anchor day for prior exposure."""
    if window.unit in ("days", "weeks"):
        days = window.amount * (7 if window.unit == "weeks" else 1)
        start = anchor - timedelta(days=days)
    else:
        months = window.amount * (12 if window.unit == "years" else 1)
        year, month_index = divmod(anchor.year * 12 + anchor.month - 1 - months, 12)
        month = month_index + 1
        start = date(year, month, min(anchor.day, monthrange(year, month)[1]))
    return start, anchor - timedelta(days=1)


def _event_dates(value: PartialDate) -> tuple[date, date]:
    first_month = value.month or 1
    last_month = value.month or 12
    return (
        date(value.year, first_month, value.day or 1),
        date(
            value.year, last_month, value.day or monthrange(value.year, last_month)[1]
        ),
    )


def _same_target(left: TherapyTarget, right: TherapyTarget) -> bool:
    return (
        left.kind == right.kind
        and left.name.strip().casefold() == right.name.strip().casefold()
    )


def _event_match(
    event: TreatmentEvent, target: TherapyTarget, period: tuple[date, date] | None
) -> Literal["match", "possible", "outside"]:
    observed = event.target
    if observed.kind == target.kind and not _same_target(observed, target):
        return "outside"
    if (
        target.delivery is not None
        and observed.delivery is not None
        and observed.delivery != target.delivery
    ):
        return "outside"

    if period is not None:
        if event.occurred_on is None:
            return "possible"
        first, last = _event_dates(event.occurred_on)
        start, end = period
        if last < start or first > end:
            return "outside"
        if first < start or last > end:
            return "possible"

    if not _same_target(observed, target) or (
        target.delivery is not None and observed.delivery is None
    ):
        return "possible"
    return "match"


def _denial_covers(
    denial: TreatmentDenial,
    target: TherapyTarget,
    period: tuple[date, date] | None,
) -> bool:
    if denial.setting_scope != "all" or not _same_target(denial.target, target):
        return False
    if denial.target.delivery != target.delivery:
        return False
    scope = denial.time_scope
    if scope == "all_prior":
        return True
    return (
        isinstance(scope, DenialPeriod)
        and period is not None
        and scope.start <= period[0] <= period[1] <= scope.end
    )


def assess_structured_therapy(
    criterion: TherapyCriterion,
    case: CaseTherapyEvidence,
    *,
    anchor_dates: Mapping[str, date] | None = None,
) -> StructuredTherapyAssessment:
    """Assess one confirmed rule using exact target names within each target kind."""
    period = None
    window = criterion.window
    if window is not None:
        anchor = (anchor_dates or {}).get(window.anchor) if window.anchor else None
        if anchor is None:
            return StructuredTherapyAssessment(
                "unknown", (FindingCode.UNRESOLVED_THERAPY_WINDOW,)
            )
        try:
            period = _window_dates(window, anchor)
        except (OverflowError, ValueError):
            return StructuredTherapyAssessment(
                "unknown", (FindingCode.UNRESOLVED_THERAPY_WINDOW,)
            )

    events: list[TreatmentEvent] = []
    possible: list[CaseEvidenceSource] = []
    denials: list[TreatmentDenial] = []
    for item in case.evidence:
        if isinstance(item, TreatmentEvent):
            match = _event_match(item, criterion.target, period)
            if match == "match":
                events.append(item)
            elif match == "possible":
                possible.append(item.source)
        else:
            denials.append(item)

    covering = [
        item for item in denials if _denial_covers(item, criterion.target, period)
    ]
    conflicting: list[CaseEvidenceSource] = []
    for event in events:
        event_period = _event_dates(event.occurred_on) if event.occurred_on else period
        conflicting.extend(
            denial.source
            for denial in denials
            if _denial_covers(denial, event.target, event_period) or denial in covering
        )

    event_sources = tuple(event.source for event in events)
    denial_sources = tuple(denial.source for denial in covering)
    if conflicting:
        return StructuredTherapyAssessment(
            "unknown",
            (FindingCode.CONFLICTING_PROFILE_EVIDENCE,),
            tuple(dict.fromkeys((*event_sources, *conflicting))),
        )
    if events:
        outcome: AssessmentOutcome = (
            "supported" if criterion.exposure == "required" else "contradicted"
        )
        return StructuredTherapyAssessment(outcome, citations=event_sources)
    if covering and not possible:
        outcome = "contradicted" if criterion.exposure == "required" else "supported"
        return StructuredTherapyAssessment(outcome, citations=denial_sources)
    return StructuredTherapyAssessment(
        "unknown",
        (FindingCode.MISSING_PRIOR_THERAPY_DETAILS,),
        (*possible, *denial_sources),
    )
