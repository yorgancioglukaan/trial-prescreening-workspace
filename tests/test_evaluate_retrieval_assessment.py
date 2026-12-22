import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from trial_prescreening import evaluate_retrieval_assessment
from trial_prescreening.evaluate_retrieval_assessment import (
    evaluate_bounded_case,
    evaluate_input,
    score_denial_review_policy,
)
from trial_prescreening.evaluate_therapy_retrieval import RetrievalCase
from trial_prescreening.model import AssessmentModel, MockAssessmentModel
from trial_prescreening.openai_model import OpenAIAssessmentModel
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


def test_bounded_comparison_scores_all_three_modes_against_the_same_labels() -> None:
    support = TherapyPassage(id="support", text="Received cisplatin.")
    plan = TherapyPassage(id="plan", text="Carboplatin is planned.")
    denial = TherapyPassage(id="denial", text="Never received platinum therapy.")
    case = RetrievalCase(
        id="conflict",
        passages=[support, plan, denial],
        expected_support_ids=[support.id],
        expected_denial_ids=[denial.id],
    )
    one_sided = json.dumps({"support_quote": support.text, "denial_quote": None})
    both = json.dumps({"support_quote": support.text, "denial_quote": denial.text})
    model = Mock(spec=AssessmentModel)
    model.complete.side_effect = [one_sided, both, one_sided, both]

    report = evaluate_bounded_case(case, model)

    for mode, ids, calls, matches in (
        ("fixed_two", ["support", "plan"], 1, False),
        ("fixed_three", ["support", "plan", "denial"], 1, True),
        ("bounded", ["support", "plan", "denial"], 2, True),
    ):
        result = report[mode]
        assert isinstance(result, dict)
        assert result["passage_ids"] == ids
        assert result["extraction_calls"] == calls
        assert result["label_matches"] is matches
        assert result["denial_quote_matches"] is matches


