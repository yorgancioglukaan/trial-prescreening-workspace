import json
from collections import deque
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command

from trial_prescreening.clinicaltrials import StudyEligibility
from trial_prescreening.prescreening import FictionalProfile
from trial_prescreening.structured_therapy_workflow import (
    build_structured_therapy_workflow,
)
from trial_prescreening.synthetic_cases import SyntheticCaseRevision

_NOW = datetime(2026, 1, 1, tzinfo=UTC)
_RULE_QUOTE = "Prior carboplatin is required."
_CASE_QUOTE = "Received carboplatin in May 2023."
_STUDY = StudyEligibility(
    study_id="NCT00000001",
    source_url="https://example.org/study/NCT00000001",
    retrieved_at=_NOW,
    last_update_posted=None,
    eligibility_text=_RULE_QUOTE,
)
_CASE = SyntheticCaseRevision(
    case_id=UUID(int=1),
    revision=3,
    created_at=_NOW,
    profile=FictionalProfile(condition="fictional condition", age=45),
    therapy_excerpts=(_CASE_QUOTE,),
)
_TARGET = {"kind": "agent", "name": "carboplatin"}
_PROPOSAL: dict[str, object] = {
    "rule": {
        "target": _TARGET,
        "exposure": "required",
        "window": None,
        "quote": _RULE_QUOTE,
    },
    "review_quote": None,
}
_CONFIG: RunnableConfig = {"configurable": {"thread_id": "review-test"}}


class ScriptedModel:
    def __init__(self, *responses: dict[str, object]) -> None:
        self.responses = deque(responses)
        self.requests: list[dict[str, object]] = []

    def complete(
        self,
        prompt: str,
        /,
        *,
        system: str | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> str:
        self.requests.append(json.loads(prompt))
        return json.dumps(self.responses.popleft())


def test_confirmation_resumes_without_repeating_trial_extraction() -> None:
    model = ScriptedModel(
        _PROPOSAL,
        {
            "evidence": [
                {
                    "kind": "event",
                    "target": _TARGET,
                    "source": {"passage_id": "passage-1", "quote": _CASE_QUOTE},
                }
            ]
        },
    )
    graph = build_structured_therapy_workflow(_STUDY, _CASE, model)
    paused = graph.invoke({}, _CONFIG)

    assert paused["status"] == "awaiting_review"
    assert "assessment" not in paused
    review = paused["__interrupt__"][0].value
    assert review["criterion"]["source"]["quote"] == _RULE_QUOTE
    assert review["case_revision"] == 3
    assert model.requests == [{"eligibility_text": _RULE_QUOTE}]

    result = graph.invoke(Command(resume=True), _CONFIG)
    assert result["status"] == "assessed"
    assert result["assessment"]["assessment"] == "supported"
    assert result["assessment"]["citations"][0]["quote"] == _CASE_QUOTE
    assert result["evidence"]["case_revision"] == 3
    assert model.requests == [
        {"eligibility_text": _RULE_QUOTE},
        {"passages": [{"id": "passage-1", "text": _CASE_QUOTE}]},
    ]


def test_rejection_does_not_read_case_evidence() -> None:
    model = ScriptedModel(_PROPOSAL)
    graph = build_structured_therapy_workflow(_STUDY, _CASE, model)
    assert graph.invoke({}, _CONFIG)["status"] == "awaiting_review"

    result = graph.invoke(Command(resume=False), _CONFIG)
    assert result["status"] == "rejected"
    assert "assessment" not in result
    assert len(model.requests) == 1


@pytest.mark.parametrize(
    ("text", "quote", "status"),
    [
        (
            "Prior carboplatin or radiation.",
            "Prior carboplatin or radiation.",
            "unresolved",
        ),
        ("Adults only.", None, "no_criterion"),
    ],
)
def test_non_actionable_proposals_end_without_confirmation(
    text: str, quote: str | None, status: str
) -> None:
    model = ScriptedModel({"rule": None, "review_quote": quote})
    graph = build_structured_therapy_workflow(
        replace(_STUDY, eligibility_text=text), _CASE, model
    )
    result = graph.invoke({}, _CONFIG)

    assert result["status"] == status
    assert "__interrupt__" not in result
    assert "assessment" not in result
    assert len(model.requests) == 1
