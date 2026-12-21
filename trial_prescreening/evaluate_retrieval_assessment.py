"""Compare prior-therapy assessment using full profiles and retrieved passages."""

import json
from argparse import ArgumentParser
from collections.abc import Sequence
from pathlib import Path

from pydantic import TypeAdapter

from trial_prescreening.evaluate_therapy_retrieval import RetrievalCase
from trial_prescreening.model import AssessmentModel
from trial_prescreening.ollama import (
    DEFAULT_OLLAMA_MODEL,
    OllamaAssessmentModel,
    OllamaEmbeddingModel,
    OllamaError,
)
from trial_prescreening.therapy_assessment import (
    AssessmentResponseError,
    TherapyAssessmentInput,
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
    expected = "unknown"
    if case.expected_support_ids and not case.expected_denial_ids:
        expected = "supported"
    if case.expected_denial_ids and not case.expected_support_ids:
        expected = "contradicted"

    evidence = TherapyAssessmentInput(
        criterion=CRITERION, profile_excerpts=[passage.text for passage in passages]
    )
    report: dict[str, object] = {
        "passage_ids": [passage.id for passage in passages],
        "expected_assessment": expected,
        "actual_assessment": None,
        "label_matches": None,
        "support_quote_matches": None,
        "denial_quote_matches": None,
    }
    try:
        extraction = extract_prior_therapy_evidence(evidence, model)
        result = derive_prior_therapy_assessment(evidence, extraction)
    except (AssessmentResponseError, OllamaError) as error:
        report["error"] = str(error)
        return report

    report.update(
        extraction=extraction.model_dump(mode="json"),
        actual_assessment=result.assessment,
        findings=result.model_dump(mode="json")["findings"],
        label_matches=result.assessment == expected,
        support_quote_matches=_quote_matches(
            extraction.support_quote, case.expected_support_ids, passages
        ),
        denial_quote_matches=_quote_matches(
            extraction.denial_quote, case.expected_denial_ids, passages
        ),
    )
    return report


def main(argv: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fixture",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "tests/fixtures/prior_therapy_retrieval_cases.json",
        help="Path to a JSON file of labeled fictional profiles",
    )
    parser.add_argument("--model", default=DEFAULT_OLLAMA_MODEL)
    args = parser.parse_args(argv)

    fixture: Path = args.fixture
    cases = TypeAdapter(list[RetrievalCase]).validate_json(fixture.read_bytes())
    model = OllamaAssessmentModel(model=args.model)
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
                "extraction_model": model.model,
                "embedding_model": embedder.model,
                "k": PASSAGE_BUDGET,
                "cases": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
