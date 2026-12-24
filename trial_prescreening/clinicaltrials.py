"""Study records from ClinicalTrials.gov."""

import json
import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from time import sleep, time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

API = "https://clinicaltrials.gov/api/v2"
DEFAULT_RESULT_LIMIT = 20
_MAX_RATE_LIMIT_DELAY = 10.0
_STUDY_ID = re.compile(r"NCT[0-9]{8}")


class StudyParseError(ValueError):
    """A registry response cannot be parsed as the requested study."""


@dataclass(frozen=True)
class StudyRecord:
    """Registry identity and structured fields used by the prototype.

    The requested ID may be an alias of the canonical ID. Age bounds retain
    their original registry text. An absent bound is represented by None.
    """

    canonical_id: str
    requested_id: str
    source_url: str
    overall_status: str | None = None
    minimum_age: str | None = None
    maximum_age: str | None = None
    last_update_posted: str | None = None
    retrieved_at: datetime | None = None


@dataclass(frozen=True)
class StudyEligibility:
    study_id: str
    source_url: str
    retrieved_at: datetime
    last_update_posted: str | None
    eligibility_text: str | None


def fetch_study_eligibility(study_id: str) -> StudyEligibility:
    """Fetch the published eligibility text for a canonical study ID."""
    if not _STUDY_ID.fullmatch(study_id):
        raise StudyParseError("Study ID must match NCT followed by eight digits")
    payload = _json_object(fetch_json(f"{API}/studies/{study_id}"), "Study response")
    record = parse_study_record(payload, requested_id=study_id)
    if record.canonical_id != study_id:
        raise StudyParseError("The saved study ID is no longer canonical")
    protocol = _json_object(payload.get("protocolSection"), "protocolSection")
    eligibility = _json_object(
        protocol.get("eligibilityModule", {}), "eligibilityModule"
    )
    return StudyEligibility(
        study_id=study_id,
        source_url=record.source_url,
        retrieved_at=datetime.now(UTC),
        last_update_posted=record.last_update_posted,
        eligibility_text=_optional_text(eligibility, "eligibilityCriteria"),
    )


def _json_object(value: object, field: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise StudyParseError(f"{field} must be a JSON object")
    return value


def _optional_text(fields: dict[str, object], field: str) -> str | None:
    value = fields.get(field)
    if value is not None and not isinstance(value, str):
        raise StudyParseError(f"{field} must be a string when supplied")
    return value


def parse_study_record(payload: object, requested_id: str | None = None) -> StudyRecord:
    """Validate a decoded study response and preserve its structured age text."""
    if requested_id is not None and not _STUDY_ID.fullmatch(requested_id):
        raise StudyParseError(
            "Requested study ID must match NCT followed by eight digits"
        )

    study = _json_object(payload, "Study response")
    protocol = _json_object(study.get("protocolSection"), "protocolSection")
    identity = _json_object(
        protocol.get("identificationModule"), "identificationModule"
    )
    canonical_id = identity.get("nctId")
    if not isinstance(canonical_id, str) or not _STUDY_ID.fullmatch(canonical_id):
        raise StudyParseError("nctId must match NCT followed by eight digits")

    if requested_id is None:
        requested_id = canonical_id
    elif canonical_id != requested_id:
        aliases = identity.get("nctIdAliases")
        if not isinstance(aliases, list) or requested_id not in aliases:
            raise StudyParseError(
                f"Registry returned the wrong study for {requested_id}"
            )

    eligibility = _json_object(
        protocol.get("eligibilityModule", {}), "eligibilityModule"
    )
    status = _json_object(protocol.get("statusModule", {}), "statusModule")
    last_update = _json_object(
        status.get("lastUpdatePostDateStruct", {}), "lastUpdatePostDateStruct"
    )
    return StudyRecord(
        canonical_id=canonical_id,
        requested_id=requested_id,
        source_url=f"https://clinicaltrials.gov/study/{requested_id}",
        overall_status=_optional_text(status, "overallStatus"),
        minimum_age=_optional_text(eligibility, "minimumAge"),
        maximum_age=_optional_text(eligibility, "maximumAge"),
        last_update_posted=_optional_text(last_update, "date"),
    )


def fetch_json(url: str) -> Any:
    """Read registry JSON, retrying transient failures up to twice."""
    for delay in (0.5, 1.0):
        try:
            return _fetch_json_once(url)
        except HTTPError as error:
            if error.code == 429:
                retry_after = _retry_after_seconds(error.headers.get("Retry-After"))
                if retry_after is not None:
                    delay = max(delay, retry_after)
                if delay > _MAX_RATE_LIMIT_DELAY:
                    raise
            elif error.code not in {500, 502, 503, 504}:
                raise
            error.close()
        except URLError as error:
            if not isinstance(error.reason, (TimeoutError, ConnectionError)):
                raise
        except (TimeoutError, ConnectionError):
            pass
        sleep(delay)
    return _fetch_json_once(url)


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    value = value.strip()
    if value.isascii() and value.isdecimal():
        return float(value)
    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        return max(0.0, retry_at.timestamp() - time())
    except (ValueError, OverflowError):
        return None


def _fetch_json_once(url: str) -> Any:
    with urlopen(url, timeout=30) as response:
        return json.load(response)


def search_recruiting_studies(
    condition: str, *, limit: int = DEFAULT_RESULT_LIMIT
) -> list[StudyRecord]:
    """Fetch up to limit recruiting studies in registry order."""
    condition = condition.strip()
    if not condition:
        raise ValueError("Condition search term must not be blank")

    if type(limit) is not int or limit < 1:
        raise ValueError("Result limit must be a positive integer")

    params = {
        "query.cond": condition,
        "filter.overallStatus": "RECRUITING",
        "pageSize": str(min(limit, 100)),
    }
    records: list[StudyRecord] = []
    seen_tokens: set[str] = set()
    while len(records) < limit:
        query = urlencode(params)
        page = _json_object(fetch_json(f"{API}/studies?{query}"), "Search response")
        retrieved_at = datetime.now(UTC)
        studies = page.get("studies", [])
        if not isinstance(studies, list):
            raise StudyParseError("studies must be a JSON array")
        records.extend(
            replace(parse_study_record(study), retrieved_at=retrieved_at)
            for study in studies[: limit - len(records)]
        )
        if len(records) == limit:
            break

        token = _optional_text(page, "nextPageToken")
        if not token:
            break
        if token in seen_tokens:
            raise StudyParseError("Registry repeated a search page token")
        seen_tokens.add(token)
        params["pageToken"] = token
    return records
