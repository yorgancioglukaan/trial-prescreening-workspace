"""Read-only synthetic demo for the limited Azure deployment."""

from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from math import ceil
from time import monotonic

from azure.core.exceptions import AzureError
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from trial_prescreening.age_assessment import AgeAssessment, assess_age
from trial_prescreening.demo_daily_limit import (
    DailyQuotaUnavailable,
    configured_daily_limiter,
)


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

_REQUEST_LIMIT = 60
_WINDOW_SECONDS = 60
_request_times: deque[float] = deque()


@app.middleware("http")
async def limit_demo_requests(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    daily_limiter = configured_daily_limiter()
    if daily_limiter is None and request.url.path == "/health":
        return await call_next(request)

    # There is no await between reading and updating the shared window.
    now = monotonic()
    while _request_times and now - _request_times[0] >= _WINDOW_SECONDS:
        _request_times.popleft()
    if len(_request_times) >= _REQUEST_LIMIT:
        retry_after = ceil(_WINDOW_SECONDS - (now - _request_times[0]))
        return JSONResponse(
            {"detail": "Demo request limit exceeded"},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )
    _request_times.append(now)
    if daily_limiter is not None:
        try:
            daily_retry_after = await run_in_threadpool(daily_limiter.reserve)
        except (AzureError, DailyQuotaUnavailable, ValueError):
            return JSONResponse({"detail": "Demo quota unavailable"}, status_code=503)
        if daily_retry_after is not None:
            return JSONResponse(
                {"detail": "Demo daily request limit exceeded"},
                status_code=429,
                headers={"Retry-After": str(daily_retry_after)},
            )
    return await call_next(request)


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
