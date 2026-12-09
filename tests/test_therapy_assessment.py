import json
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from trial_prescreening.therapy_assessment import (
    TherapyAssessmentInput,
    TherapyAssessmentOutput,
)


class TherapyCase(BaseModel):
    id: str
    input: TherapyAssessmentInput
    expected: TherapyAssessmentOutput


_FIXTURE = Path(__file__).parent / "fixtures" / "prior_therapy_cases.json"


@pytest.mark.parametrize(
    "case",
    [
        TherapyCase.model_validate(case)
        for case in json.loads(_FIXTURE.read_text(encoding="utf-8"))
    ],
    ids=lambda case: case.id,
)
def test_therapy_case_keeps_labels_separate_and_cites_supplied_text(
    case: TherapyCase,
) -> None:
    assert set(case.input.model_dump()) == {"criterion", "profile_excerpts"}
    assert case.expected.criterion_quote in case.input.criterion
    for quote in case.expected.profile_quotes:
        assert any(quote in excerpt for excerpt in case.input.profile_excerpts)
    assert (case.expected.information_to_check is not None) == (
        case.expected.assessment == "unknown"
    )


def test_therapy_input_rejects_expected_label() -> None:
    with pytest.raises(ValidationError, match="extra_forbidden"):
        TherapyAssessmentInput.model_validate(
            {
                "criterion": "Prior platinum-containing systemic therapy is required.",
                "profile_excerpts": [],
                "expected": "unknown",
            }
        )
