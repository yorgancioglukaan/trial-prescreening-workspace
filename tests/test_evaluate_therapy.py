import json
from pathlib import Path

import pytest

from trial_prescreening.evaluate_therapy import EvaluationCase, evaluate_case
from trial_prescreening.model import MockAssessmentModel


@pytest.mark.parametrize(
    ("assessment", "quote", "expected_metrics"),
    [
        ("supported", None, (True, True, True, True)),
        ("contradicted", None, (False, True, True, True)),
        ("unknown", None, (None, True, False, None)),
        ("supported", "Invented evidence.", (None, True, True, False)),
        ("invalid-label", None, (None, False, None, None)),
    ],
)
def test_evaluation_reports_validation_stages_and_label_agreement(
    assessment: str,
    quote: str | None,
    expected_metrics: tuple[bool | None, bool, bool | None, bool | None],
) -> None:
    fixture = Path(__file__).parent / "fixtures" / "prior_therapy_cases.json"
    case = EvaluationCase.model_validate(json.loads(fixture.read_bytes())[0])
    response = case.expected.model_dump(mode="json")
    response["assessment"] = assessment
    if quote is not None:
        response["profile_quotes"] = [quote]

    report = evaluate_case(case, MockAssessmentModel(json.dumps(response)))

    assert (
        report["label_matches"],
        report["schema_valid"],
        report["consistency_valid"],
        report["citations_valid"],
    ) == expected_metrics
