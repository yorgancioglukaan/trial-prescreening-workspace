"""Passage relevance ranking for the fixed prior platinum therapy criterion."""

import re
from collections.abc import Sequence
from math import hypot, sumprod
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from trial_prescreening.ollama import OllamaEmbeddingModel

NonBlankText = Annotated[str, StringConstraints(pattern=r"\S")]

_PLATINUM_TERMS = frozenset(
    {"platinum", "carboplatin", "carbo", "cisplatin", "oxaliplatin"}
)
_TREATMENT_TERMS = frozenset({"chemotherapy", "systemic"})
_WORD = re.compile(r"\w+")
_EMBEDDING_QUERY = (
    "task: search result | query: History of prior platinum-containing systemic therapy"
)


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


def _unit_vector(vector: list[float]) -> list[float]:
    norm = hypot(*vector)
    return [value / norm for value in vector]


def rank_prior_therapy_passages_by_embedding(
    passages: Sequence[TherapyPassage], model: OllamaEmbeddingModel, *, k: int
) -> list[TherapyPassage]:
    """Return up to k passages by cosine similarity, with ties in input order."""
    if k < 0:
        raise ValueError("k must be nonnegative")
    if k == 0 or not passages:
        return []

    inputs = [_EMBEDDING_QUERY, *(f"title: none | text: {p.text}" for p in passages)]
    query, *vectors = model.embed(inputs)
    unit_query = _unit_vector(query)
    scored = [
        (sumprod(unit_query, _unit_vector(vector)), passage)
        for passage, vector in zip(passages, vectors, strict=True)
    ]
    scored.sort(key=lambda item: item[0], reverse=True)
    return [passage for _, passage in scored[:k]]
