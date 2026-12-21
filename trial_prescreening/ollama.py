"""Local Ollama adapters for generation and embeddings."""

import json
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException
from math import isfinite
from typing import Any

from trial_prescreening.model import ModelRequestError

DEFAULT_OLLAMA_MODEL = "qwen3:4b"
DEFAULT_OLLAMA_EMBEDDING_MODEL = "embeddinggemma-biomed"


class OllamaError(ModelRequestError):
    """Ollama could not provide a valid response."""


def _post_json(path: str, body: str, *, port: int, timeout: float) -> object:
    try:
        with closing(HTTPConnection("127.0.0.1", port, timeout=timeout)) as connection:
            connection.request(
                "POST", path, body=body, headers={"Content-Type": "application/json"}
            )
            with connection.getresponse() as response:
                if response.status != 200:
                    raise OllamaError(f"Local Ollama returned HTTP {response.status}")
                return json.load(response)
    except (OSError, HTTPException):
        raise OllamaError(
            "Could not reach local Ollama or complete the request"
        ) from None
    except ValueError:
        raise OllamaError("Local Ollama returned invalid JSON") from None


@dataclass(frozen=True)
class OllamaAssessmentModel:
    model: str = DEFAULT_OLLAMA_MODEL
    port: int = 11434
    timeout: float = 120.0
    temperature: float = 0.0
    num_predict: int = 512

    def complete(
        self,
        prompt: str,
        /,
        *,
        system: str | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> str:
        """Request one JSON generation from the loopback Ollama server."""
        body = json.dumps(
            {
                "model": self.model,
                "prompt": prompt,
                **({"system": system} if system is not None else {}),
                "stream": False,
                "format": response_schema if response_schema is not None else "json",
                "think": False,
                "options": {
                    "temperature": self.temperature,
                    "num_predict": self.num_predict,
                },
            }
        )
        result = _post_json("/api/generate", body, port=self.port, timeout=self.timeout)

        if not isinstance(result, dict) or result.get("done") is not True:
            raise OllamaError("Local Ollama did not return a completed generation")
        if result.get("done_reason") == "length":
            raise OllamaError("Local Ollama reached the generation token limit")
        generated = result.get("response")
        if not isinstance(generated, str) or not generated.strip():
            raise OllamaError("Local Ollama returned no generated text")
        return generated


@dataclass(frozen=True)
class OllamaEmbeddingModel:
    model: str = DEFAULT_OLLAMA_EMBEDDING_MODEL
    port: int = 11434
    timeout: float = 120.0

    def embed(self, texts: Sequence[str], /) -> list[list[float]]:
        """Return one vector per input text, in input order."""
        inputs = list(texts)
        if not inputs:
            return []

        body = json.dumps({"model": self.model, "input": inputs, "truncate": False})
        result = _post_json("/api/embed", body, port=self.port, timeout=self.timeout)
        vectors = result.get("embeddings") if isinstance(result, dict) else None
        if not isinstance(vectors, list) or len(vectors) != len(inputs):
            raise OllamaError("Local Ollama did not return one embedding per input")

        embeddings: list[list[float]] = []
        for vector in vectors:
            if not isinstance(vector, list) or not vector:
                raise OllamaError("Local Ollama returned an invalid embedding vector")
            if embeddings and len(vector) != len(embeddings[0]):
                raise OllamaError(
                    "Local Ollama returned inconsistent embedding dimensions"
                )
            if any(type(value) not in (int, float) for value in vector):
                raise OllamaError("Local Ollama returned an invalid embedding vector")
            try:
                embedding = [float(value) for value in vector]
            except OverflowError:
                raise OllamaError(
                    "Local Ollama returned an invalid embedding vector"
                ) from None
            if not all(map(isfinite, embedding)) or not any(embedding):
                raise OllamaError("Local Ollama returned an invalid embedding vector")
            embeddings.append(embedding)
        return embeddings
