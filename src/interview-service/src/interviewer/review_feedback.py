"""Request-only review guidance and exact deduplication, never a semantic gate."""

import json
from copy import deepcopy

from .models import InformationRequirement, InquiryTarget
from .structural_diagnostics import graph_writer_rules

REVIEW_FIELD_CONTRACT_VERSION = "review_fields_v1"


def review_field_contract() -> dict:
    """Describe the actual writer fields without adding a second state schema."""
    requirement = InformationRequirement.model_json_schema()["properties"]
    target = InquiryTarget.model_json_schema()["properties"]
    return {
        "version": REVIEW_FIELD_CONTRACT_VERSION,
        "requirement.coverage": requirement["coverage"]["enum"],
        "target.coverage": target["coverage"]["enum"],
        "target.disposition": target["disposition"]["enum"],
        "target.disposition_rules": graph_writer_rules()["target_disposition"],
        "distinction": (
            "Requirement coverage, target coverage, evidence_sufficiency and interview attention "
            "are different fields. unavailable is NOT a target.coverage value. A target with "
            "unavailable requirements may remain unexplored or partial with explicit remaining_gaps; "
            "it cannot be adequately_characterized. Do not require an illegal enum in a correction."
        ),
        "parking_meaning": (
            "founder_unavailable_or_declined means the requested information is unavailable from "
            "the founder or was declined; it does not require the founder to be personally absent "
            "or refuse the interview. An explicit inability to substantiate the requested observation "
            "can justify parking, with exact attributed evidence and remaining gaps. An unasked "
            "topic alone does not establish inability. Parking never supplies missing evidence."
        ),
        "limit": "These are representation rules, not proof that a proposed judgment or correction is semantically correct.",
    }


def project_review_feedback(value: dict | None) -> dict | None:
    """Remove only exact repeated issue rows from a copied request projection.

    Raw saved outputs, all checks and distinct IDs/text remain untouched. No
    semantic similarity, substring, keyword or verdict filtering is performed.
    """
    if not isinstance(value, dict):
        return None
    result = deepcopy(value)
    seen, omitted = set(), 0
    for field in ("issues", "additional_issues"):
        if field not in result:
            continue
        unique = []
        for issue in result[field]:
            key = json.dumps(issue, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            if key in seen:
                omitted += 1
                continue
            seen.add(key)
            unique.append(issue)
        result[field] = unique
    if omitted:
        result["exact_duplicate_issue_entries_omitted"] = omitted
    return result
