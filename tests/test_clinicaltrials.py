from datetime import UTC, datetime
from email.message import Message
from email.utils import formatdate
from io import BytesIO
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

import pytest

from trial_prescreening import clinicaltrials


def test_fetch_json_recovers_from_transient_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = f"{clinicaltrials.API}/version"
    response_body = BytesIO()
    failures = iter(
        [
            HTTPError(url, 503, "Unavailable", Message(), response_body),
            URLError(TimeoutError()),
        ]
    )
    delays: list[float] = []

    def fake_open(request_url: str, timeout: int) -> BytesIO:
        assert request_url == url
        assert timeout == 30
        failure = next(failures, None)
        if failure is not None:
            raise failure
        return BytesIO(b'{"dataTimestamp": "example"}')

    monkeypatch.setattr(clinicaltrials, "urlopen", fake_open)
    monkeypatch.setattr(clinicaltrials, "sleep", delays.append)

    assert clinicaltrials.fetch_json(url) == {"dataTimestamp": "example"}
    assert delays == [0.5, 1.0]
    assert response_body.closed


@pytest.mark.parametrize(
    ("status", "expected_delays"),
    [(404, []), (502, [0.5, 1.0]), (429, [0.5, 1.0])],
)
def test_fetch_json_propagates_http_error(
    monkeypatch: pytest.MonkeyPatch, status: int, expected_delays: list[float]
) -> None:
    attempts = []
    delays: list[float] = []

    def fake_open(url: str, timeout: int) -> BytesIO:
        attempts.append(timeout)
        raise HTTPError(url, status, "Test error", Message(), None)

    monkeypatch.setattr(clinicaltrials, "urlopen", fake_open)
    monkeypatch.setattr(clinicaltrials, "sleep", delays.append)

    with pytest.raises(HTTPError) as error:
        clinicaltrials.fetch_json(f"{clinicaltrials.API}/version")

    assert error.value.code == status
    assert delays == expected_delays
    assert attempts == [30] * (len(expected_delays) + 1)


@pytest.mark.parametrize(
    ("header", "expected_delay"),
    [("3", 3.0), (formatdate(7, usegmt=True), 7.0), ("invalid", 0.5), ("11", None)],
)
def test_fetch_json_handles_retry_after(
    monkeypatch: pytest.MonkeyPatch, header: str, expected_delay: float | None
) -> None:
    headers = Message()
    headers["Retry-After"] = header
    delays: list[float] = []
    attempts: list[str] = []

    def fake_open(url: str, timeout: int) -> BytesIO:
        attempts.append(url)
        if len(attempts) == 1:
            raise HTTPError(url, 429, "Rate limited", headers, None)
        return BytesIO(b"{}")

    monkeypatch.setattr(clinicaltrials, "urlopen", fake_open)
    monkeypatch.setattr(clinicaltrials, "sleep", delays.append)
    monkeypatch.setattr(clinicaltrials, "time", lambda: 0.0)
    url = f"{clinicaltrials.API}/version"

    if expected_delay is None:
        with pytest.raises(HTTPError) as error:
            clinicaltrials.fetch_json(url)
        assert error.value.code == 429
        assert attempts == [url]
        assert delays == []
    else:
        assert clinicaltrials.fetch_json(url) == {}
        assert attempts == [url, url]
        assert delays == [expected_delay]


from trial_prescreening.clinicaltrials import (
    StudyParseError,
    StudyRecord,
    parse_study_record,
)


def test_study_record_preserves_alias_and_raw_age_units() -> None:
    record = StudyRecord(
        canonical_id="NCT00000001",
        requested_id="NCT00000002",
        source_url="https://clinicaltrials.gov/study/NCT00000001",
        overall_status="RECRUITING",
        minimum_age="216 Months",
        maximum_age="75 Years",
    )

    assert record.canonical_id == "NCT00000001"
    assert record.requested_id == "NCT00000002"
    assert record.minimum_age == "216 Months"
    assert record.maximum_age == "75 Years"


