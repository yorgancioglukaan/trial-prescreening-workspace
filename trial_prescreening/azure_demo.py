"""Read-only synthetic demo for the limited Azure deployment."""

from dataclasses import dataclass

from fastapi import FastAPI, HTTPException

from trial_prescreening.age_assessment import AgeAssessment, assess_age


@dataclass(frozen=True)
class SyntheticCase:
    id: str
    profile_age: int
    minimum_age: str
    maximum_age: str | None


@dataclass(frozen=True)
class SyntheticCaseResult:
    case: SyntheticCase
    age_assessment: AgeAssessment
    synthetic: bool = True


_CASES = {
    case.id: case
    for case in (
        SyntheticCase("within-age-bounds", 45, "18 Years", "65 Years"),
        SyntheticCase("above-maximum-age", 72, "18 Years", "65 Years"),
        SyntheticCase("missing-maximum-age", 45, "18 Years", None),
    )
}

app = FastAPI(
    title="Clinical Trial Prescreening Synthetic Demo",
    description=(
        "Predefined fictional profiles and study age bounds for a deployment demo. "
        "Research only. An age assessment does not determine trial eligibility."
    ),
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/demo/cases")
def list_cases() -> list[SyntheticCase]:
    return list(_CASES.values())


@app.get("/demo/cases/{case_id}")
def review_case(case_id: str) -> SyntheticCaseResult:
    case = _CASES.get(case_id)
    if case is None:
        raise HTTPException(404, "Unknown synthetic case")
    return SyntheticCaseResult(
        case=case,
        age_assessment=assess_age(case.profile_age, case.minimum_age, case.maximum_age),
    )
