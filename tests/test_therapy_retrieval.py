from unittest.mock import Mock

import pytest

from trial_prescreening.ollama import OllamaEmbeddingModel
from trial_prescreening.therapy_retrieval import (
    TherapyPassage,
    rank_prior_therapy_passages,
    rank_prior_therapy_passages_by_embedding,
)


def test_keyword_ranking_preserves_text_and_prioritizes_platinum_terms() -> None:
    general = TherapyPassage(
        id="general", text="Earlier systemic chemotherapy was documented."
    )
    platinum = TherapyPassage(
        id="platinum", text="  Completed four cycles of IV CARBO/pem.  "
    )
    unrelated = TherapyPassage(
        id="unrelated", text="Discussed carbohydrates at the nutrition visit."
    )

    assert rank_prior_therapy_passages([general, unrelated, platinum], k=1) == [
        platinum
    ]
    assert rank_prior_therapy_passages([general, unrelated, platinum], k=5) == [
        platinum,
        general,
    ]
    assert platinum.text == "  Completed four cycles of IV CARBO/pem.  "


@pytest.mark.parametrize("denial_first", [True, False])
def test_conflicting_passages_are_both_relevant_and_ties_keep_profile_order(
    denial_first: bool,
) -> None:
    denial = TherapyPassage(id="denial", text="Never received IV carboplatin.")
    support = TherapyPassage(id="support", text="Received IV cisplatin.")
    passages = [denial, support] if denial_first else [support, denial]

    assert rank_prior_therapy_passages(passages, k=2) == passages
    assert rank_prior_therapy_passages(passages, k=1) == passages[:1]


def test_zero_budget_or_no_keyword_matches_returns_no_passages() -> None:
    match = TherapyPassage(id="match", text="Received carboplatin.")
    unrelated = TherapyPassage(id="unrelated", text="Requested an afternoon visit.")

    assert rank_prior_therapy_passages([match], k=0) == []
    assert rank_prior_therapy_passages([unrelated], k=1) == []
    assert rank_prior_therapy_passages([], k=1) == []


def test_negative_budget_is_rejected() -> None:
    with pytest.raises(ValueError, match="k must be nonnegative"):
        rank_prior_therapy_passages([], k=-1)


def test_embedding_ranking_uses_cosine_and_keeps_tied_passages_in_order() -> None:
    distractor = TherapyPassage(id="visit", text="Scheduled a follow-up visit.")
    denial = TherapyPassage(id="denial", text="  Never received IV carboplatin.  ")
    support = TherapyPassage(id="support", text="Received IV cisplatin.")
    model = Mock(spec=OllamaEmbeddingModel)
    model.embed.return_value = [[1, 0], [10, 10], [1, 0], [4, 0]]

    ranked = rank_prior_therapy_passages_by_embedding(
        [distractor, denial, support], model, k=2
    )

    assert ranked == [denial, support]
    assert ranked[0].text == "  Never received IV carboplatin.  "
    model.embed.assert_called_once_with(
        [
            "task: search result | query: History of prior platinum-containing systemic therapy",
            *(f"title: none | text: {p.text}" for p in [distractor, denial, support]),
        ]
    )


def test_embedding_ranking_skips_requests_when_no_passages_can_be_returned() -> None:
    model = Mock(spec=OllamaEmbeddingModel)
    passage = TherapyPassage(id="support", text="Received IV cisplatin.")

    assert rank_prior_therapy_passages_by_embedding([passage], model, k=0) == []
    assert rank_prior_therapy_passages_by_embedding([], model, k=2) == []
    with pytest.raises(ValueError, match="k must be nonnegative"):
        rank_prior_therapy_passages_by_embedding([passage], model, k=-1)
    model.embed.assert_not_called()
