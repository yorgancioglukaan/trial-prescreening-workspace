import json
from pathlib import Path
from typing import TypedDict

import pytest

from trial_prescreening.age_assessment import AgeOutcome, assess_age


class AgeCase(TypedDict):
    id: str
    age: int | None
    minimum: str | None
    maximum: str | None
    assessment: AgeOutcome
    findings: list[str]


def _load_cases() -> list[AgeCase]:
    path = Path(__file__).resolve().parents[1] / "m0-fixtures.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    return (
        manifest["synthetic_development_cases"] + manifest["synthetic_held_out_cases"]
    )


@pytest.mark.parametrize("case", _load_cases(), ids=lambda case: case["id"])
def test_age_assessment_matches_fixture(case: AgeCase) -> None:
    result = assess_age(case["age"], case["minimum"], case["maximum"])

    assert result.assessment == case["assessment"]
    assert [finding.value for finding in result.findings] == case["findings"]
    assert json.loads(json.dumps(result.findings)) == case["findings"]


def test_age_assessment_rejects_underage_profile() -> None:
    with pytest.raises(ValueError, match="at least 18"):
        assess_age(17, "18 Years", "75 Years")
