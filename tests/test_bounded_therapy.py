import json
from unittest.mock import Mock

from trial_prescreening.bounded_therapy import assess_with_bounded_retrieval
from trial_prescreening.findings import FindingCode
from trial_prescreening.model import AssessmentModel, ModelRequestError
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
    assert result["assessment"] is not None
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
    assert result["assessment"] is not None
    assert result["assessment"].assessment == "unknown"
    model.complete.assert_called_once()


def test_no_unseen_passage_finishes_after_one_extraction() -> None:
    model = Mock(spec=AssessmentModel)
    model.complete.return_value = json.dumps(
        {"support_quote": SUPPORT.text, "denial_quote": None}
    )

    result = assess_with_bounded_retrieval(CRITERION, [SUPPORT, PLAN, SUPPORT], model)

    assert result["passage_ids"] == ["support", "plan"]
    assert result["extraction_calls"] == 1
    assert result["assessment"] is not None
    assert result["assessment"].assessment == "supported"
    model.complete.assert_called_once()


def test_follow_up_budget_stops_even_when_more_evidence_is_available() -> None:
    model = Mock(spec=AssessmentModel)
    model.complete.return_value = '{"support_quote":null,"denial_quote":null}'
    unrelated = TherapyPassage(id="unrelated", text="The next visit is scheduled.")
    result = assess_with_bounded_retrieval(
        CRITERION, [PLAN, SUPPORT, unrelated, DENIAL], model
    )

    assert result["passage_ids"] == ["plan", "support", "unrelated"]
    assert result["extraction_calls"] == model.complete.call_count == 2
    assert result["assessment"] is not None
    assert result["assessment"].assessment == "unknown"


def test_empty_profile_returns_unknown_without_a_model_call() -> None:
    model = Mock(spec=AssessmentModel)

    result = assess_with_bounded_retrieval(CRITERION, [], model)

    assert result["assessment"] is not None
    assert result["assessment"].assessment == "unknown"
    assert result["extraction_calls"] == 0
    assert result["error"] is None
    model.complete.assert_not_called()


def test_first_extraction_failure_stops_without_a_follow_up() -> None:
    model = Mock(spec=AssessmentModel)
    model.complete.side_effect = ModelRequestError("Provider unavailable")

    result = assess_with_bounded_retrieval(CRITERION, [SUPPORT, PLAN, DENIAL], model)

    assert result["passage_ids"] == ["support", "plan"]
    assert result["extraction_calls"] == 1
    assert result["assessment"] is None
    assert result["error"] == "Provider unavailable"
    model.complete.assert_called_once()


def test_bad_follow_up_citation_cannot_fall_back_to_first_assessment() -> None:
    model = Mock(spec=AssessmentModel)
    model.complete.side_effect = [
        json.dumps({"support_quote": SUPPORT.text, "denial_quote": None}),
        json.dumps({"support_quote": SUPPORT.text, "denial_quote": "Invented denial."}),
    ]

    result = assess_with_bounded_retrieval(CRITERION, [SUPPORT, PLAN, DENIAL], model)

    assert result["passage_ids"] == ["support", "plan", "denial"]
    assert result["extraction_calls"] == 2
    assert result["extraction"] is None
    assert result["assessment"] is None
    assert result["error"] == "Profile quote does not match a supplied excerpt"
