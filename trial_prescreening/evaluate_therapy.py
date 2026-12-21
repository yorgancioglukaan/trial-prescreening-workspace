"""Run the fictional prior-therapy cases against a local model."""

import json
from argparse import ArgumentParser
from collections.abc import Sequence
from datetime import UTC, datetime
from os import getenv
from pathlib import Path
from time import perf_counter
from typing import Literal

from pydantic import BaseModel, TypeAdapter

from trial_prescreening.findings import FindingCode
from trial_prescreening.model import AssessmentModel
from trial_prescreening.ollama import (
    DEFAULT_OLLAMA_MODEL,
    OllamaAssessmentModel,
    OllamaError,
)
from trial_prescreening.openai_model import (
    OpenAIAssessmentModel,
    OpenAIError,
    OpenAIUsage,
)
from trial_prescreening.therapy_assessment import (
    AssessmentCitationError,
    AssessmentConsistencyError,
    AssessmentResponseError,
    TherapyAssessmentInput,
    TherapyAssessmentOutput,
    assess_prior_therapy,
    derive_prior_therapy_assessment,
    extract_prior_therapy_evidence,
)

Workflow = Literal["direct", "extract-then-decide"]
DEFAULT_FIXTURE = (
    Path(__file__).resolve().parents[1] / "tests/fixtures/prior_therapy_cases.json"
)


class EvaluationCase(BaseModel):
    id: str
    input: TherapyAssessmentInput
    expected: TherapyAssessmentOutput


def evaluate_case(
    case: EvaluationCase, model: AssessmentModel, *, workflow: Workflow = "direct"
) -> dict[str, object]:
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
    if workflow == "extract-then-decide":
        conflict = FindingCode.CONFLICTING_PROFILE_EVIDENCE in case.expected.findings
        expected_evidence = {
            "support": conflict or case.expected.assessment == "supported",
            "denial": conflict or case.expected.assessment == "contradicted",
        }
        report.update(expected_evidence=expected_evidence, extraction_matches=None)
    try:
        if workflow == "extract-then-decide":
            extraction = extract_prior_therapy_evidence(case.input, model)
            actual_evidence = {
                "support": extraction.support_quote is not None,
                "denial": extraction.denial_quote is not None,
            }
            report.update(
                extraction=extraction.model_dump(mode="json"),
                extraction_matches=actual_evidence == report["expected_evidence"],
            )
            result = derive_prior_therapy_assessment(case.input, extraction)
        else:
            result = assess_prior_therapy(case.input, model)
    except AssessmentCitationError as error:
        report.update(
            schema_valid=True,
            consistency_valid=True if workflow == "direct" else None,
            citations_valid=False,
            error=str(error),
        )
    except AssessmentConsistencyError as error:
        report.update(schema_valid=True, consistency_valid=False, error=str(error))
    except AssessmentResponseError as error:
        report.update(schema_valid=False, error=str(error))
    except (OllamaError, OpenAIError) as error:
        report.update(error=str(error))
    else:
        report.update(
            actual_assessment=result.assessment,
            label_matches=result.assessment == case.expected.assessment,
            findings_match=set(result.findings) == set(case.expected.findings),
            schema_valid=True,
            consistency_valid=True if workflow == "direct" else None,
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
        default=DEFAULT_FIXTURE,
        help="Path to a JSON file of fictional evaluation cases",
    )
    parser.add_argument("--provider", choices=("ollama", "openai"), default="ollama")
    parser.add_argument(
        "--model",
        help=f"Model ID or Ollama tag (Ollama default: {DEFAULT_OLLAMA_MODEL})",
    )
    parser.add_argument(
        "--workflow", choices=("direct", "extract-then-decide"), default="direct"
    )
    args = parser.parse_args(argv)
    fixture: Path = args.fixture
    model: AssessmentModel
    generation: dict[str, object]
    usage: list[OpenAIUsage] = []
    if args.provider == "openai":
        if args.workflow != "extract-then-decide":
            parser.error("OpenAI requires --workflow extract-then-decide")
        if fixture.resolve() != DEFAULT_FIXTURE:
            parser.error(
                "OpenAI currently uses only the bundled synthetic baseline fixture"
            )
        if not args.model:
            parser.error("OpenAI requires an explicit --model")
        if not getenv("OPENAI_API_KEY"):
            parser.error("Set OPENAI_API_KEY to enable OpenAI extraction")
        openai_model = OpenAIAssessmentModel(model=args.model, on_usage=usage.append)
        model = openai_model
        model_name = openai_model.model
        generation = {
            "max_output_tokens": openai_model.max_output_tokens,
            "store": False,
            "format": "json_schema",
        }
    else:
        ollama_model = OllamaAssessmentModel(model=args.model or DEFAULT_OLLAMA_MODEL)
        model = ollama_model
        model_name = ollama_model.model
        generation = {
            "temperature": ollama_model.temperature,
            "num_predict": ollama_model.num_predict,
            "think": False,
            "format": "json_schema",
        }

    cases = TypeAdapter(list[EvaluationCase]).validate_json(fixture.read_bytes())
    results = []
    for case in cases:
        previous_usage_count = len(usage)
        result = evaluate_case(case, model, workflow=args.workflow)
        if args.provider == "openai":
            result["usage"] = usage[-1] if len(usage) > previous_usage_count else None
        results.append(result)

    report: dict[str, object] = {
        "run_at": datetime.now(UTC).isoformat(),
        "provider": args.provider,
        "model": model_name,
        "workflow": args.workflow,
        "fixture": fixture.name,
        "generation": generation,
        "cases": results,
    }
    if args.provider == "openai":
        report["usage"] = {
            "cases_with_usage": len(usage),
            "input_tokens": sum(item["input_tokens"] for item in usage)
            if usage
            else None,
            "cached_input_tokens": sum(item["cached_input_tokens"] for item in usage)
            if usage
            else None,
            "output_tokens": sum(item["output_tokens"] for item in usage)
            if usage
            else None,
        }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