def test_bounded_cli_sends_identical_inputs_to_both_providers(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    response = '{"support_quote":null,"denial_quote":null}'
    local = Mock(return_value=response)
    hosted = Mock(return_value=response)
    monkeypatch.setattr(
        evaluate_retrieval_assessment.OllamaAssessmentModel, "complete", local
    )
    monkeypatch.setattr(OpenAIAssessmentModel, "complete", hosted)
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-key")

    evaluate_retrieval_assessment.main(["--bounded"])
    local_report = json.loads(capsys.readouterr().out)
    evaluate_retrieval_assessment.main(
        ["--bounded", "--provider", "openai", "--model", "test-model"]
    )
    hosted_report = json.loads(capsys.readouterr().out)

    assert local_report["provider"] == "ollama"
    assert hosted_report["provider"] == "openai"
    assert hosted_report["extraction_model"] == "test-model"
    assert hosted.call_args_list == local.call_args_list
    assert hosted.call_count == 19


def test_fixed_cli_applies_passage_budget_to_both_rankers(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    complete = Mock(return_value='{"support_quote":null,"denial_quote":null}')
    embed = Mock(side_effect=lambda texts: [[1.0, 0.0] for _ in texts])
    monkeypatch.setattr(
        evaluate_retrieval_assessment.OllamaAssessmentModel, "complete", complete
    )
    monkeypatch.setattr(
        evaluate_retrieval_assessment.OllamaEmbeddingModel, "embed", embed
    )

    evaluate_retrieval_assessment.main(["--k", "3"])

    report = json.loads(capsys.readouterr().out)
    conflict = next(
        case for case in report["cases"] if case["id"] == "conflicting-history"
    )
    assert report["k"] == 3
    assert conflict["keyword"]["passage_ids"] == [
        "outside-summary",
        "new-plan",
        "intake-history",
    ]
    assert len(conflict["embedding"]["passage_ids"]) == 3
    assert len(conflict["full"]["passage_ids"]) == 5


def test_held_out_cli_sends_identical_fixed_inputs_to_openai_and_ollama(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    response = '{"support_quote":null,"denial_quote":null}'
    local = Mock(return_value=response)
    hosted = Mock(return_value=response)
    embed = Mock(side_effect=lambda texts: [[1.0, 0.0] for _ in texts])
    monkeypatch.setattr(
        evaluate_retrieval_assessment.OllamaAssessmentModel, "complete", local
    )
    monkeypatch.setattr(
        evaluate_retrieval_assessment.OllamaEmbeddingModel, "embed", embed
    )
    monkeypatch.setattr(OpenAIAssessmentModel, "complete", hosted)
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-key")
    args = [
        "--fixture",
        str(evaluate_retrieval_assessment.HELD_OUT_FIXTURE),
        "--k",
        "3",
    ]

    evaluate_retrieval_assessment.main(args)
    local_report = json.loads(capsys.readouterr().out)
    evaluate_retrieval_assessment.main(
        [*args, "--provider", "openai", "--model", "test-model"]
    )
    hosted_report = json.loads(capsys.readouterr().out)

    assert local_report["provider"] == "ollama"
    assert hosted_report["provider"] == "openai"
    assert hosted_report["extraction_model"] == "test-model"
    assert hosted.call_args_list == local.call_args_list
    assert hosted.call_count == 24


def test_hosted_fixed_comparison_rejects_custom_fixture() -> None:
    with pytest.raises(SystemExit) as error:
        evaluate_retrieval_assessment.main(
            [
                "--fixture",
                "custom.json",
                "--provider",
                "openai",
                "--model",
                "test-model",
            ]
        )

    assert error.value.code == 2


def test_hosted_prompt_comparison_changes_only_system_instructions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    complete = Mock(return_value='{"support_quote":null,"denial_quote":null}')
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-key")
    monkeypatch.setattr(OpenAIAssessmentModel, "complete", complete)

    evaluate_retrieval_assessment.main(
        [
            "--compare-prompts",
            "--fixture",
            str(evaluate_retrieval_assessment.SCOPE_FIXTURE),
            "--provider",
            "openai",
            "--model",
            "test-model",
        ]
    )

    report = json.loads(capsys.readouterr().out)
    assert len(report["cases"]) == 8
    assert complete.call_count == 16
    for baseline, scoped in zip(
        complete.call_args_list[::2], complete.call_args_list[1::2], strict=True
    ):
        assert baseline.args == scoped.args
        assert baseline.kwargs["response_schema"] == scoped.kwargs["response_schema"]
        assert "require actual administration" not in baseline.kwargs["system"]
        assert "require actual administration" in scoped.kwargs["system"]


@pytest.mark.parametrize(
    ("verified", "expected"),
    [(True, "unknown"), (False, "supported")],
)
def test_denial_verification_keeps_support_and_checks_scope(
    verified: bool, expected: str
) -> None:
    support = TherapyPassage(id="support", text="Received IV cisplatin.")
    denial = TherapyPassage(
        id="denial",
        text=(
            "Never received any systemic platinum therapy."
            if verified
            else "Never received carboplatin during the current course."
        ),
    )
    case = RetrievalCase(
        id="verification",
        passages=[support, denial],
        expected_support_ids=[support.id],
        expected_denial_ids=[denial.id] if verified else [],
    )
    model = Mock(spec=AssessmentModel)
    model.complete.side_effect = [
        json.dumps({"support_quote": support.text, "denial_quote": denial.text}),
        json.dumps({"covers_prior_platinum_history": verified}),
    ]

    report = evaluate_input(case, case.passages, model, verify_denial=True)

    assert report["actual_assessment"] == expected
    assert report["label_matches"] is True
    assert report["proposed_denial_quote"] == denial.text
    assert report["denial_verified"] is verified
    assert report["verification_calls"] == 1
    sent = json.loads(model.complete.call_args.args[0])
    assert sent["profile_excerpts"] == [support.text, denial.text]
    assert sent["denial_quote"] == denial.text


def test_denial_verification_skips_profiles_without_a_proposed_denial() -> None:
    case = RetrievalCase(
        id="unknown", passages=[], expected_support_ids=[], expected_denial_ids=[]
    )
    model = Mock(spec=AssessmentModel)
    model.complete.return_value = '{"support_quote":null,"denial_quote":null}'

    report = evaluate_input(case, case.passages, model, verify_denial=True)

    assert report["actual_assessment"] == "unknown"
    assert report["verification_calls"] == 0
    assert report["denial_verified"] is None
    model.complete.assert_called_once()


def test_invalid_denial_verification_leaves_assessment_unset() -> None:
    denial = TherapyPassage(
        id="denial", text="Never received any systemic platinum therapy."
    )
    case = RetrievalCase(
        id="verification",
        passages=[denial],
        expected_support_ids=[],
        expected_denial_ids=[denial.id],
    )
    model = Mock(spec=AssessmentModel)
    model.complete.side_effect = [
        json.dumps({"support_quote": None, "denial_quote": denial.text}),
        '{"covers_prior_platinum_history":"true"}',
    ]

    report = evaluate_input(case, case.passages, model, verify_denial=True)

    assert report["actual_assessment"] is None
    assert report["denial_verified"] is None
    assert report["verification_calls"] == 1
    assert report["error"] == "Invalid denial verification response"


def test_denial_comparison_uses_one_extraction_for_both_outcomes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    quote = "Never received cisplatin. Other prior drugs are undocumented."
    fixture = tmp_path / "scope.json"
    fixture.write_text(
        json.dumps(
            [
                {
                    "id": "limited-denial",
                    "passages": [{"id": "history", "text": quote}],
                    "expected_support_ids": [],
                    "expected_denial_ids": [],
                }
            ]
        ),
        encoding="utf-8",
    )
    complete = Mock(
        side_effect=[
            json.dumps({"support_quote": None, "denial_quote": quote}),
            '{"covers_prior_platinum_history":false}',
        ]
    )
    monkeypatch.setattr(
        evaluate_retrieval_assessment.OllamaAssessmentModel, "complete", complete
    )

    evaluate_retrieval_assessment.main(
        ["--compare-denial-verification", "--fixture", str(fixture)]
    )

    case = json.loads(capsys.readouterr().out)["cases"][0]
    assert case["baseline"]["actual_assessment"] == "contradicted"
    assert case["verified"]["actual_assessment"] == "unknown"
    assert case["baseline"]["passage_ids"] == case["verified"]["passage_ids"]
    assert case["verified"]["verification_calls"] == 1
    assert complete.call_count == 2


@pytest.mark.parametrize(
    ("assessment", "verdict", "findings", "expected", "review_required"),
    [
        ("supported", False, ["conflicting_profile_evidence"], "unknown", True),
        ("supported", False, ["missing_prior_therapy_details"], "supported", False),
        ("unknown", True, ["conflicting_profile_evidence"], "unknown", False),
        (None, None, ["conflicting_profile_evidence"], None, False),
    ],
)
def test_review_policy_holds_only_rejected_conflicts_that_become_supported(
    assessment: str | None,
    verdict: bool | None,
    findings: list[str],
    expected: str | None,
    review_required: bool,
) -> None:
    baseline: dict[str, object] = {
        "actual_assessment": "unknown",
        "expected_assessment": "unknown",
        "findings": findings,
    }
    verified: dict[str, object] = {
        "actual_assessment": assessment,
        "denial_verified": verdict,
    }

    report = score_denial_review_policy(baseline, verified)

    assert report["actual_assessment"] == expected
    assert report["review_required"] is review_required
    assert report["label_matches"] == (
        expected == "unknown" if expected is not None else None
    )
    assert verified["actual_assessment"] == assessment
