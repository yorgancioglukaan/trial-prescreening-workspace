"""Opt-in OpenAI Responses adapter for structured synthetic evaluations."""

import json
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPException, HTTPSConnection
from os import getenv
from typing import Any


class OpenAIError(RuntimeError):
    """OpenAI did not provide a usable structured response."""


@dataclass(frozen=True)
class OpenAIAssessmentModel:
    model: str
    timeout: float = 60.0
    max_output_tokens: int = 512

    def complete(
        self,
        prompt: str,
        /,
        *,
        system: str | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> str:
        """Make one structured Responses API request."""
        if response_schema is None:
            raise OpenAIError("OpenAI extraction requires a response schema")
        api_key = getenv("OPENAI_API_KEY")
        if not api_key:
            raise OpenAIError("Set OPENAI_API_KEY to enable OpenAI extraction")

        body = json.dumps(
            {
                "model": self.model,
                "input": prompt,
                **({"instructions": system} if system is not None else {}),
                "store": False,
                "max_output_tokens": self.max_output_tokens,
                "text": {
                    "format": {
                        "type": "json_schema",
                        "name": "therapy_evidence",
                        "strict": True,
                        "schema": response_schema,
                    }
                },
            }
        )
        try:
            with closing(
                HTTPSConnection("api.openai.com", timeout=self.timeout)
            ) as conn:
                conn.request(
                    "POST",
                    "/v1/responses",
                    body=body,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                )
                with conn.getresponse() as response:
                    if response.status != 200:
                        raise OpenAIError(f"OpenAI returned HTTP {response.status}")
                    result = json.load(response)
        except (OSError, HTTPException):
            raise OpenAIError("Could not complete the OpenAI request") from None
        except ValueError:
            raise OpenAIError("OpenAI returned invalid JSON") from None

        if not isinstance(result, dict) or result.get("status") != "completed":
            raise OpenAIError("OpenAI did not return a completed response")
        output = result.get("output")
        if not isinstance(output, list):
            raise OpenAIError("OpenAI did not return output")
        texts: list[str] = []
        for item in output:
            if not isinstance(item, dict) or item.get("type") != "message":
                continue
            content = item.get("content")
            if not isinstance(content, list):
                raise OpenAIError("OpenAI returned malformed message content")
            for part in content:
                if not isinstance(part, dict):
                    raise OpenAIError("OpenAI returned malformed message content")
                if part.get("type") == "refusal":
                    raise OpenAIError("OpenAI refused the extraction request")
                if part.get("type") == "output_text" and isinstance(
                    part.get("text"), str
                ):
                    texts.append(part["text"])

        generated = "".join(texts)
        if not generated.strip():
            raise OpenAIError("OpenAI returned no output text")
        return generated
