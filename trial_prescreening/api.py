"""HTTP entry point for the clinical trial prescreening workspace."""

from dataclasses import dataclass
from json import JSONDecodeError
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from trial_prescreening.age_assessment import AgeAssessment
from trial_prescreening.clinicaltrials import (
    DEFAULT_RESULT_LIMIT,
    StudyParseError,
    StudyRecord,
)
from trial_prescreening.prescreening import (
    FictionalProfile,
    prescreen_recruiting_studies,
)

app = FastAPI(title="Clinical Trial Prescreening Workspace")


class SearchRequest(BaseModel):
    """Search parameters for a fictional profile."""

    model_config = ConfigDict(extra="forbid")

    condition: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    age: Annotated[int, Field(strict=True, ge=18)] | None = None
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] = DEFAULT_RESULT_LIMIT


@dataclass(frozen=True)
class SearchCandidate:
    study: StudyRecord
    age_assessment: AgeAssessment


@dataclass(frozen=True)
class SearchResponse:
    profile: FictionalProfile
    candidates: list[SearchCandidate]


@app.get("/health")
async def health() -> dict[str, Literal["ok"]]:
    """Report that the API is running."""
    return {"status": "ok"}


@app.post("/search")
def search(request: SearchRequest) -> SearchResponse:
    """Find recruiting studies and assess their age bounds for a fictional profile."""
    try:
        candidates = prescreen_recruiting_studies(
            request.condition, request.age, limit=request.limit
        )
    except (OSError, StudyParseError, JSONDecodeError, UnicodeError) as error:
        raise HTTPException(502, "ClinicalTrials.gov search is unavailable") from error

    return SearchResponse(
        profile=FictionalProfile(condition=request.condition, age=request.age),
        candidates=[
            SearchCandidate(
                study=candidate.study, age_assessment=candidate.age_assessment
            )
            for candidate in candidates
        ],
    )
