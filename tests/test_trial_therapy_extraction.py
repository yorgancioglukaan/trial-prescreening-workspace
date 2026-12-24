import json
from datetime import UTC, datetime

import pytest

from trial_prescreening.clinicaltrials import StudyEligibility
from trial_prescreening.model import MockAssessmentModel
from trial_prescreening.therapy_assessment import (
    AssessmentCitationError,
    AssessmentResponseError,
)
from trial_prescreening.trial_therapy_extraction import propose_trial_therapy_criterion

_QUOTE = "Systemic platinum therapy within 2 years before screening."
_ALTERNATIVE = "Prior hormone therapy or prior radiation."
_STUDY = StudyEligibility(
    study_id="NCT00000001",
    source_url="https://example.org/study/NCT00000001",
    retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
    last_update_posted=None,
    eligibility_text=f"Inclusion Criteria:\n- {_ALTERNATIVE}\nExclusion Criteria:\n- {_QUOTE}",
)


def _model(quote: str = _QUOTE) -> MockAssessmentModel:
    return MockAssessmentModel(
        json.dumps(
            {
                "rule": {
                    "target": {
                        "kind": "class",
                        "name": "platinum",
                        "delivery": "systemic",
                    },
                    "exposure": "prohibited",
                    "window": {"amount": 2, "unit": "years", "anchor": "screening"},
                    "quote": quote,
                },
                "review_quote": None,
            }
        )
    )


def test_proposed_rule_attaches_provenance_from_study_snapshot() -> None:
    proposal = propose_trial_therapy_criterion(_STUDY, _model())
    rule = proposal.criterion
    assert rule is not None
    assert rule.exposure == "prohibited"
    assert rule.window is not None and rule.window.anchor == "screening"
    assert rule.source.quote == _QUOTE
    assert rule.source.study_id == _STUDY.study_id
    assert str(rule.source.url) == _STUDY.source_url
    assert rule.source.retrieved_at == _STUDY.retrieved_at
    assert proposal.unresolved_source is None


def test_ambiguous_rule_preserves_quote_for_review() -> None:
    model = MockAssessmentModel(
        json.dumps({"rule": None, "review_quote": _ALTERNATIVE})
    )
    proposal = propose_trial_therapy_criterion(_STUDY, model)
    assert proposal.criterion is None
    assert proposal.unresolved_source is not None
    assert proposal.unresolved_source.quote == _ALTERNATIVE


@pytest.mark.parametrize("response", ["{}", "invalid json"])
def test_malformed_model_response_is_rejected(response: str) -> None:
    with pytest.raises(AssessmentResponseError, match="Invalid trial therapy"):
        propose_trial_therapy_criterion(_STUDY, MockAssessmentModel(response))


@pytest.mark.parametrize(
    "model",
    [
        _model("Platinum therapy within 2 years."),
        MockAssessmentModel('{"rule": null, "review_quote": "Invented alternative."}'),
    ],
)
def test_quotes_must_match_the_eligibility_text_verbatim(
    model: MockAssessmentModel,
) -> None:
    with pytest.raises(AssessmentCitationError, match="absent from eligibility"):
        propose_trial_therapy_criterion(_STUDY, model)
