"""Study records from ClinicalTrials.gov."""

from dataclasses import dataclass


@dataclass(frozen=True)
class StudyRecord:
    """Registry identity and structured fields used by the prototype.

    The requested ID may be an alias of the canonical ID. Age bounds retain
    their original registry text. An absent bound is represented by None.
    """

    canonical_id: str
    requested_id: str
    source_url: str
    overall_status: str | None = None
    minimum_age: str | None = None
    maximum_age: str | None = None
