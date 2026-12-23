from os import getenv

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--live-registry",
        action="store_true",
        default=False,
        help="Run the live ClinicalTrials.gov smoke test",
    )


@pytest.fixture
def database_url() -> str:
    url = getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a migrated test PostgreSQL database")
    return url
