"""Evaluate retrieval against labeled passages from fictional profiles."""

import json
from argparse import ArgumentParser
from collections.abc import Sequence
from pathlib import Path
from typing import TypedDict

from pydantic import BaseModel, ConfigDict, TypeAdapter

from trial_prescreening.ollama import OllamaEmbeddingModel
from trial_prescreening.therapy_retrieval import (
    NonBlankText,
    TherapyPassage,
    rank_prior_therapy_passages,
    rank_prior_therapy_passages_by_embedding,
)


class RetrievalCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: NonBlankText
    passages: list[TherapyPassage]
    expected_support_ids: list[NonBlankText]
    expected_denial_ids: list[NonBlankText]


class Recall(TypedDict):
    found: int
    expected: int
    recall: float | None


class CaseReport(TypedDict):
    id: str
    retrieved: list[dict[str, str]]
    expected_support_ids: list[str]
    expected_denial_ids: list[str]
    support: Recall
    denial: Recall
    both_sides_found: bool | None


def _recall(found: int, expected: int) -> Recall:
    return {
        "found": found,
        "expected": expected,
        "recall": found / expected if expected else None,
    }


def evaluate_case(
    case: RetrievalCase, *, k: int, embedding_model: OllamaEmbeddingModel | None = None
) -> CaseReport:
    if embedding_model is None:
        retrieved = rank_prior_therapy_passages(case.passages, k=k)
    else:
        retrieved = rank_prior_therapy_passages_by_embedding(
            case.passages, embedding_model, k=k
        )
    retrieved_ids = {passage.id for passage in retrieved}
    support_found = len(retrieved_ids.intersection(case.expected_support_ids))
    denial_found = len(retrieved_ids.intersection(case.expected_denial_ids))

    both_sides_found = None
    if case.expected_support_ids and case.expected_denial_ids:
        both_sides_found = support_found > 0 and denial_found > 0

    return {
        "id": case.id,
        "retrieved": [
            {"id": passage.id, "text": passage.text} for passage in retrieved
        ],
        "expected_support_ids": case.expected_support_ids,
        "expected_denial_ids": case.expected_denial_ids,
        "support": _recall(support_found, len(case.expected_support_ids)),
        "denial": _recall(denial_found, len(case.expected_denial_ids)),
        "both_sides_found": both_sides_found,
    }


def main(argv: Sequence[str] | None = None) -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fixture",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "tests/fixtures/prior_therapy_retrieval_cases.json",
        help="Path to a JSON file of labeled fictional profiles",
    )
    parser.add_argument("--k", type=int, default=2, help="Passage budget (default: 2)")
    parser.add_argument(
        "--retriever", choices=("keyword", "embedding"), default="keyword"
    )
    args = parser.parse_args(argv)
    if args.k < 0:
        parser.error("--k must be nonnegative")

    fixture: Path = args.fixture
    cases = TypeAdapter(list[RetrievalCase]).validate_json(fixture.read_bytes())
    embedding_model = OllamaEmbeddingModel() if args.retriever == "embedding" else None
    results = [
        evaluate_case(case, k=args.k, embedding_model=embedding_model) for case in cases
    ]
    report = {
        "fixture": fixture.name,
        "retriever": args.retriever,
        **({"model": embedding_model.model} if embedding_model is not None else {}),
        "k": args.k,
        "support": _recall(
            sum(result["support"]["found"] for result in results),
            sum(result["support"]["expected"] for result in results),
        ),
        "denial": _recall(
            sum(result["denial"]["found"] for result in results),
            sum(result["denial"]["expected"] for result in results),
        ),
        "conflicts": {
            "both_sides_found": sum(
                result["both_sides_found"] is True for result in results
            ),
            "total": sum(result["both_sides_found"] is not None for result in results),
        },
        "cases": results,
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
