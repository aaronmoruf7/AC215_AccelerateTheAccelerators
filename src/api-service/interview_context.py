"""Allowlisted, attributed application context for new interview reservations.

The ranking result and demographic proxies never enter this adapter. Existing
reservations replay their saved payload instead of recomputing this projection.
"""

from __future__ import annotations

import json

TEAM_FIELDS = (
    ("found_additional_cnt", "Additional founders reported in the application"),
    ("fins_ft_employees_m1", "Full-time employees, prior calendar year"),
    ("fins_pt_employees_m1", "Part-time employees, prior calendar year"),
)


def application_context(application) -> dict[str, str]:
    """Copy literal business context, without estimating a venture's stage."""
    features = application.features or {}
    sector = features.get("info_sector") or ""
    if not isinstance(sector, str) or len(sector) > 300:
        raise ValueError("The saved application has an invalid interview sector.")
    lines = [
        "Source: founder-reported application fields; not independently verified.",
        "Venture name: " + json.dumps(application.venture_name, ensure_ascii=False),
    ]
    for key, label in TEAM_FIELDS:
        value = features.get(key)
        if value is not None:
            lines.append(f"{key} ({label}): {json.dumps(value, ensure_ascii=False)}")
    lines.append(
        "Venture stage was not collected as a separate field. "
        "Use the exact written progress answer; do not infer a stage from headcount."
    )
    context = "\n".join(lines)
    if len(context) > 10000:
        raise ValueError("The saved application context exceeds the interview limit.")
    return {"sector": sector, "stage": "", "team_context": context}
