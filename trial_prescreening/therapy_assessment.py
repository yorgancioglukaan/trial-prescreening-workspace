"""Evidence contract for the prior platinum-containing therapy criterion."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from trial_prescreening.findings import AssessmentOutcome, FindingCode

EvidenceText = Annotated[str, StringConstraints(min_length=1)]


class TherapyAssessmentInput(BaseModel):
    """Hand-selected material supplied to the model."""

    model_config = ConfigDict(extra="forbid")

    criterion: EvidenceText
    profile_excerpts: list[EvidenceText]


class TherapyAssessmentOutput(BaseModel):
    """Proposed assessment and verbatim citations from the supplied material."""

    model_config = ConfigDict(extra="forbid")

    assessment: AssessmentOutcome
    findings: list[
        Literal[
            FindingCode.MISSING_PRIOR_THERAPY_DETAILS,
            FindingCode.CONFLICTING_PROFILE_EVIDENCE,
        ]
    ]
    explanation: EvidenceText
    criterion_quote: EvidenceText
    profile_quotes: list[EvidenceText]
    information_to_check: EvidenceText | None
