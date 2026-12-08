"""Condition-based candidate retrieval and structured age assessment."""

from dataclasses import dataclass

from trial_prescreening.age_assessment import AgeAssessment, assess_age
from trial_prescreening.clinicaltrials import StudyRecord, search_recruiting_studies


@dataclass(frozen=True)
class PrescreenedCandidate:
    study: StudyRecord
    age_assessment: AgeAssessment


def prescreen_recruiting_studies(
    condition: str, age: int | None
) -> list[PrescreenedCandidate]:
    """Assess age for every candidate on the first page, in registry order."""
    return [
        PrescreenedCandidate(
            study=study,
            age_assessment=assess_age(age, study.minimum_age, study.maximum_age),
        )
        for study in search_recruiting_studies(condition)
    ]
