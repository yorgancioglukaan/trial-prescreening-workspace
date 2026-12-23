from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from trial_prescreening import clinicaltrials
from trial_prescreening.api import app
from trial_prescreening.prescreening import FictionalProfile
from trial_prescreening.synthetic_cases import create_synthetic_case, get_synthetic_case


def test_synthetic_case_round_trip_in_postgresql(database_url: str) -> None:
    engine = create_engine(database_url)
    try:
        created = create_synthetic_case(
            engine, FictionalProfile(condition=" breast cancer ", age=None)
        )
        try:
            assert created.revision == 1
            assert created.created_at.utcoffset() is not None
            assert created.profile == FictionalProfile(
                condition="breast cancer", age=None
            )
            assert get_synthetic_case(engine, created.case_id) == created
            assert get_synthetic_case(engine, uuid4()) is None
        finally:
            with engine.begin() as connection:
                connection.execute(
                    text("DELETE FROM synthetic_cases WHERE id = :case_id"),
                    {"case_id": created.case_id},
                )
        assert get_synthetic_case(engine, created.case_id) is None
    finally:
        engine.dispose()


def test_create_and_reopen_case_through_api(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    engine = create_engine(database_url)
    try:
        with TestClient(app) as client:
            created = client.post("/cases", json={"condition": " breast cancer "})
            assert created.status_code == 201
            case = created.json()
            case_id = case["case_id"]
            try:
                assert case["revision"] == 1
                assert case["profile"] == {"condition": "breast cancer", "age": None}
                assert created.headers["Location"].endswith(f"/cases/{case_id}")
                reopened = client.get(created.headers["Location"])
                assert reopened.status_code == 200
                assert reopened.json() == case
                assert client.get(f"/cases/{uuid4()}").status_code == 404
            finally:
                with engine.begin() as connection:
                    connection.execute(
                        text("DELETE FROM synthetic_cases WHERE id = :case_id"),
                        {"case_id": case_id},
                    )
    finally:
        engine.dispose()


def test_case_api_validates_input_and_requires_storage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(app) as client:
        assert client.post("/cases", json={"condition": " "}).status_code == 422
        assert (
            client.post(
                "/cases", json={"condition": "breast cancer", "age": 2**31}
            ).status_code
            == 422
        )
        assert client.get("/cases/invalid-id").status_code == 422
        assert (
            client.post("/cases", json={"condition": "breast cancer"}).status_code
            == 503
        )
        assert client.get(f"/cases/{uuid4()}").status_code == 503
        assert client.get("/cases").status_code == 503
        assert client.get("/cases?limit=0").status_code == 422
        assert client.get("/cases?offset=-1").status_code == 422


def test_edit_appends_revision_and_rejects_stale_edit(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    engine = create_engine(database_url)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/cases", json={"condition": "breast cancer", "age": 45}
            )
            assert response.status_code == 201
            case_id = response.json()["case_id"]
            path = f"/cases/{case_id}"
            replacement = {
                "condition": "breast cancer",
                "age": None,
                "expected_revision": 1,
            }
            try:
                edited = client.put(path, json=replacement)
                assert edited.status_code == 200
                assert edited.json()["revision"] == 2
                assert edited.json()["profile"]["age"] is None
                assert (
                    client.put(f"/cases/{uuid4()}", json=replacement).status_code == 404
                )
                stale = client.put(path, json={**replacement, "age": 60})
                assert stale.status_code == 409
                assert stale.json()["code"] == "stale_case_revision"
                assert client.get(path).json() == edited.json()
                listing = client.get("/cases")
                assert listing.status_code == 200
                assert [
                    item for item in listing.json() if item["case_id"] == case_id
                ] == [edited.json()]
                first = client.get("/cases?limit=1&offset=0")
                second = client.get("/cases?limit=1&offset=1")
                assert first.json() == [edited.json()]
                assert all(item["case_id"] != case_id for item in second.json())
                with engine.connect() as connection:
                    history = connection.execute(
                        text(
                            "SELECT revision, age FROM synthetic_case_revisions "
                            "WHERE case_id = :case_id ORDER BY revision"
                        ),
                        {"case_id": case_id},
                    ).all()
                assert history == [(1, 45), (2, None)]
            finally:
                with engine.begin() as connection:
                    connection.execute(
                        text("DELETE FROM synthetic_cases WHERE id = :case_id"),
                        {"case_id": case_id},
                    )
    finally:
        engine.dispose()


def test_case_search_stays_linked_to_the_profile_it_used(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    fetch = Mock(
        return_value={
            "studies": [
                {
                    "protocolSection": {
                        "identificationModule": {"nctId": "NCT00000001"},
                        "statusModule": {"overallStatus": "RECRUITING"},
                        "eligibilityModule": {
                            "minimumAge": "18 Years",
                            "maximumAge": "65 Years",
                        },
                    }
                }
            ]
        }
    )
    monkeypatch.setattr(clinicaltrials, "fetch_json", fetch)
    engine = create_engine(database_url)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/cases", json={"condition": "breast cancer", "age": 45}
            )
            assert response.status_code == 201
            case_id = response.json()["case_id"]
            path = f"/cases/{case_id}"
            try:
                created = client.post(f"{path}/search", json={"limit": 1})
                assert created.status_code == 201
                run = created.json()
                assert run["case_id"] == case_id
                assert run["case_revision"] == run["current_case_revision"] == 1
                assert run["out_of_date"] is False
                assert (
                    run["candidates"][0]["age_assessment"]["assessment"] == "supported"
                )

                edited = client.put(
                    path,
                    json={
                        "condition": "breast cancer",
                        "age": 72,
                        "expected_revision": 1,
                    },
                )
                assert edited.status_code == 200
                old = client.get(created.headers["Location"])
                assert old.status_code == 200
                assert old.json() == {
                    **run,
                    "current_case_revision": 2,
                    "out_of_date": True,
                }
                fetch.assert_called_once()

                updated = client.post(f"{path}/search", json={"limit": 1})
                assert updated.status_code == 201
                assert updated.json()["case_revision"] == 2
                assert updated.json()["out_of_date"] is False
                assert (
                    updated.json()["candidates"][0]["age_assessment"]["assessment"]
                    == "contradicted"
                )
            finally:
                with engine.begin() as connection:
                    connection.execute(
                        text("DELETE FROM synthetic_cases WHERE id = :id"),
                        {"id": case_id},
                    )
    finally:
        engine.dispose()
