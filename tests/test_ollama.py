import json
from io import BytesIO
from unittest.mock import Mock

import pytest

from trial_prescreening import ollama
from trial_prescreening.model import AssessmentModel
from trial_prescreening.ollama import (
    OllamaAssessmentModel,
    OllamaEmbeddingModel,
    OllamaError,
)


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


def test_ollama_embeds_a_batch_in_input_order(monkeypatch: pytest.MonkeyPatch) -> None:
    connection = _stub_connection(monkeypatch, b'{"embeddings":[[1,0],[0,1]]}')
    model = OllamaEmbeddingModel(port=12000, timeout=5)

    assert model.embed(["Fictional query", "Fictional passage"]) == [
        [1.0, 0.0],
        [0.0, 1.0],
    ]
    assert isinstance(ollama.HTTPConnection, Mock)
    ollama.HTTPConnection.assert_called_once_with("127.0.0.1", 12000, timeout=5)
    connection.request.assert_called_once()
    assert connection.request.call_args.args == ("POST", "/api/embed")
    assert json.loads(connection.request.call_args.kwargs["body"]) == {
        "model": "embeddinggemma-biomed",
        "input": ["Fictional query", "Fictional passage"],
        "truncate": False,
    }
    connection.close.assert_called_once()


def test_ollama_skips_request_for_empty_embedding_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection_factory = Mock()
    monkeypatch.setattr(ollama, "HTTPConnection", connection_factory)

    assert OllamaEmbeddingModel().embed([]) == []
    connection_factory.assert_not_called()


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (404, b"{}", "HTTP 404"),
        (200, b"invalid JSON", "invalid JSON"),
        (200, b'{"embeddings":[[1]]}', "one embedding per input"),
        (200, b'{"embeddings":[[1],[]]}', "invalid embedding vector"),
        (200, b'{"embeddings":[[1],[0,1]]}', "inconsistent embedding dimensions"),
        (200, b'{"embeddings":[[1],[true]]}', "invalid embedding vector"),
        (200, b'{"embeddings":[[1],[1e999]]}', "invalid embedding vector"),
        (200, b'{"embeddings":[[1],[0]]}', "invalid embedding vector"),
    ],
)
def test_ollama_rejects_invalid_embedding_responses(
    monkeypatch: pytest.MonkeyPatch, status: int, body: bytes, message: str
) -> None:
    _stub_connection(monkeypatch, body, status=status)

    with pytest.raises(OllamaError, match=message):
        OllamaEmbeddingModel().embed(["Query", "Passage"])
