import json
from unittest.mock import Mock, mock_open

import pytest

from trial_prescreening import openai_model
from trial_prescreening.model import AssessmentModel
from trial_prescreening.openai_model import OpenAIAssessmentModel, OpenAIError
from trial_prescreening.therapy_assessment import (
    TherapyAssessmentInput,
    TherapyEvidenceExtraction,
    extract_prior_therapy_evidence,
)


def _stub(
    monkeypatch: pytest.MonkeyPatch, body: dict[str, object], *, status: int = 200
) -> Mock:
    response = mock_open(read_data=json.dumps(body)).return_value
    response.status = status
    connection = Mock()
    connection.getresponse.return_value = response
    monkeypatch.setattr(openai_model, "HTTPSConnection", Mock(return_value=connection))
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    return connection


def test_openai_sends_the_existing_extraction_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    quote = "Never received IV carboplatin."
    connection = _stub(
        monkeypatch,
        {
            "status": "completed",
            "usage": {
                "input_tokens": 120,
                "input_tokens_details": {"cached_tokens": 20},
                "output_tokens": 18,
            },
            "output": [
                {"type": "reasoning"},
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": json.dumps(
                                {"support_quote": None, "denial_quote": quote}
                            ),
                        }
                    ],
                },
            ],
        },
    )
    usage = Mock()
    model: AssessmentModel = OpenAIAssessmentModel(model="test-model", on_usage=usage)
    evidence = TherapyAssessmentInput(
        criterion="Prior platinum-containing systemic therapy", profile_excerpts=[quote]
    )

    assert extract_prior_therapy_evidence(evidence, model).denial_quote == quote
    usage.assert_called_once_with(
        {"input_tokens": 120, "cached_input_tokens": 20, "output_tokens": 18}
    )
    connection.request.assert_called_once()
    assert connection.request.call_args.args == ("POST", "/v1/responses")
    kwargs = connection.request.call_args.kwargs
    assert kwargs["headers"]["Authorization"] == "Bearer test-key"
    body = json.loads(kwargs["body"])
    assert body["model"] == "test-model"
    assert body["store"] is False
    assert body["max_output_tokens"] == 512
    assert body["input"] == evidence.model_dump_json()
    assert body["instructions"]
    assert body["text"]["format"] == {
        "type": "json_schema",
        "name": "therapy_evidence",
        "strict": True,
        "schema": TherapyEvidenceExtraction.model_json_schema(),
    }


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (429, {"error": "sensitive details"}, "HTTP 429"),
        (
            429,
            {"error": {"code": "insufficient_quota", "message": "sensitive details"}},
            "HTTP 429.*insufficient_quota",
        ),
        (
            429,
            {"error": {"code": "rate_limit_exceeded"}},
            "HTTP 429.*rate_limit_exceeded",
        ),
        (429, {"error": {"code": "sensitive details"}}, "HTTP 429$"),
        (200, {"status": "incomplete"}, "completed response"),
        (200, {"status": "completed", "output": []}, "no output text"),
        (
            200,
            {
                "status": "completed",
                "output": [{"type": "message", "content": [{"type": "refusal"}]}],
            },
            "refused",
        ),
    ],
)
def test_openai_reports_unusable_responses(
    monkeypatch: pytest.MonkeyPatch, status: int, body: dict[str, object], message: str
) -> None:
    _stub(monkeypatch, body, status=status)

    with pytest.raises(OpenAIError, match=message) as error:
        OpenAIAssessmentModel(model="test-model").complete(
            "Fictional profile", response_schema={"type": "object"}
        )
    assert "sensitive details" not in str(error.value)
    assert "test-key" not in str(error.value)
    assert "Fictional profile" not in str(error.value)


def test_openai_requires_explicit_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    connection = Mock()
    monkeypatch.setattr(openai_model, "HTTPSConnection", connection)

    with pytest.raises(OpenAIError, match="OPENAI_API_KEY"):
        OpenAIAssessmentModel(model="test-model").complete(
            "Fictional profile", response_schema={"type": "object"}
        )
    connection.assert_not_called()
