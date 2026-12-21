import json
from unittest.mock import Mock

from trial_prescreening.bounded_therapy import assess_with_bounded_retrieval
from trial_prescreening.findings import FindingCode
from trial_prescreening.model import AssessmentModel
from trial_prescreening.therapy_retrieval import TherapyPassage

CRITERION = "The participant must have previously received platinum-containing systemic therapy."
SUPPORT = TherapyPassage(id="support", text="Received IV cisplatin.")
DENIAL = TherapyPassage(id="denial", text="Never received platinum therapy.")
PLAN = TherapyPassage(id="plan", text="Carboplatin is planned for next month.")


def test_follow_up_can_find_conflict_after_one_sided_extraction() -> None:
    model = Mock(spec=AssessmentModel)
    model.complete.side_effect = [
        json.dumps({"support_quote": SUPPORT.text, "denial_quote": None}),
        json.dumps({"support_quote": SUPPORT.text, "denial_quote": DENIAL.text}),
    ]

    result = assess_with_bounded_retrieval(CRITERION, [SUPPORT, PLAN, DENIAL], model)

    assert result["passage_ids"] == ["support", "plan", "denial"]
    assert result["extraction_calls"] == 2
    excerpts = [
        json.loads(call.args[0])["profile_excerpts"]
        for call in model.complete.call_args_list
    ]
    assert excerpts == [
        [SUPPORT.text, PLAN.text],
        [SUPPORT.text, PLAN.text, DENIAL.text],
    ]
    assert result["assessment"].assessment == "unknown"
    assert result["assessment"].findings == [FindingCode.CONFLICTING_PROFILE_EVIDENCE]


def test_conflict_in_initial_passages_finishes_without_follow_up() -> None:
    model = Mock(spec=AssessmentModel)
    model.complete.return_value = json.dumps(
        {"support_quote": SUPPORT.text, "denial_quote": DENIAL.text}
    )

    result = assess_with_bounded_retrieval(CRITERION, [SUPPORT, DENIAL, PLAN], model)

    assert result["passage_ids"] == ["support", "denial"]
    assert result["extraction_calls"] == 1
    assert result["assessment"].assessment == "unknown"
    model.complete.assert_called_once()
