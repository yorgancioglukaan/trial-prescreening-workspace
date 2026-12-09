"""HTTP entry point for the clinical trial prescreening workspace."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from json import JSONDecodeError
from os import getenv
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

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
from trial_prescreening.search_runs import get_search_run, save_search_run


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    url = getenv("DATABASE_URL")
    engine = (
        create_engine(url, pool_pre_ping=True, hide_parameters=True) if url else None
    )
    application.state.search_engine = engine
    try:
        yield
    finally:
        if engine is not None:
            engine.dispose()


app = FastAPI(title="Clinical Trial Prescreening Workspace", lifespan=lifespan)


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
    run_id: UUID | None


class SavedSearchResponse(BaseModel):
    run_id: UUID
    created_at: datetime
    result_limit: int
    profile: FictionalProfile
    candidates: list[SearchCandidate]


@app.get("/health")
async def health() -> dict[str, Literal["ok"]]:
    """Report that the API is running."""
    return {"status": "ok"}


@app.post("/search")
def search(request: SearchRequest, http_request: Request) -> SearchResponse:
    """Find recruiting studies and assess their age bounds for a fictional profile."""
    try:
        candidates = prescreen_recruiting_studies(
            request.condition, request.age, limit=request.limit
        )
    except (OSError, StudyParseError, JSONDecodeError, UnicodeError) as error:
        raise HTTPException(502, "ClinicalTrials.gov search is unavailable") from error

    profile = FictionalProfile(condition=request.condition, age=request.age)
    results = [
        SearchCandidate(study=candidate.study, age_assessment=candidate.age_assessment)
        for candidate in candidates
    ]
    engine = http_request.app.state.search_engine
    run_id = None
    if engine is not None:
        try:
            run_id = save_search_run(
                engine,
                profile=jsonable_encoder(profile),
                result_limit=request.limit,
                candidates=jsonable_encoder(results),
            )
        except SQLAlchemyError as error:
            raise HTTPException(503, "Search storage is unavailable") from error

    return SearchResponse(profile=profile, candidates=results, run_id=run_id)


@app.get("/search/{run_id}")
def retrieve_search(run_id: UUID, request: Request) -> SavedSearchResponse:
    """Retrieve a saved search without contacting ClinicalTrials.gov."""
    engine = request.app.state.search_engine
    if engine is None:
        raise HTTPException(503, "Search storage is not configured")
    try:
        run = get_search_run(engine, run_id)
    except SQLAlchemyError as error:
        raise HTTPException(503, "Search storage is unavailable") from error
    if run is None:
        raise HTTPException(404, "Search run not found")
    return SavedSearchResponse.model_validate(
        {
            "run_id": run.id,
            "created_at": run.created_at,
            "result_limit": run.result_limit,
            "profile": run.profile,
            "candidates": run.candidates,
        }
    )
