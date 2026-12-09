"""Model boundary for the fixed assessment workflow."""

from dataclasses import dataclass
from typing import Protocol


class AssessmentModel(Protocol):
    def complete(self, prompt: str, /) -> str:
        """Return the model's raw response text for one prompt."""
        ...


@dataclass(frozen=True)
class MockAssessmentModel:
    """Return a scripted response for offline tests."""

    response: str

    def complete(self, _prompt: str, /) -> str:
        return self.response
