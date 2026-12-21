import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from trial_prescreening import evaluate_therapy
from trial_prescreening.evaluate_therapy import EvaluationCase, evaluate_case
from trial_prescreening.model import MockAssessmentModel
from trial_prescreening.ollama import OllamaAssessmentModel


@pytest.mark.parametrize(
    ("args", "expected_model"),
    [([], "qwen3:4b"), (["--model", "alternate:4b"], "alternate:4b")],
)
def test_evaluation_selects_and_reports_ollama_model(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    args: list[str],
    expected_model: str,
) -> None:
    adapter = Mock(wraps=OllamaAssessmentModel)
    monkeypatch.setattr(evaluate_therapy, "OllamaAssessmentModel", adapter)
    monkeypatch.setattr(OllamaAssessmentModel, "complete", Mock(return_value="{}"))

    evaluate_therapy.main(args)

    adapter.assert_called_once_with(model=expected_model)
    report = json.loads(capsys.readouterr().out)
    assert report["model"] == expected_model
    assert report["generation"] == {
        "temperature": 0.0,
        "num_predict": 512,
        "think": False,
        "format": "json_schema",
    }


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


def test_extraction_evaluation_reports_evidence_before_derived_label() -> None:
    fixture = Path(__file__).parent / "fixtures" / "prior_therapy_cases.json"
    case = EvaluationCase.model_validate(json.loads(fixture.read_bytes())[0])
    quote = case.input.profile_excerpts[0]
    model = MockAssessmentModel(
        json.dumps({"support_quote": quote, "denial_quote": None})
    )

    report = evaluate_case(case, model, workflow="extract-then-decide")

    assert report["expected_evidence"] == {"support": True, "denial": False}
    assert report["extraction"] == {"support_quote": quote, "denial_quote": None}
    assert report["extraction_matches"] is True
    assert report["label_matches"] is True
    assert report["findings_match"] is True
    assert report["consistency_valid"] is None


def test_openai_evaluates_the_same_synthetic_passages_as_ollama(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    response = '{"support_quote":null,"denial_quote":null}'
    ollama_complete = Mock(return_value=response)
    openai_complete = Mock(return_value=response)
    monkeypatch.setattr(OllamaAssessmentModel, "complete", ollama_complete)
    monkeypatch.setattr(
        evaluate_therapy.OpenAIAssessmentModel, "complete", openai_complete
    )
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-key")

    workflow = ["--workflow", "extract-then-decide"]
    evaluate_therapy.main(workflow)
    ollama_report = json.loads(capsys.readouterr().out)
    evaluate_therapy.main([*workflow, "--provider", "openai", "--model", "test-model"])
    openai_report = json.loads(capsys.readouterr().out)

    assert openai_report["provider"] == "openai"
    assert openai_report["model"] == "test-model"
    assert openai_report["generation"]["store"] is False
    assert [case["id"] for case in openai_report["cases"]] == [
        case["id"] for case in ollama_report["cases"]
    ]
    assert openai_complete.call_args_list == ollama_complete.call_args_list
    assert openai_complete.call_count == 5
    assert all(case["usage"] is None for case in openai_report["cases"])
    assert openai_report["usage"]["cases_with_usage"] == 0
    assert openai_report["usage"]["input_tokens"] is None


def test_openai_evaluation_aggregates_usage_even_when_output_is_invalid(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fake_model(*, model: str, on_usage: object) -> Mock:
        assert model == "test-model"
        assert callable(on_usage)

        def complete(*args: object, **kwargs: object) -> str:
            on_usage(
                {"input_tokens": 120, "cached_input_tokens": 20, "output_tokens": 18}
            )
            return "{}"

        return Mock(model=model, max_output_tokens=512, complete=complete)

    monkeypatch.setenv("OPENAI_API_KEY", "dummy-key")
    monkeypatch.setattr(evaluate_therapy, "OpenAIAssessmentModel", fake_model)
    evaluate_therapy.main(
        [
            "--provider",
            "openai",
            "--model",
            "test-model",
            "--workflow",
            "extract-then-decide",
        ]
    )

    report = json.loads(capsys.readouterr().out)
    assert report["cases"][0]["schema_valid"] is False
    assert report["cases"][0]["usage"]["output_tokens"] == 18
    assert report["usage"] == {
        "cases_with_usage": 5,
        "input_tokens": 600,
        "cached_input_tokens": 100,
        "output_tokens": 90,
    }


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--workflow", "direct"], "requires --workflow extract-then-decide"),
        (["--fixture", "custom.json"], "only the bundled synthetic baseline fixture"),
        ([], "requires an explicit --model"),
        (["--model", "test-model"], "Set OPENAI_API_KEY"),
    ],
)
def test_openai_rejects_ineligible_runs_before_contacting_provider(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    options: list[str],
    message: str,
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    adapter = Mock()
    monkeypatch.setattr(evaluate_therapy, "OpenAIAssessmentModel", adapter)

    with pytest.raises(SystemExit) as error:
        evaluate_therapy.main(
            ["--provider", "openai", "--workflow", "extract-then-decide", *options]
        )

    assert error.value.code == 2
    assert message in capsys.readouterr().err
    adapter.assert_not_called()
