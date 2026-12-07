"""Stable finding codes for criterion assessments."""

from enum import StrEnum


class FindingCode(StrEnum):
    MISSING_PROFILE_AGE = "missing_profile_age"
    MISSING_LOWER_BOUND = "missing_lower_bound"
    MISSING_UPPER_BOUND = "missing_upper_bound"
    UNSUPPORTED_LOWER_BOUND = "unsupported_lower_bound"
    UNSUPPORTED_UPPER_BOUND = "unsupported_upper_bound"
    CONFLICTING_AGE_BOUNDS = "conflicting_age_bounds"
    BELOW_MINIMUM_AGE = "below_minimum_age"
    ABOVE_MAXIMUM_AGE = "above_maximum_age"
