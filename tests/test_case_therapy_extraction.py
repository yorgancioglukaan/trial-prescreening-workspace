import json
from dataclasses import replace
from datetime import UTC, date, datetime
from unittest.mock import Mock
from uuid import UUID

import pytest

from trial_prescreening.case_therapy_extraction import extract_case_therapy_evidence
from trial_prescreening.model import MockAssessmentModel
from trial_prescreening.prescreening import FictionalProfile
from trial_prescreening.structured_therapy import (
    DenialPeriod,
    PartialDate,
    TreatmentDenial,
    TreatmentEvent,
)
from trial_prescreening.synthetic_cases import SyntheticCaseRevision
from trial_prescreening.therapy_assessment import (
    AssessmentCitationError,
    AssessmentResponseError,
)

_EVENT = "Received carboplatin in May 2023."
_DENIAL = "No carboplatin at Clinic A from January 1 through December 31, 2024."
_CASE = SyntheticCaseRevision(
    case_id=UUID("da6f30d1-7ed3-4a54-8fc8-5accd56137af"),
    revision=3,
    created_at=datetime(2026, 1, 1, tzinfo=UTC),
    profile=FictionalProfile(condition="fictional condition", age=45),
    therapy_excerpts=(_EVENT, _DENIAL),
)
_TARGET = {"kind": "agent", "name": "carboplatin"}


def _event_model(passage_id: str, quote: str) -> MockAssessmentModel:
    return MockAssessmentModel(
        json.dumps(
            {
                "evidence": [
                    {
                        "kind": "event",
                        "target": _TARGET,
                        "source": {"passage_id": passage_id, "quote": quote},
                    }
                ]
            }
        )
    )


def test_extraction_preserves_partial_date_scoped_denial_and_case_revision() -> None:
    model = MockAssessmentModel(
        json.dumps(
            {
                "evidence": [
                    {
                        "kind": "event",
                        "target": _TARGET,
                        "source": {"passage_id": "passage-1", "quote": _EVENT},
                        "occurred_on": {"year": 2023, "month": 5},
                    },
                    {
                        "kind": "denial",
                        "target": _TARGET,
                        "source": {"passage_id": "passage-2", "quote": _DENIAL},
                        "time_scope": {"start": "2024-01-01", "end": "2024-12-31"},
                        "setting_scope": "specific",
                        "setting": "Clinic A",
                    },
                ]
            }
        )
    )
    result = extract_case_therapy_evidence(_CASE, model)
    event, denial = result.evidence

    assert (result.case_id, result.case_revision) == (_CASE.case_id, _CASE.revision)
    assert isinstance(event, TreatmentEvent)
    assert event.occurred_on == PartialDate(year=2023, month=5)
    assert event.source.quote == _EVENT
    assert isinstance(denial, TreatmentDenial)
    assert denial.time_scope == DenialPeriod(
        start=date(2024, 1, 1), end=date(2024, 12, 31)
    )
    assert denial.setting_scope == "specific"
    assert denial.setting == "Clinic A"
    assert denial.source.quote == _DENIAL


@pytest.mark.parametrize(
    ("passage_id", "quote"),
    [
        ("passage-2", _EVENT),
        ("passage-9", _EVENT),
        ("passage-1", "Received carboplatin on May 1, 2023."),
    ],
)
def test_quote_must_appear_in_its_cited_passage(passage_id: str, quote: str) -> None:
    with pytest.raises(AssessmentCitationError, match="absent from its cited passage"):
        extract_case_therapy_evidence(_CASE, _event_model(passage_id, quote))


def test_rejects_model_supplied_revision() -> None:
    model = MockAssessmentModel('{"evidence": [], "case_revision": 1}')
    with pytest.raises(
        AssessmentResponseError, match="Invalid case therapy extraction"
    ):
        extract_case_therapy_evidence(_CASE, model)


def test_empty_revision_needs_no_model_response() -> None:
    case = replace(_CASE, therapy_excerpts=())
    result = extract_case_therapy_evidence(case, MockAssessmentModel("invalid JSON"))
    assert result.evidence == ()
    assert result.case_revision == case.revision


def test_generation_schema_requires_the_evidence_variant_tag() -> None:
    model = Mock(spec=MockAssessmentModel)
    model.complete.return_value = '{"evidence": []}'
    extract_case_therapy_evidence(_CASE, model)

    definitions = model.complete.call_args.kwargs["response_schema"]["$defs"]
    assert "kind" in definitions["TreatmentEvent"]["required"]
    assert "kind" in definitions["TreatmentDenial"]["required"]
