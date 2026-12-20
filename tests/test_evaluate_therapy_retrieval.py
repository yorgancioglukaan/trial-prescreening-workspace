import json
from unittest.mock import Mock

import pytest

from trial_prescreening.evaluate_therapy_retrieval import (
    RetrievalCase,
    evaluate_case,
    main,
)
from trial_prescreening.ollama import OllamaEmbeddingModel
from trial_prescreening.therapy_retrieval import TherapyPassage


@pytest.mark.parametrize(("k", "denial_found"), [(1, False), (2, True)])
def test_evaluation_reports_partial_and_complete_conflict_retrieval(
    k: int, denial_found: bool
) -> None:
    case = RetrievalCase(
        id="conflict",
        passages=[
            TherapyPassage(id="support", text="Received cisplatin."),
            TherapyPassage(id="denial", text="Never received carboplatin."),
        ],
        expected_support_ids=["support"],
        expected_denial_ids=["denial"],
    )

    report = evaluate_case(case, k=k)

    assert report["support"] == {"found": 1, "expected": 1, "recall": 1.0}
    assert report["denial"] == {
        "found": int(denial_found),
        "expected": 1,
        "recall": float(denial_found),
    }
    assert report["both_sides_found"] is denial_found


def test_evaluation_shows_distractors_when_no_evidence_is_labeled() -> None:
    passage = TherapyPassage(id="plan", text="Carboplatin is planned for next month.")
    case = RetrievalCase(
        id="planned",
        passages=[passage],
        expected_support_ids=[],
        expected_denial_ids=[],
    )

    report = evaluate_case(case, k=2)

    assert report["retrieved"] == [{"id": passage.id, "text": passage.text}]
    assert (
        report["support"]
        == report["denial"]
        == {
            "found": 0,
            "expected": 0,
            "recall": None,
        }
    )
    assert report["both_sides_found"] is None


def test_cli_reports_fixture_totals(capsys: pytest.CaptureFixture[str]) -> None:
    main(["--k", "0"])

    report = json.loads(capsys.readouterr().out)
    assert report["retriever"] == "keyword"
    assert report["k"] == 0
    assert report["support"] == {"found": 0, "expected": 3, "recall": 0.0}
    assert report["denial"] == {"found": 0, "expected": 2, "recall": 0.0}
    assert report["conflicts"] == {"both_sides_found": 0, "total": 1}


def test_cli_uses_embedding_ranking_in_the_same_report(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    embed = Mock(return_value=[[1.0, 0.0], *[[0.0, 1.0]] * 3, [1.0, 0.0], [0.0, 1.0]])
    monkeypatch.setattr(OllamaEmbeddingModel, "embed", embed)

    main(["--retriever", "embedding", "--k", "1"])

    report = json.loads(capsys.readouterr().out)
    assert report["retriever"] == "embedding"
    assert report["model"] == "embeddinggemma-biomed"
    assert report["k"] == 1
    conflict = next(
        case for case in report["cases"] if case["id"] == "conflicting-history"
    )
    assert [passage["id"] for passage in conflict["retrieved"]] == ["intake-history"]
    assert conflict["denial"]["recall"] == 1.0
    assert conflict["support"]["recall"] == 0.0
    assert conflict["both_sides_found"] is False
    assert embed.call_count == len(report["cases"])