def test_study_record_preserves_absent_upper_bound() -> None:
    record = StudyRecord(
        canonical_id="NCT00000001",
        requested_id="NCT00000001",
        source_url="https://clinicaltrials.gov/study/NCT00000001",
        minimum_age="18 Years",
    )

    assert record.minimum_age == "18 Years"
    assert record.maximum_age is None
    assert record.overall_status is None


def test_condition_search_fetches_one_page(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    retrieved_at = datetime(2026, 12, 9, tzinfo=UTC)

    class FixedClock:
        @staticmethod
        def now(tz: object) -> datetime:
            assert tz is UTC
            return retrieved_at

    def fake_fetch(url: str) -> dict[str, object]:
        calls.append(url)
        request = urlsplit(url)
        assert (request.scheme, request.netloc, request.path) == (
            "https",
            "clinicaltrials.gov",
            "/api/v2/studies",
        )
        assert parse_qs(request.query) == {
            "query.cond": ["breast cancer"],
            "filter.overallStatus": ["RECRUITING"],
            "pageSize": ["1"],
        }
        return {
            "studies": [
                {
                    "protocolSection": {
                        "identificationModule": {"nctId": "NCT00000001"},
                        "eligibilityModule": {"minimumAge": "18 Years"},
                        "statusModule": {"overallStatus": "RECRUITING"},
                    }
                }
            ],
            "nextPageToken": "unused-token",
        }

    monkeypatch.setattr(clinicaltrials, "fetch_json", fake_fetch)
    monkeypatch.setattr(clinicaltrials, "datetime", FixedClock)

    assert clinicaltrials.search_recruiting_studies(" breast cancer ", limit=1) == [
        StudyRecord(
            canonical_id="NCT00000001",
            requested_id="NCT00000001",
            source_url="https://clinicaltrials.gov/study/NCT00000001",
            overall_status="RECRUITING",
            minimum_age="18 Years",
            retrieved_at=retrieved_at,
        )
    ]
    assert len(calls) == 1


def test_condition_search_rejects_blank_input() -> None:
    with pytest.raises(ValueError, match="must not be blank"):
        clinicaltrials.search_recruiting_studies("  ")


def test_parse_study_record_accepts_alias_and_preserves_raw_fields() -> None:
    record = parse_study_record(
        {
            "protocolSection": {
                "identificationModule": {
                    "nctId": "NCT00000001",
                    "nctIdAliases": ["NCT00000002"],
                },
                "eligibilityModule": {"minimumAge": "216 Months"},
                "statusModule": {
                    "overallStatus": "RECRUITING",
                    "lastUpdatePostDateStruct": {"date": "2026-12-01"},
                },
            },
        },
        "NCT00000002",
    )

    assert record == StudyRecord(
        canonical_id="NCT00000001",
        requested_id="NCT00000002",
        source_url="https://clinicaltrials.gov/study/NCT00000002",
        overall_status="RECRUITING",
        minimum_age="216 Months",
        last_update_posted="2026-12-01",
    )


def test_parse_study_record_allows_missing_optional_modules() -> None:
    record = parse_study_record(
        {"protocolSection": {"identificationModule": {"nctId": "NCT00000001"}}},
        "NCT00000001",
    )

    assert record.minimum_age is None
    assert record.maximum_age is None
    assert record.overall_status is None


@pytest.mark.parametrize(
    ("protocol", "error"),
    [
        ([], "protocolSection"),
        ({}, "identificationModule"),
        ({"identificationModule": {"nctId": "invalid"}}, "nctId"),
        (
            {"identificationModule": {"nctId": "NCT00000002"}},
            "wrong study",
        ),
        (
            {
                "identificationModule": {"nctId": "NCT00000001"},
                "eligibilityModule": {"maximumAge": 75},
            },
            "maximumAge",
        ),
    ],
)
def test_parse_study_record_rejects_invalid_response(
    protocol: object, error: str
) -> None:
    with pytest.raises(StudyParseError, match=error):
        parse_study_record({"protocolSection": protocol}, "NCT00000001")
