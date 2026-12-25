"""Local LangGraph workflow for reviewing one proposed therapy criterion."""

from collections.abc import Mapping
from datetime import date
from typing import Any, Literal, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from trial_prescreening.case_therapy_extraction import extract_case_therapy_evidence
from trial_prescreening.clinicaltrials import StudyEligibility
from trial_prescreening.model import AssessmentModel
from trial_prescreening.structured_therapy import TherapyCriterion
from trial_prescreening.structured_therapy_assessment import assess_structured_therapy
from trial_prescreening.synthetic_cases import SyntheticCaseRevision
from trial_prescreening.trial_therapy_extraction import propose_trial_therapy_criterion

TherapyReviewStatus = Literal[
    "awaiting_review", "no_criterion", "unresolved", "rejected", "assessed"
]


class TherapyReviewState(TypedDict, total=False):
    status: TherapyReviewStatus
    proposal: dict[str, Any]
    evidence: dict[str, Any]
    assessment: dict[str, Any]


TherapyReviewGraph = CompiledStateGraph[
    TherapyReviewState, None, TherapyReviewState, TherapyReviewState
]


def build_structured_therapy_workflow(
    study: StudyEligibility,
    case: SyntheticCaseRevision,
    model: AssessmentModel,
    *,
    anchor_dates: Mapping[str, date] | None = None,
) -> TherapyReviewGraph:
    """Bind one study snapshot and case revision to an in-memory review graph."""
    dates = dict(anchor_dates or {})

    def propose(state: TherapyReviewState) -> dict[str, object]:
        proposal = propose_trial_therapy_criterion(study, model)
        if proposal.criterion is not None:
            status = "awaiting_review"
        elif proposal.unresolved_source is not None:
            status = "unresolved"
        else:
            status = "no_criterion"
        return {"status": status, "proposal": proposal.model_dump(mode="json")}

    def route_proposal(state: TherapyReviewState) -> Literal["review", "done"]:
        return "review" if state["status"] == "awaiting_review" else "done"

    def review(state: TherapyReviewState) -> dict[str, object]:
        accepted = interrupt(
            {
                "criterion": state["proposal"]["criterion"],
                "case_id": str(case.case_id),
                "case_revision": case.revision,
            }
        )
        if accepted is False:
            return {"status": "rejected"}
        if accepted is not True:
            raise ValueError("Therapy review decision must be true or false")
        return {}

    def route_review(state: TherapyReviewState) -> Literal["assess", "done"]:
        return "done" if state["status"] == "rejected" else "assess"

    def assess(state: TherapyReviewState) -> dict[str, object]:
        criterion = TherapyCriterion.model_validate(state["proposal"]["criterion"])
        evidence = extract_case_therapy_evidence(case, model)
        assessment = assess_structured_therapy(criterion, evidence, anchor_dates=dates)
        return {
            "status": "assessed",
            "evidence": evidence.model_dump(mode="json"),
            "assessment": {
                "assessment": assessment.assessment,
                "findings": [finding.value for finding in assessment.findings],
                "citations": [
                    source.model_dump(mode="json") for source in assessment.citations
                ],
            },
        }

    return (
        StateGraph(TherapyReviewState)
        .add_node("propose", propose)
        .add_node("review", review)
        .add_node("assess", assess)
        .add_edge(START, "propose")
        .add_conditional_edges(
            "propose", route_proposal, {"review": "review", "done": END}
        )
        .add_conditional_edges(
            "review", route_review, {"assess": "assess", "done": END}
        )
        .add_edge("assess", END)
        .compile(checkpointer=InMemorySaver())
    )
