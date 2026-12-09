"""Local Ollama adapter for fictional assessment prompts."""

import json
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException
from typing import Any

DEFAULT_OLLAMA_MODEL = "qwen3:4b"


class OllamaError(RuntimeError):
    """Ollama could not provide a complete generation response."""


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
        try:
            with closing(
                HTTPConnection("127.0.0.1", self.port, timeout=self.timeout)
            ) as connection:
                connection.request(
                    "POST",
                    "/api/generate",
                    body=body,
                    headers={"Content-Type": "application/json"},
                )
                with connection.getresponse() as response:
                    if response.status != 200:
                        raise OllamaError(
                            f"Local Ollama returned HTTP {response.status}"
                        )
                    result = json.load(response)
        except (OSError, HTTPException):
            raise OllamaError(
                "Could not reach local Ollama or complete the request"
            ) from None
        except (json.JSONDecodeError, UnicodeError):
            raise OllamaError("Local Ollama returned invalid JSON") from None

        if not isinstance(result, dict) or result.get("done") is not True:
            raise OllamaError("Local Ollama did not return a completed generation")
        if result.get("done_reason") == "length":
            raise OllamaError("Local Ollama reached the generation token limit")
        generated = result.get("response")
        if not isinstance(generated, str) or not generated.strip():
            raise OllamaError("Local Ollama returned no generated text")
        return generated
