import pytest

from trial_prescreening.model import AssessmentModel, MockAssessmentModel


@pytest.mark.parametrize(
    "response", ['{"assessment": "unknown"}', "malformed response"]
)
def test_mock_model_returns_scripted_text_verbatim(response: str) -> None:
    model: AssessmentModel = MockAssessmentModel(response)

    assert model.complete("Assess the supplied fictional evidence.") == response
