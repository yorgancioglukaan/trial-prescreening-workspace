"""Model boundary for the fixed assessment workflow."""

from dataclasses import dataclass
from typing import Any, Protocol


class ModelRequestError(RuntimeError):
    """A provider could not complete a model request."""


class AssessmentModel(Protocol):
    def complete(
        self,
        prompt: str,
        /,
        *,
        system: str | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> str:
        """Return the model's raw response text for one prompt."""
        ...


@dataclass(frozen=True)
class MockAssessmentModel:
    """Return a scripted response for offline tests."""

    response: str

    def complete(
        self,
        _prompt: str,
        /,
        *,
        system: str | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> str:
        return self.response
