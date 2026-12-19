import pytest

from trial_prescreening.therapy_retrieval import (
    TherapyPassage,
    rank_prior_therapy_passages,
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
