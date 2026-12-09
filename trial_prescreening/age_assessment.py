"""Compare a fictional adult's age with structured study bounds."""

import re
from dataclasses import dataclass
from typing import Literal

from trial_prescreening.findings import FindingCode

AgeOutcome = Literal["supported", "contradicted", "unknown"]


@dataclass
class AgeAssessment:
    assessment: AgeOutcome
    findings: list[FindingCode]


def _parse_bound(
    value: object,
    findings: list[FindingCode],
    *,
    missing: FindingCode,
    unsupported: FindingCode,
) -> int | None:
    if value is None:
        findings.append(missing)
        return None
    if isinstance(value, str):
        match = re.fullmatch(r"([0-9]+) Years?", value.strip(), re.IGNORECASE)
        if match:
            try:
                return int(match[1])
            except ValueError:
                pass
    findings.append(unsupported)
    return None


def validate_profile_age(age: int | None) -> None:
    if age is not None and (type(age) is not int or age < 18):
        raise ValueError("Profile age must be a whole number of at least 18")


def assess_age(age: int | None, minimum: object, maximum: object) -> AgeAssessment:
    """Assess inclusive whole-year bounds and retain all applicable findings."""
    validate_profile_age(age)
    findings: list[FindingCode] = []
    if age is None:
        findings.append(FindingCode.MISSING_PROFILE_AGE)

    lower = _parse_bound(
        minimum,
        findings,
        missing=FindingCode.MISSING_LOWER_BOUND,
        unsupported=FindingCode.UNSUPPORTED_LOWER_BOUND,
    )
    upper = _parse_bound(
        maximum,
        findings,
        missing=FindingCode.MISSING_UPPER_BOUND,
        unsupported=FindingCode.UNSUPPORTED_UPPER_BOUND,
    )
    if lower is not None and upper is not None and lower > upper:
        findings.append(FindingCode.CONFLICTING_AGE_BOUNDS)
        return AgeAssessment("unknown", findings)
    if age is None:
        return AgeAssessment("unknown", findings)
    if lower is not None and age < lower:
        findings.append(FindingCode.BELOW_MINIMUM_AGE)
        return AgeAssessment("contradicted", findings)
    if upper is not None and age > upper:
        findings.append(FindingCode.ABOVE_MAXIMUM_AGE)
        return AgeAssessment("contradicted", findings)
    if lower is None or upper is None:
        return AgeAssessment("unknown", findings)
    return AgeAssessment("supported", findings)
