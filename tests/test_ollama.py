import json
from io import BytesIO
from unittest.mock import Mock

import pytest

from trial_prescreening import ollama
from trial_prescreening.model import AssessmentModel
from trial_prescreening.ollama import OllamaAssessmentModel, OllamaError


class StubResponse(BytesIO):
    status: int


def _stub_connection(
    monkeypatch: pytest.MonkeyPatch, body: bytes, *, status: int = 200
) -> Mock:
    response = StubResponse(body)
    response.status = status
    connection = Mock()
    connection.getresponse.return_value = response
    monkeypatch.setattr(ollama, "HTTPConnection", Mock(return_value=connection))
    return connection


def test_ollama_requests_a_single_local_json_generation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    generated = '{"assessment":"unknown"}'
    connection = _stub_connection(
        monkeypatch, json.dumps({"done": True, "response": generated}).encode()
    )
    model: AssessmentModel = OllamaAssessmentModel()

    schema = {"type": "object"}
    assert (
        model.complete(
            "Fictional evidence", system="Assess the evidence.", response_schema=schema
        )
        == generated
    )

    connection.request.assert_called_once()
    assert connection.request.call_args.args == ("POST", "/api/generate")
    assert json.loads(connection.request.call_args.kwargs["body"]) == {
        "model": "qwen3:4b",
        "prompt": "Fictional evidence",
        "system": "Assess the evidence.",
        "stream": False,
        "format": schema,
        "think": False,
        "options": {"temperature": 0, "num_predict": 512},
    }
    connection.close.assert_called_once()


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (404, b'{"error":"model not found"}', "HTTP 404"),
        (200, b"invalid JSON", "invalid JSON"),
        (200, b'{"done":false}', "completed generation"),
        (200, b'{"done":true,"done_reason":"length"}', "token limit"),
        (200, b'{"done":true,"response":""}', "no generated text"),
    ],
)
def test_ollama_reports_failed_generation(
    monkeypatch: pytest.MonkeyPatch, status: int, body: bytes, message: str
) -> None:
    _stub_connection(monkeypatch, body, status=status)

    with pytest.raises(OllamaError, match=message):
        OllamaAssessmentModel().complete("Assess fictional evidence.")
