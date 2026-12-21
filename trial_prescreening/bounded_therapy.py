"""Experimental LangGraph workflow for fictional prior-therapy evidence."""

from collections.abc import Sequence
from typing import Literal, NotRequired, TypedDict, cast

from langgraph.graph import END, START, StateGraph

from trial_prescreening.model import AssessmentModel, ModelRequestError
from trial_prescreening.therapy_assessment import (
    AssessmentResponseError,
    TherapyAssessmentInput,
    TherapyAssessmentOutput,
    TherapyEvidenceExtraction,
    derive_prior_therapy_assessment,
    extract_prior_therapy_evidence,
)
from trial_prescreening.therapy_retrieval import TherapyPassage

_INITIAL_PASSAGES = 2


class _WorkflowState(TypedDict):
    selected: list[TherapyPassage]
    follow_up: TherapyPassage | None
    extraction_calls: int
    extraction: NotRequired[TherapyEvidenceExtraction | None]
    assessment: NotRequired[TherapyAssessmentOutput]
    error: NotRequired[str]


class BoundedTherapyResult(TypedDict):
    passage_ids: list[str]
    extraction_calls: int
    extraction: TherapyEvidenceExtraction | None
    assessment: TherapyAssessmentOutput | None
    error: str | None


def assess_with_bounded_retrieval(
    criterion: str, ranked_passages: Sequence[TherapyPassage], model: AssessmentModel
) -> BoundedTherapyResult:
    """Assess ranked passages, optionally reading one more from the same profile."""

    def evidence(state: _WorkflowState) -> TherapyAssessmentInput:
        return TherapyAssessmentInput(
            criterion=criterion,
            profile_excerpts=[passage.text for passage in state["selected"]],
        )

    def extract(state: _WorkflowState) -> dict[str, object]:
        if not state["selected"]:
            return {
                "extraction": TherapyEvidenceExtraction(
                    support_quote=None, denial_quote=None
                )
            }
        calls = state["extraction_calls"] + 1
        try:
            extraction = extract_prior_therapy_evidence(evidence(state), model)
        except (AssessmentResponseError, ModelRequestError) as error:
            return {"extraction": None, "extraction_calls": calls, "error": str(error)}
        return {"extraction": extraction, "extraction_calls": calls}

    def route(state: _WorkflowState) -> Literal["read_follow_up", "decide"]:
        extraction = state["extraction"]
        if (
            extraction is not None
            and state["follow_up"] is not None
            and (extraction.support_quote is None or extraction.denial_quote is None)
        ):
            return "read_follow_up"
        return "decide"

    def read_follow_up(state: _WorkflowState) -> dict[str, list[TherapyPassage]]:
        follow_up = state["follow_up"]
        assert follow_up is not None
        return {"selected": [*state["selected"], follow_up]}

    def decide(state: _WorkflowState) -> dict[str, TherapyAssessmentOutput]:
        extraction = state["extraction"]
        if extraction is None:
            return {}
        return {
            "assessment": derive_prior_therapy_assessment(evidence(state), extraction)
        }

    graph = (
        StateGraph(_WorkflowState)
        .add_node("extract", extract)
        .add_node("read_follow_up", read_follow_up)
        .add_node("extract_again", extract)
        .add_node("decide", decide)
        .add_edge(START, "extract")
        .add_conditional_edges("extract", route)
        .add_edge("read_follow_up", "extract_again")
        .add_edge("extract_again", "decide")
        .add_edge("decide", END)
        .compile()
    )
    selected = list(ranked_passages[:_INITIAL_PASSAGES])
    selected_ids = {passage.id for passage in selected}
    follow_up = next(
        (
            passage
            for passage in ranked_passages[_INITIAL_PASSAGES:]
            if passage.id not in selected_ids
        ),
        None,
    )
    result = cast(
        _WorkflowState,
        graph.invoke(
            {"selected": selected, "follow_up": follow_up, "extraction_calls": 0}
        ),
    )
    return {
        "passage_ids": [passage.id for passage in result["selected"]],
        "extraction_calls": result["extraction_calls"],
        "extraction": result["extraction"],
        "assessment": result.get("assessment"),
        "error": result.get("error"),
    }
