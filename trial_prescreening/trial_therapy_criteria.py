"""Recognize the one supported therapy criterion in published inclusion text."""

import re

_HEADING = re.compile(
    r"\s*#{0,6}\s*(inclusion|exclusion) criteria\s*:?\s*", re.IGNORECASE
)
_BULLET = re.compile(r"(?:[-*+] |\d+[.)] )(.+)")
_SUPPORTED = {
    "the participant must have previously received platinum-containing systemic therapy",
    "at least one prior platinum-containing systemic therapy",
    "must have received at least one prior platinum-containing systemic therapy",
}


def supported_trial_therapy_excerpts(eligibility_text: str | None) -> list[str]:
    """Return verbatim, standalone inclusion bullets matching the fixed criterion."""
    if eligibility_text is None:
        return []

    lines = eligibility_text.splitlines()
    inclusion = False
    excerpts: list[str] = []
    for index, line in enumerate(lines):
        heading = _HEADING.fullmatch(line)
        if heading:
            inclusion = heading[1].casefold() == "inclusion"
            continue
        if line.lstrip().startswith("#") or line.rstrip().endswith(":"):
            inclusion = False
        bullet = _BULLET.fullmatch(line.rstrip())
        if not inclusion or not bullet:
            continue
        if bullet[1].removesuffix(".").casefold() not in _SUPPORTED:
            continue
        following = next(
            (candidate for candidate in lines[index + 1 :] if candidate.strip()), ""
        )
        if following and not (
            _BULLET.fullmatch(following.rstrip()) or _HEADING.fullmatch(following)
        ):
            continue
        excerpt = line.rstrip()
        if excerpt not in excerpts:
            excerpts.append(excerpt)
    return excerpts
