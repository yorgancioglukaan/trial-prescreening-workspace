import json

from trial_prescreening.evaluate_retrieval_assessment import evaluate_input
from trial_prescreening.evaluate_therapy_retrieval import RetrievalCase
from trial_prescreening.model import MockAssessmentModel
from trial_prescreening.therapy_retrieval import TherapyPassage


def test_filtered_input_is_scored_against_full_profile_conflict() -> None:
    support = TherapyPassage(id="support", text="Received IV cisplatin.")
    denial = TherapyPassage(id="denial", text="Never received platinum therapy.")
    case = RetrievalCase(
        id="conflict",
        passages=[support, denial],
        expected_support_ids=[support.id],
        expected_denial_ids=[denial.id],
    )
    full = MockAssessmentModel(
        json.dumps({"support_quote": support.text, "denial_quote": denial.text})
    )
    filtered = MockAssessmentModel(
        json.dumps({"support_quote": support.text, "denial_quote": None})
    )

    full_report = evaluate_input(case, case.passages, full)
    assert full_report["actual_assessment"] == "unknown"
    assert full_report["findings"] == ["conflicting_profile_evidence"]
    assert full_report["label_matches"] is True
    assert full_report["support_quote_matches"] is True
    assert full_report["denial_quote_matches"] is True

    filtered_report = evaluate_input(case, [support], filtered)
    assert filtered_report["passage_ids"] == ["support"]
    assert filtered_report["expected_assessment"] == "unknown"
    assert filtered_report["actual_assessment"] == "supported"
    assert filtered_report["label_matches"] is False
    assert filtered_report["support_quote_matches"] is True
    assert filtered_report["denial_quote_matches"] is False


def test_verbatim_distractor_does_not_count_as_correct_evidence() -> None:
    planned = TherapyPassage(id="plan", text="Carboplatin is planned for next month.")
    case = RetrievalCase(
        id="planned",
        passages=[planned],
        expected_support_ids=[],
        expected_denial_ids=[],
    )
    model = MockAssessmentModel(
        json.dumps({"support_quote": planned.text, "denial_quote": None})
    )

    report = evaluate_input(case, case.passages, model)

    assert report["support_quote_matches"] is False
    assert report["denial_quote_matches"] is True
    assert report["label_matches"] is False
