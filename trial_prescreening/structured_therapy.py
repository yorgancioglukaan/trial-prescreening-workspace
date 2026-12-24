"""Source-linked contracts for structured prior-therapy assessment."""

from datetime import date
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    model_validator,
)

NonBlankText = Annotated[str, StringConstraints(pattern=r"\S")]
PositiveInteger = Annotated[int, Field(strict=True, gt=0)]


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TherapyTarget(_Contract):
    kind: Literal["agent", "class"]
    name: NonBlankText
    delivery: Literal["systemic", "local"] | None = None


class LookbackWindow(_Contract):
    """A missing anchor leaves the time window unresolved."""

    amount: PositiveInteger
    unit: Literal["days", "weeks", "months", "years"]
    anchor: (
        Literal["screening", "enrollment", "randomization", "treatment_start"] | None
    ) = None


class TrialCriterionSource(_Contract):
    study_id: Annotated[str, StringConstraints(pattern=r"^NCT[0-9]{8}$")]
    url: HttpUrl
    retrieved_at: AwareDatetime
    quote: NonBlankText


class TherapyCriterion(_Contract):
    """A single exposure rule. A missing window represents any prior time."""

    target: TherapyTarget
    exposure: Literal["required", "prohibited"]
    source: TrialCriterionSource
    window: LookbackWindow | None = None


class PartialDate(_Contract):
    """Preserve the original precision of a treatment date."""

    year: Annotated[int, Field(strict=True, ge=1, le=9999)]
    month: Annotated[int, Field(strict=True, ge=1, le=12)] | None = None
    day: Annotated[int, Field(strict=True, ge=1, le=31)] | None = None

    @model_validator(mode="after")
    def check_calendar_date(self) -> Self:
        if self.day is not None:
            if self.month is None:
                raise ValueError("A day requires a month")
            date(self.year, self.month, self.day)
        return self


class CaseEvidenceSource(_Contract):
    passage_id: NonBlankText
    quote: NonBlankText


class TreatmentEvent(_Contract):
    kind: Literal["event"] = "event"
    target: TherapyTarget
    source: CaseEvidenceSource
    occurred_on: PartialDate | None = None


class DenialPeriod(_Contract):
    start: date
    end: date

    @model_validator(mode="after")
    def check_date_order(self) -> Self:
        if self.end < self.start:
            raise ValueError("End must be on or after start")
        return self


class TreatmentDenial(_Contract):
    """Capture how much history the quoted denial actually covers."""

    kind: Literal["denial"] = "denial"
    target: TherapyTarget
    source: CaseEvidenceSource
    time_scope: Literal["all_prior", "unspecified"] | DenialPeriod = "unspecified"
    setting_scope: Literal["all", "specific", "unspecified"] = "unspecified"
    setting: NonBlankText | None = None

    @model_validator(mode="after")
    def check_setting_scope(self) -> Self:
        if (self.setting_scope == "specific") != (self.setting is not None):
            raise ValueError("A setting is required only for a specific setting scope")
        return self


TreatmentEvidence = Annotated[
    TreatmentEvent | TreatmentDenial, Field(discriminator="kind")
]


class CaseTherapyEvidence(_Contract):
    case_id: UUID
    case_revision: PositiveInteger
    evidence: tuple[TreatmentEvidence, ...]
