"""Evidence review for predefined fictional prior-therapy cases."""

from typing import Literal

from pydantic import BaseModel

from trial_prescreening.findings import AssessmentOutcome, FindingCode
from trial_prescreening.model import AssessmentModel
from trial_prescreening.therapy_assessment import (
    TherapyAssessmentInput,
    TherapyAssessmentOutput,
    TherapyEvidenceExtraction,
    derive_prior_therapy_assessment,
    extract_prior_therapy_evidence,
    verify_prior_therapy_denial,
)
from trial_prescreening.therapy_retrieval import TherapyPassage

_CRITERION = "The participant must have previously received platinum-containing systemic therapy."

SYNTHETIC_THERAPY_CASES = {
    "documented-treatment": (
        TherapyPassage(
            id="infusion-log",
            text="The prior infusion log confirms that IV carboplatin was administered.",
        ),
    ),
    "conflicting-history": (
        TherapyPassage(
            id="infusion-record",
            text="The archived note confirms prior systemic treatment with IV cisplatin.",
        ),
        TherapyPassage(
            id="intake-history",
            text="The intake summary states the patient has never received systemic platinum therapy.",
        ),
    ),
}


class TherapyReview(BaseModel):
    case_id: str
    synthetic: Literal[True] = True
    criterion: str
    passages: list[TherapyPassage]
    extraction: TherapyEvidenceExtraction
    denial_verified: bool | None
    initial_assessment: TherapyAssessmentOutput
    verified_assessment: TherapyAssessmentOutput
    assessment: AssessmentOutcome
    review_required: bool


def review_synthetic_therapy_case(
    case_id: str, model: AssessmentModel
) -> TherapyReview:
    return review_therapy_passages(
        case_id, list(SYNTHETIC_THERAPY_CASES[case_id]), model
    )


def review_therapy_passages(
    case_id: str,
    passages: list[TherapyPassage],
    model: AssessmentModel,
    *,
    criterion: str = _CRITERION,
) -> TherapyReview:
    evidence = TherapyAssessmentInput(
        criterion=criterion, profile_excerpts=[passage.text for passage in passages]
    )
    extraction = (
        extract_prior_therapy_evidence(evidence, model)
        if passages
        else TherapyEvidenceExtraction(support_quote=None, denial_quote=None)
    )
    initial = derive_prior_therapy_assessment(evidence, extraction)
    verified = initial
    denial_verified = None
    if extraction.denial_quote is not None:
        denial_verified = verify_prior_therapy_denial(
            evidence, extraction.denial_quote, model
        )
        if not denial_verified:
            verified = derive_prior_therapy_assessment(
                evidence,
                TherapyEvidenceExtraction(
                    support_quote=extraction.support_quote, denial_quote=None
                ),
            )

    review_required = (
        denial_verified is False
        and FindingCode.CONFLICTING_PROFILE_EVIDENCE in initial.findings
    )
    return TherapyReview(
        case_id=case_id,
        criterion=evidence.criterion,
        passages=passages,
        extraction=extraction,
        denial_verified=denial_verified,
        initial_assessment=initial,
        verified_assessment=verified,
        assessment="unknown" if review_required else verified.assessment,
        review_required=review_required,
    )
