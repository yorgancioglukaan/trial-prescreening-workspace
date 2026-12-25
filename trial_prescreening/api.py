"""HTTP entry point for the clinical trial prescreening workspace."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime
from json import JSONDecodeError
from logging import getLogger
from os import getenv
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from trial_prescreening.age_assessment import AgeAssessment
from trial_prescreening.clinicaltrials import (
    DEFAULT_RESULT_LIMIT,
    StudyEligibility,
    StudyParseError,
    StudyRecord,
    fetch_study_eligibility,
)
from trial_prescreening.model import ModelRequestError
from trial_prescreening.ollama import OllamaAssessmentModel
from trial_prescreening.prescreening import (
    FictionalProfile,
    prescreen_recruiting_studies,
)
from trial_prescreening.search_runs import SearchRun, get_search_run, save_search_run
from trial_prescreening.structured_therapy import CaseTherapyEvidence
from trial_prescreening.structured_therapy_assessment import StructuredTherapyAssessment
from trial_prescreening.structured_therapy_workflow import (
    TherapyReviewGraph,
    TherapyReviewStatus,
    build_structured_therapy_workflow,
)
from trial_prescreening.synthetic_cases import (
    StaleCaseRevision,
    SyntheticCaseRevision,
    create_synthetic_case,
    get_synthetic_case,
    list_synthetic_cases,
    revise_synthetic_case,
)
from trial_prescreening.therapy_assessment import AssessmentResponseError
from trial_prescreening.therapy_retrieval import TherapyPassage
from trial_prescreening.therapy_review import (
    SYNTHETIC_THERAPY_CASES,
    TherapyReview,
    review_synthetic_therapy_case,
    review_therapy_passages,
)
from trial_prescreening.trial_therapy_criteria import supported_trial_therapy_excerpts
from trial_prescreening.trial_therapy_extraction import TrialTherapyProposal

logger = getLogger("uvicorn.error.requests")
_HTTP_ERROR_CODES = {
    404: "not_found",
    405: "method_not_allowed",
    409: "stale_case_revision",
    502: "registry_unavailable",
    503: "storage_unavailable",
}


class ErrorResponse(BaseModel):
    code: str
    message: str
    request_id: str


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    url = getenv("DATABASE_URL")
    try:
        engine = (
            create_engine(
                url,
                pool_pre_ping=True,
                pool_timeout=5,
                hide_parameters=True,
                connect_args={"connect_timeout": 5},
            )
            if url
            else None
        )
    except SQLAlchemyError:
        raise RuntimeError("Invalid search storage configuration") from None
    application.state.search_engine = engine
    application.state.therapy_reviews = {}
    application.state.therapy_review_lock = Lock()
    try:
        yield
    finally:
        if engine is not None:
            engine.dispose()


app = FastAPI(
    title="Clinical Trial Prescreening Workspace",
    lifespan=lifespan,
    responses={500: {"model": ErrorResponse}},
)
_WORKSPACE_DIR = Path(__file__).with_name("workspace")
app.mount(
    "/workspace-assets", StaticFiles(directory=_WORKSPACE_DIR), name="workspace-assets"
)


@app.get("/workspace", include_in_schema=False)
def workspace_page() -> FileResponse:
    return FileResponse(_WORKSPACE_DIR / "index.html")


def _error_response(
    request: Request, status: int, code: str, message: str
) -> JSONResponse:
    error = ErrorResponse(
        code=code, message=message, request_id=request.state.request_id
    )
    return JSONResponse(status_code=status, content=error.model_dump())


@app.middleware("http")
async def track_request(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    request_id = str(uuid4())
    request.state.request_id = request_id
    try:
        response = await call_next(request)
    except Exception:  # noqa: BLE001 - keep unexpected exception details out of request logs
        response = _error_response(
            request, 500, "internal_error", "An unexpected error occurred"
        )
    response.headers["X-Request-ID"] = request_id
    level = logger.error if response.status_code >= 500 else logger.info
    level("request_id=%s status=%d", request_id, response.status_code)
    return response


@app.exception_handler(RequestValidationError)
async def handle_validation_error(
    request: Request, _error: RequestValidationError
) -> JSONResponse:
    return _error_response(
        request, 422, "invalid_request", "Check the request against the API schema"
    )


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(
    request: Request, error: StarletteHTTPException
) -> JSONResponse:
    response = _error_response(
        request,
        error.status_code,
        _HTTP_ERROR_CODES.get(error.status_code, "http_error"),
        str(error.detail),
    )
    if error.headers:
        response.headers.update(error.headers)
    return response


ConditionTerm = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


class SearchRequest(BaseModel):
    """Search parameters for a fictional profile."""

    model_config = ConfigDict(extra="forbid")

    condition: ConditionTerm
    age: Annotated[int, Field(strict=True, ge=18)] | None = None
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] = DEFAULT_RESULT_LIMIT


class CaseSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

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


class SavedCaseSearchResponse(SavedSearchResponse):
    case_id: UUID
    case_revision: int
    current_case_revision: int
    out_of_date: bool


class SyntheticCaseRequest(BaseModel):
    """Profile fields for a new fictional case."""

    model_config = ConfigDict(extra="forbid")

    condition: ConditionTerm
    age: Annotated[int, Field(strict=True, ge=18, le=2_147_483_647)] | None = None
    therapy_excerpts: Annotated[
        tuple[
            Annotated[
                str,
                StringConstraints(strip_whitespace=True, min_length=1, max_length=1500),
            ],
            ...,
        ],
        Field(max_length=8),
    ] = ()


class SyntheticCaseEdit(SyntheticCaseRequest):
    """Replace the fictional profile based on a specific saved revision."""

    expected_revision: Annotated[int, Field(strict=True, ge=1)]


class CaseTherapyAssessment(TherapyReview):
    case_revision: int
    current_case_revision: int
    out_of_date: bool


class TrialTherapyAssessment(CaseTherapyAssessment):
    run_id: UUID
    study_id: str
    source_url: str
    source_retrieved_at: datetime
    last_update_posted: str | None


class TrialEligibilityResponse(BaseModel):
    source: StudyEligibility
    supported_excerpts: list[str]


class TrialCriterionSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    excerpt: Annotated[str, StringConstraints(min_length=1, max_length=400)]


class StructuredTherapyProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    anchor_dates: dict[
        Literal["screening", "enrollment", "randomization", "treatment_start"], date
    ] = Field(default_factory=dict)


class StructuredTherapyDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accepted: StrictBool


class StructuredTherapyReviewResponse(BaseModel):
    status: TherapyReviewStatus
    proposal: TrialTherapyProposal
    review_id: UUID | None = None
    case_revision: int
    current_case_revision: int
    evidence: CaseTherapyEvidence | None = None
    assessment: StructuredTherapyAssessment | None = None


@dataclass(frozen=True)
class _PendingTherapyReview:
    scope: tuple[UUID, UUID, str]
    case_revision: int
    expires_at: float
    graph: TherapyReviewGraph


_THERAPY_REVIEW_TTL = 15 * 60
_MAX_PENDING_THERAPY_REVIEWS = 32


StudyID = Annotated[str, StringConstraints(pattern=r"^NCT[0-9]{8}$")]
_SAVED_TRIAL_PATH = "/cases/{case_id}/searches/{run_id}/studies/{study_id}"


@app.get("/health")
async def health() -> dict[str, Literal["ok"]]:
    """Report that the API is running."""
    return {"status": "ok"}


@app.post(
    "/cases",
    status_code=201,
    responses={status: {"model": ErrorResponse} for status in (422, 503)},
)
def create_case(
    profile: SyntheticCaseRequest, request: Request, response: Response
) -> SyntheticCaseRevision:
    """Create a fictional case and save its first profile revision."""
    engine = request.app.state.search_engine
    if engine is None:
        raise HTTPException(503, "Case storage is not configured")
    try:
        case = create_synthetic_case(
            engine,
            FictionalProfile(condition=profile.condition, age=profile.age),
            therapy_excerpts=profile.therapy_excerpts,
        )
    except SQLAlchemyError as error:
        raise HTTPException(503, "Case storage is unavailable") from error
    response.headers["Location"] = str(
        request.url_for("reopen_case", case_id=case.case_id)
    )
    return case


@app.get(
    "/cases", responses={status: {"model": ErrorResponse} for status in (422, 503)}
)
def list_cases(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[SyntheticCaseRevision]:
    """List a page of fictional cases, most recently edited first."""
    engine = request.app.state.search_engine
    if engine is None:
        raise HTTPException(503, "Case storage is not configured")
    try:
        return list_synthetic_cases(engine, limit=limit, offset=offset)
    except SQLAlchemyError as error:
        raise HTTPException(503, "Case storage is unavailable") from error


@app.get(
    "/cases/{case_id}",
    responses={status: {"model": ErrorResponse} for status in (404, 422, 503)},
)
def reopen_case(case_id: UUID, request: Request) -> SyntheticCaseRevision:
    """Return the latest saved revision of a fictional case."""
    return _load_synthetic_case(case_id, request)


def _load_synthetic_case(case_id: UUID, request: Request) -> SyntheticCaseRevision:
    engine = request.app.state.search_engine
    if engine is None:
        raise HTTPException(503, "Case storage is not configured")
    try:
        case = get_synthetic_case(engine, case_id)
    except SQLAlchemyError as error:
        raise HTTPException(503, "Case storage is unavailable") from error
    if case is None:
        raise HTTPException(404, "Synthetic case not found")
    return case


@app.put(
    "/cases/{case_id}",
    responses={status: {"model": ErrorResponse} for status in (404, 409, 422, 503)},
)
def edit_case(
    case_id: UUID, profile: SyntheticCaseEdit, request: Request
) -> SyntheticCaseRevision:
    """Save a new fictional profile revision. Omit age or pass null to clear it."""
    engine = request.app.state.search_engine
    if engine is None:
        raise HTTPException(503, "Case storage is not configured")
    try:
        case = revise_synthetic_case(
            engine,
            case_id,
            FictionalProfile(condition=profile.condition, age=profile.age),
            expected_revision=profile.expected_revision,
            therapy_excerpts=profile.therapy_excerpts
            if "therapy_excerpts" in profile.model_fields_set
            else None,
        )
    except StaleCaseRevision as error:
        raise HTTPException(409, str(error)) from error
    except SQLAlchemyError as error:
        raise HTTPException(503, "Case storage is unavailable") from error
    if case is None:
        raise HTTPException(404, "Synthetic case not found")
    return case


@app.post(
    "/cases/{case_id}/therapy-assessment",
    response_model=CaseTherapyAssessment,
    responses={status: {"model": ErrorResponse} for status in (404, 422, 502, 503)},
)
def assess_case_therapy(
    case_id: UUID, request: Request
) -> CaseTherapyAssessment | JSONResponse:
    """Assess saved fictional passages against the experimental prior-therapy criterion."""
    case = _load_synthetic_case(case_id, request)
    return _review_case_therapy(case, request)


def _review_case_therapy(
    case: SyntheticCaseRevision, request: Request, *, criterion: str | None = None
) -> CaseTherapyAssessment | JSONResponse:
    passages = [
        TherapyPassage(id=f"passage-{index}", text=text)
        for index, text in enumerate(case.therapy_excerpts, start=1)
    ]
    try:
        review = review_therapy_passages(
            str(case.case_id),
            passages,
            OllamaAssessmentModel(),
            **({"criterion": criterion} if criterion is not None else {}),
        )
    except (AssessmentResponseError, ModelRequestError):
        return _error_response(
            request,
            502,
            "therapy_review_unavailable",
            "Could not review therapy evidence",
        )
    current = _load_synthetic_case(case.case_id, request) if passages else case
    return CaseTherapyAssessment(
        **review.model_dump(),
        case_revision=case.revision,
        current_case_revision=current.revision,
        out_of_date=current.revision != case.revision,
    )


def _saved_trial_eligibility(
    case_id: UUID, run_id: UUID, study_id: str, request: Request
) -> tuple[StudyEligibility, int]:
    run = _load_search_run(run_id, request)
    if run.case is None or run.case.case_id != case_id:
        raise HTTPException(404, "Saved search not found for this case")
    if not any(
        isinstance(study := candidate.get("study"), dict)
        and study.get("canonical_id") == study_id
        for candidate in run.candidates
    ):
        raise HTTPException(404, "Study not found in this saved search")
    try:
        return fetch_study_eligibility(study_id), run.case.revision
    except (OSError, StudyParseError, JSONDecodeError, UnicodeError) as error:
        raise HTTPException(
            502, "ClinicalTrials.gov eligibility text is unavailable"
        ) from error


@app.get(
    _SAVED_TRIAL_PATH + "/eligibility",
    responses={status: {"model": ErrorResponse} for status in (404, 422, 502, 503)},
)
def read_trial_eligibility(
    case_id: UUID, run_id: UUID, study_id: StudyID, request: Request
) -> TrialEligibilityResponse:
    """Read the trial's current registry text and identify selectable excerpts."""
    source, _ = _saved_trial_eligibility(case_id, run_id, study_id, request)
    return TrialEligibilityResponse(
        source=source,
        supported_excerpts=supported_trial_therapy_excerpts(source.eligibility_text),
    )


