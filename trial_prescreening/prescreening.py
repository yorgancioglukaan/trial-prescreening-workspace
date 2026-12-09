"""Condition-based candidate retrieval and structured age assessment."""

from dataclasses import dataclass

from trial_prescreening.age_assessment import (
    AgeAssessment,
    assess_age,
    validate_profile_age,
)
from trial_prescreening.clinicaltrials import (
    DEFAULT_RESULT_LIMIT,
    StudyRecord,
    search_recruiting_studies,
)


@dataclass(frozen=True)
class FictionalProfile:
    condition: str
    age: int | None


@dataclass(frozen=True)
class PrescreenedCandidate:
    """Assessment with its profile input and original registry evidence."""

    study: StudyRecord
    age_assessment: AgeAssessment
    profile: FictionalProfile


def prescreen_recruiting_studies(
    condition: str, age: int | None, *, limit: int = DEFAULT_RESULT_LIMIT
) -> list[PrescreenedCandidate]:
    """Assess age for every retrieved candidate, in registry order."""
    validate_profile_age(age)
    profile = FictionalProfile(condition=condition.strip(), age=age)
    return [
        PrescreenedCandidate(
            study=study,
            age_assessment=assess_age(
                profile.age, study.minimum_age, study.maximum_age
            ),
            profile=profile,
        )
        for study in search_recruiting_studies(profile.condition, limit=limit)
    ]
