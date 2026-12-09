import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--live-registry",
        action="store_true",
        default=False,
        help="Run the live ClinicalTrials.gov smoke test",
    )