@app.post(
    _SAVED_TRIAL_PATH + "/therapy-assessment",
    response_model=TrialTherapyAssessment,
    responses={
        status: {"model": ErrorResponse} for status in (404, 409, 422, 502, 503)
    },
)
def assess_trial_therapy(
    case_id: UUID,
    run_id: UUID,
    study_id: StudyID,
    selection: TrialCriterionSelection,
    request: Request,
) -> TrialTherapyAssessment | JSONResponse:
    """Assess one supported published criterion against a saved fictional profile."""
    source, search_revision = _saved_trial_eligibility(
        case_id, run_id, study_id, request
    )
    case = _load_synthetic_case(case_id, request)
    if case.revision != search_revision:
        raise HTTPException(
            409, "The case changed. Search again before assessing this trial."
        )
    if selection.excerpt not in supported_trial_therapy_excerpts(
        source.eligibility_text
    ):
        return _error_response(
            request,
            422,
            "unsupported_trial_criterion",
            "Select a supported verbatim inclusion criterion from the current trial text",
        )
    review = _review_case_therapy(case, request, criterion=selection.excerpt)
    if isinstance(review, JSONResponse):
        return review
    return TrialTherapyAssessment(
        **review.model_dump(),
        run_id=run_id,
        study_id=source.study_id,
        source_url=source.source_url,
        source_retrieved_at=source.retrieved_at,
        last_update_posted=source.last_update_posted,
    )


