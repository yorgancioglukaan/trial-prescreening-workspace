"""Run the fictional prior-therapy cases against a local model."""

import json
from argparse import ArgumentParser
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from pydantic import BaseModel, TypeAdapter

from trial_prescreening.model import AssessmentModel
from trial_prescreening.ollama import (
    DEFAULT_OLLAMA_MODEL,
    OllamaAssessmentModel,
    OllamaError,
)
from trial_prescreening.therapy_assessment import (
    AssessmentCitationError,
    AssessmentConsistencyError,
    AssessmentResponseError,
    TherapyAssessmentInput,
    TherapyAssessmentOutput,
    assess_prior_therapy,
)


class EvaluationCase(BaseModel):
    id: str
    input: TherapyAssessmentInput
    expected: TherapyAssessmentOutput


def evaluate_case(case: EvaluationCase, model: AssessmentModel) -> dict[str, object]:
    started = perf_counter()
    report: dict[str, object] = {
        "id": case.id,
        "expected_assessment": case.expected.assessment,
        "actual_assessment": None,
        "label_matches": None,
        "schema_valid": None,
        "consistency_valid": None,
        "citations_valid": None,
    }
    try:
        result = assess_prior_therapy(case.input, model)
    except AssessmentCitationError as error:
        report.update(
            schema_valid=True,
            consistency_valid=True,
            citations_valid=False,
            error=str(error),
        )
    except AssessmentConsistencyError as error:
        report.update(schema_valid=True, consistency_valid=False, error=str(error))
    except AssessmentResponseError as error:
        report.update(schema_valid=False, error=str(error))
    except OllamaError as error:
        report.update(error=str(error))
    else:
        report.update(
            actual_assessment=result.assessment,
            label_matches=result.assessment == case.expected.assessment,
            schema_valid=True,
            consistency_valid=True,
            citations_valid=True,
            output=result.model_dump(mode="json"),
        )
    report["elapsed_seconds"] = round(perf_counter() - started, 3)
    return report


def main(argv: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fixture",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "tests/fixtures/prior_therapy_cases.json",
        help="Path to a JSON file of fictional evaluation cases",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_OLLAMA_MODEL,
        help=f"Installed Ollama model tag (default: {DEFAULT_OLLAMA_MODEL})",
    )
    args = parser.parse_args(argv)
    fixture: Path = args.fixture
    cases = TypeAdapter(list[EvaluationCase]).validate_json(fixture.read_bytes())
    model = OllamaAssessmentModel(model=args.model)
    report = {
        "run_at": datetime.now(UTC).isoformat(),
        "model": model.model,
        "fixture": fixture.name,
        "generation": {
            "temperature": model.temperature,
            "num_predict": model.num_predict,
            "think": False,
            "format": "json_schema",
        },
        "cases": [evaluate_case(case, model) for case in cases],
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
