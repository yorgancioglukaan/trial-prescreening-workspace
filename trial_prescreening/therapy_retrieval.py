"""Keyword relevance ranking for the fixed prior platinum therapy criterion."""

import re
from collections.abc import Sequence
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

NonBlankText = Annotated[str, StringConstraints(pattern=r"\S")]

_PLATINUM_TERMS = frozenset(
    {"platinum", "carboplatin", "carbo", "cisplatin", "oxaliplatin"}
)
_TREATMENT_TERMS = frozenset({"chemotherapy", "systemic"})
_WORD = re.compile(r"\w+")


class TherapyPassage(BaseModel):
    """A passage with its original text and a stable ID within its profile."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: NonBlankText
    text: NonBlankText


def _keyword_score(passage: TherapyPassage) -> int:
    words = set(_WORD.findall(passage.text.casefold()))
    # A platinum mention outranks a passage with only general treatment terms.
    return 3 * len(words & _PLATINUM_TERMS) + len(words & _TREATMENT_TERMS)


def rank_prior_therapy_passages(
    passages: Sequence[TherapyPassage], *, k: int
) -> list[TherapyPassage]:
    """Return up to k keyword matches, preserving input order for tied scores."""
    if k < 0:
        raise ValueError("k must be nonnegative")

    scored = [(_keyword_score(passage), passage) for passage in passages]
    scored.sort(key=lambda item: item[0], reverse=True)
    return [passage for score, passage in scored if score > 0][:k]