@app.post(
    _SAVED_TRIAL_PATH + "/structured-therapy-reviews",
    response_model=StructuredTherapyReviewResponse,
    responses={
        status: {"model": ErrorResponse} for status in (404, 409, 422, 502, 503)
    },
)
def propose_structured_therapy_review(
    case_id: UUID,
    run_id: UUID,
    study_id: StudyID,
    request: Request,
    options: StructuredTherapyProposalRequest | None = None,
) -> StructuredTherapyReviewResponse | JSONResponse:
    """Propose a single trial rule for review against the saved case revision."""
    study, search_revision = _saved_trial_eligibility(
        case_id, run_id, study_id, request
    )
    case = _load_synthetic_case(case_id, request)
    if case.revision != search_revision:
        raise HTTPException(
            409, "The case changed. Search again before reviewing this trial."
        )

    review_id = uuid4()
    anchor_dates: dict[str, date] = {}
    if options is not None:
        anchor_dates.update(options.anchor_dates.items())
    graph = build_structured_therapy_workflow(
        study,
        case,
        OllamaAssessmentModel(),
        anchor_dates=anchor_dates,
    )
    config: RunnableConfig = {"configurable": {"thread_id": str(review_id)}}
    try:
        result = graph.invoke({}, config)
    except (AssessmentResponseError, ModelRequestError):
        return _structured_review_unavailable(request)

    current = _load_synthetic_case(case_id, request)
    if current.revision != case.revision:
        raise HTTPException(
            409, "The case changed. Search again before reviewing this trial."
        )

    pending_id = None
    if result["status"] == "awaiting_review":
        pending: dict[UUID, _PendingTherapyReview] = request.app.state.therapy_reviews
        with request.app.state.therapy_review_lock:
            now = monotonic()
            for key in [
                key for key, review in pending.items() if review.expires_at <= now
            ]:
                del pending[key]
            if len(pending) >= _MAX_PENDING_THERAPY_REVIEWS:
                del pending[next(iter(pending))]
            pending[review_id] = _PendingTherapyReview(
                (case_id, run_id, study_id),
                case.revision,
                now + _THERAPY_REVIEW_TTL,
                graph,
            )
        pending_id = review_id

    return StructuredTherapyReviewResponse.model_validate(
        {
            **result,
            "review_id": pending_id,
            "case_revision": case.revision,
            "current_case_revision": current.revision,
        }
    )


