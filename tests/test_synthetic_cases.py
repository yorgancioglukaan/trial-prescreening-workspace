from uuid import uuid4

from sqlalchemy import create_engine, text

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
