"""Compare prior-therapy assessment using full profiles and retrieved passages."""

import json
from argparse import ArgumentParser
from collections.abc import Sequence
from os import getenv
from pathlib import Path
from time import perf_counter

from pydantic import TypeAdapter

from trial_prescreening.evaluate_therapy_retrieval import RetrievalCase
from trial_prescreening.model import AssessmentModel, ModelRequestError
from trial_prescreening.ollama import (
    DEFAULT_OLLAMA_MODEL,
    OllamaAssessmentModel,
    OllamaEmbeddingModel,
)
from trial_prescreening.openai_model import OpenAIAssessmentModel
from trial_prescreening.therapy_assessment import (
    AssessmentResponseError,
    TherapyAssessmentInput,
    TherapyAssessmentOutput,
    TherapyEvidenceExtraction,
    derive_prior_therapy_assessment,
    extract_prior_therapy_evidence,
)
from trial_prescreening.therapy_retrieval import (
    TherapyPassage,
    rank_prior_therapy_passages,
    rank_prior_therapy_passages_by_embedding,
)

CRITERION = "The participant must have previously received platinum-containing systemic therapy."
PASSAGE_BUDGET = 2
DEFAULT_FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "tests/fixtures/prior_therapy_retrieval_cases.json"
)


def _quote_matches(
    quote: str | None, expected_ids: list[str], passages: Sequence[TherapyPassage]
) -> bool:
    if quote is None:
        return not expected_ids
    return any(p.id in expected_ids and quote in p.text for p in passages)


def evaluate_input(
    case: RetrievalCase, passages: Sequence[TherapyPassage], model: AssessmentModel
) -> dict[str, object]:
    """Score the assessment against the labels for the full profile."""
    started = perf_counter()
    evidence = TherapyAssessmentInput(
        criterion=CRITERION, profile_excerpts=[passage.text for passage in passages]
    )
    extraction = None
    assessment = None
    error = None
    try:
        extraction = extract_prior_therapy_evidence(evidence, model)
        assessment = derive_prior_therapy_assessment(evidence, extraction)
    except (AssessmentResponseError, ModelRequestError) as failure:
        error = str(failure)

    report = _score_input(case, passages, extraction, assessment, error)
    report.update(
        extraction_calls=1, elapsed_seconds=round(perf_counter() - started, 3)
    )
    return report


def _score_input(
    case: RetrievalCase,
    passages: Sequence[TherapyPassage],
    extraction: TherapyEvidenceExtraction | None,
    assessment: TherapyAssessmentOutput | None,
    error: str | None,
) -> dict[str, object]:
    expected = "unknown"
    if case.expected_support_ids and not case.expected_denial_ids:
        expected = "supported"
    if case.expected_denial_ids and not case.expected_support_ids:
        expected = "contradicted"

    report: dict[str, object] = {
        "passage_ids": [passage.id for passage in passages],
        "expected_assessment": expected,
        "actual_assessment": None,
        "label_matches": None,
        "support_quote_matches": None,
        "denial_quote_matches": None,
    }
    if error is not None:
        report["error"] = error
    if extraction is None or assessment is None:
        return report

    report.update(
        extraction=extraction.model_dump(mode="json"),
        actual_assessment=assessment.assessment,
        findings=assessment.model_dump(mode="json")["findings"],
        label_matches=assessment.assessment == expected,
        support_quote_matches=_quote_matches(
            extraction.support_quote, case.expected_support_ids, passages
        ),
        denial_quote_matches=_quote_matches(
            extraction.denial_quote, case.expected_denial_ids, passages
        ),
    )
    return report


def evaluate_bounded_case(
    case: RetrievalCase, model: AssessmentModel
) -> dict[str, object]:
    """Compare the workflows using the same keyword-ranked passages."""
    from trial_prescreening.bounded_therapy import assess_with_bounded_retrieval

    ranked = rank_prior_therapy_passages(case.passages, k=3)
    fixed_two = evaluate_input(case, ranked[:2], model)
    fixed_three = evaluate_input(case, ranked, model)

    started = perf_counter()
    bounded = assess_with_bounded_retrieval(CRITERION, ranked, model)
    elapsed = round(perf_counter() - started, 3)
    by_id = {passage.id: passage for passage in ranked}
    selected = [by_id[passage_id] for passage_id in bounded["passage_ids"]]
    report = _score_input(
        case, selected, bounded["extraction"], bounded["assessment"], bounded["error"]
    )
    report.update(extraction_calls=bounded["extraction_calls"], elapsed_seconds=elapsed)
    return {
        "id": case.id,
        "fixed_two": fixed_two,
        "fixed_three": fixed_three,
        "bounded": report,
    }


def main(argv: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fixture",
        type=Path,
        default=DEFAULT_FIXTURE,
        help="Path to a JSON file of labeled fictional profiles",
    )
    parser.add_argument("--provider", choices=("ollama", "openai"), default="ollama")
    parser.add_argument(
        "--model", help=f"Model ID or Ollama tag (default: {DEFAULT_OLLAMA_MODEL})"
    )
    parser.add_argument(
        "--bounded",
        action="store_true",
        help="Compare bounded and fixed keyword retrieval workflows",
    )
    args = parser.parse_args(argv)

    fixture: Path = args.fixture
    model: AssessmentModel
    if args.provider == "openai":
        if not args.bounded:
            parser.error("OpenAI requires --bounded")
        if fixture.resolve() != DEFAULT_FIXTURE:
            parser.error("OpenAI requires the bundled synthetic retrieval fixture")
        if not args.model:
            parser.error("OpenAI requires an explicit --model")
        if not getenv("OPENAI_API_KEY"):
            parser.error("Set OPENAI_API_KEY to enable OpenAI extraction")
        model = OpenAIAssessmentModel(model=args.model)
    else:
        model = OllamaAssessmentModel(model=args.model or DEFAULT_OLLAMA_MODEL)
    model_name = args.model or DEFAULT_OLLAMA_MODEL
    cases = TypeAdapter(list[RetrievalCase]).validate_json(fixture.read_bytes())
    if args.bounded:
        print(
            json.dumps(
                {
                    "fixture": fixture.name,
                    "provider": args.provider,
                    "extraction_model": model_name,
                    "retriever": "keyword",
                    "cases": [evaluate_bounded_case(case, model) for case in cases],
                },
                indent=2,
            )
        )
        return

    embedder = OllamaEmbeddingModel()
    results = []
    for case in cases:
        keyword = rank_prior_therapy_passages(case.passages, k=PASSAGE_BUDGET)
        embedding = rank_prior_therapy_passages_by_embedding(
            case.passages, embedder, k=PASSAGE_BUDGET
        )
        results.append(
            {
                "id": case.id,
                "full": evaluate_input(case, case.passages, model),
                "keyword": evaluate_input(case, keyword, model),
                "embedding": evaluate_input(case, embedding, model),
            }
        )
    print(
        json.dumps(
            {
                "fixture": fixture.name,
                "extraction_model": model_name,
                "embedding_model": embedder.model,
                "k": PASSAGE_BUDGET,
                "cases": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