@app.post(
    _SAVED_TRIAL_PATH + "/structured-therapy-reviews/{review_id}/decision",
    response_model=StructuredTherapyReviewResponse,
    responses={
        status: {"model": ErrorResponse} for status in (404, 409, 422, 502, 503)
    },
)
def decide_structured_therapy_review(
    case_id: UUID,
    run_id: UUID,
    study_id: StudyID,
    review_id: UUID,
    decision: StructuredTherapyDecision,
    request: Request,
) -> StructuredTherapyReviewResponse | JSONResponse:
    """Consume a pending review and assess the saved revision if approved."""
    pending: dict[UUID, _PendingTherapyReview] = request.app.state.therapy_reviews
    with request.app.state.therapy_review_lock:
        review = pending.get(review_id)
        if review is None or review.scope != (case_id, run_id, study_id):
            raise HTTPException(404, "Pending therapy review not found")
        del pending[review_id]
        if review.expires_at <= monotonic():
            raise HTTPException(404, "Pending therapy review expired")

    case = _load_synthetic_case(case_id, request)
    if case.revision != review.case_revision:
        raise HTTPException(
            409, "The case changed. Search again before reviewing this trial."
        )
    config: RunnableConfig = {"configurable": {"thread_id": str(review_id)}}
    try:
        result = review.graph.invoke(Command(resume=decision.accepted), config)
    except (AssessmentResponseError, ModelRequestError):
        return _structured_review_unavailable(request)
    current = _load_synthetic_case(case_id, request)

    return StructuredTherapyReviewResponse.model_validate(
        {
            **result,
            "case_revision": review.case_revision,
            "current_case_revision": current.revision,
        }
    )


