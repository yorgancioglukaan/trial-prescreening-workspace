from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, TypeAdapter

NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Passage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: NonEmptyText
    text: NonEmptyText


class RetrievalCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: NonEmptyText
    passages: list[Passage]
    expected_support_ids: list[NonEmptyText]
    expected_denial_ids: list[NonEmptyText]


def test_retrieval_fixtures_have_valid_passage_labels() -> None:
    fixture = Path(__file__).parent / "fixtures" / "prior_therapy_retrieval_cases.json"
    cases = TypeAdapter(list[RetrievalCase]).validate_json(fixture.read_bytes())

    assert cases
    assert len({case.id for case in cases}) == len(cases)

    evidence_patterns = set()
    for case in cases:
        passage_ids = {passage.id for passage in case.passages}
        support_ids = set(case.expected_support_ids)
        denial_ids = set(case.expected_denial_ids)

        assert len(passage_ids) == len(case.passages), case.id
        assert len(support_ids) == len(case.expected_support_ids), case.id
        assert len(denial_ids) == len(case.expected_denial_ids), case.id
        assert support_ids.isdisjoint(denial_ids), case.id
        assert support_ids | denial_ids < passage_ids, case.id

        evidence_patterns.add((bool(support_ids), bool(denial_ids)))

    assert evidence_patterns == {
        (True, False),
        (False, True),
        (True, True),
        (False, False),
    }