def _structured_review_unavailable(request: Request) -> JSONResponse:
    return _error_response(
        request, 502, "therapy_review_unavailable", "Could not review therapy evidence"
    )


@app.get("/demo/therapy/cases")
def list_therapy_demo_cases() -> list[str]:
    """List the predefined fictional case IDs available for evidence review."""
    return list(SYNTHETIC_THERAPY_CASES)


@app.post(
    "/demo/therapy/cases/{case_id}/review",
    response_model=TherapyReview,
    responses={status: {"model": ErrorResponse} for status in (404, 502)},
)
def review_therapy_demo_case(
    case_id: str, request: Request
) -> TherapyReview | JSONResponse:
    """Review prior-therapy evidence for a predefined fictional case using local Ollama."""
    if case_id not in SYNTHETIC_THERAPY_CASES:
        raise HTTPException(404, "Unknown synthetic therapy case")
    try:
        return review_synthetic_therapy_case(case_id, OllamaAssessmentModel())
    except (AssessmentResponseError, ModelRequestError):
        return _error_response(
            request,
            502,
            "therapy_review_unavailable",
            "Could not review therapy evidence",
        )


@app.post(
    "/search",
    responses={status: {"model": ErrorResponse} for status in (422, 502, 503)},
)
def search(request: SearchRequest, http_request: Request) -> SearchResponse:
    """Find recruiting studies and assess their age bounds for a fictional profile."""
    profile = FictionalProfile(condition=request.condition, age=request.age)
    results = _search_candidates(profile, limit=request.limit)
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


def _search_candidates(
    profile: FictionalProfile, *, limit: int
) -> list[SearchCandidate]:
    try:
        candidates = prescreen_recruiting_studies(
            profile.condition, profile.age, limit=limit
        )
    except (OSError, StudyParseError, JSONDecodeError, UnicodeError) as error:
        raise HTTPException(502, "ClinicalTrials.gov search is unavailable") from error
    return [
        SearchCandidate(study=candidate.study, age_assessment=candidate.age_assessment)
        for candidate in candidates
    ]


@app.post(
    "/cases/{case_id}/search",
    status_code=201,
    response_model=SavedCaseSearchResponse,
    responses={status: {"model": ErrorResponse} for status in (404, 422, 502, 503)},
)
def search_case(
    case_id: UUID, options: CaseSearchRequest, request: Request, response: Response
) -> SavedSearchResponse:
    """Run and save a search for the case revision read at the start of the request."""
    case = _load_synthetic_case(case_id, request)
    candidates = _search_candidates(case.profile, limit=options.limit)
    engine = request.app.state.search_engine
    try:
        run_id = save_search_run(
            engine,
            profile=jsonable_encoder(case.profile),
            result_limit=options.limit,
            candidates=jsonable_encoder(candidates),
            case=case,
        )
    except SQLAlchemyError as error:
        raise HTTPException(503, "Search storage is unavailable") from error
    response.headers["Location"] = str(
        request.url_for("retrieve_search", run_id=run_id)
    )
    return _saved_search_response(_load_search_run(run_id, request))


@app.get(
    "/search/{run_id}",
    responses={status: {"model": ErrorResponse} for status in (404, 422, 503)},
)
def retrieve_search(
    run_id: UUID, request: Request
) -> SavedCaseSearchResponse | SavedSearchResponse:
    """Retrieve a saved search without contacting ClinicalTrials.gov."""
    return _saved_search_response(_load_search_run(run_id, request))


def _load_search_run(run_id: UUID, request: Request) -> SearchRun:
    engine = request.app.state.search_engine
    if engine is None:
        raise HTTPException(503, "Search storage is not configured")
    try:
        run = get_search_run(engine, run_id)
    except SQLAlchemyError as error:
        raise HTTPException(503, "Search storage is unavailable") from error
    if run is None:
        raise HTTPException(404, "Search run not found")
    return run


def _saved_search_response(
    run: SearchRun,
) -> SavedCaseSearchResponse | SavedSearchResponse:
    fields = {
        "run_id": run.id,
        "created_at": run.created_at,
        "result_limit": run.result_limit,
        "profile": run.profile,
        "candidates": run.candidates,
    }
    if run.case is None:
        return SavedSearchResponse.model_validate(fields)
    return SavedCaseSearchResponse.model_validate(
        {
            **fields,
            "case_id": run.case.case_id,
            "case_revision": run.case.revision,
            "current_case_revision": run.case.current_revision,
            "out_of_date": run.case.revision != run.case.current_revision,
        }
    )
