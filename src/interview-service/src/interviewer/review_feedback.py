"""Request-only review guidance and exact deduplication, never a semantic gate."""

import json
from copy import deepcopy

from .models import InformationRequirement, InquiryTarget
from .structural_diagnostics import graph_writer_rules

REVIEW_FIELD_CONTRACT_VERSION = "review_fields_v1"
REVIEW_OBLIGATION_CONTRACT_VERSION = "review_obligation_fields_v1"


def review_obligation_contract(obligation: dict) -> dict:
    """Expose the existing check rules for one obligation, without judging it.

    Build this from the full obligation before transport deduplicates evidence.
    It neither changes the obligation nor supplies a verdict, citation or
    explanation. The independent validator remains the acceptance authority.
    """
    unchanged = obligation.get("before") == obligation.get("after")
    resolutions = ["corrected", "retained_with_reason", "not_applicable"]
    if obligation.get("requires_dependency_resolution"):
        resolutions = ["retained_with_reason"]
    elif unchanged:
        resolutions.remove("corrected")
    passing = {"correction_resolution_allowed_values": resolutions}
    coverage = obligation.get("asserted_coverage")
    sufficiency = {
        "captured": "sufficient",
        "unavailable": "unavailable",
        "not_applicable": "not_applicable",
    }.get(coverage)
    if sufficiency:
        passing["evidence_sufficiency_required_value"] = sufficiency
    if coverage in {"captured", "unavailable"}:
        declared = set((obligation.get("after") or {}).get("linked_claim_ids", []))
        active = {
            row["claim_id"] for row in obligation.get("evidence", []) if row.get("active")
        }
        passing["evidence_ids"] = {
            "must_be_nonempty": True,
            "allowed_current_linked_claim_ids": sorted(declared & active),
            "rule": (
                "Every cited ID must be in this list, with no duplicates. The broader obligation "
                "evidence includes context and history; it is not the allowed citation set for a "
                "passing captured/unavailable requirement check. An empty list cannot support a "
                "passing check; do not invent citations or relabel your judgment to pass."
            ),
        }
    result = {
        "version": REVIEW_OBLIGATION_CONTRACT_VERSION,
        "if_verdict_pass": passing,
        "instruction": (
            "These are response compatibility rules, not evidence of correctness. First judge "
            "the actual assertion. Use revise or uncertain when warranted, retain the concrete "
            "objection and remaining gap, and do not change your substantive judgment to satisfy "
            "a pass-only rule. retained_with_reason needs an explanation of why the unchanged "
            "assertion remains valid; merely selecting that label is not sufficient."
        ),
    }
    if obligation.get("kind") == "requirement" and coverage == "unexplored":
        result["coverage_compatibility"] = (
            "Graph coverage unexplored is compatible with evidence-first sufficiency unavailable "
            "when this specific observation was not reported. Asking a question or receiving a "
            "related answer does not itself establish an explicit absence, inability or decline. "
            "Do not demand graph coverage unavailable solely to match the assessor's label. "
            "Judge the actual information need and quote, preserving the gap."
        )
    if obligation.get("historical_only"):
        result["historical_only"] = (
            "Review preservation as superseded history, not current support for the assertion. "
            "Historical retention alone does not require retained_with_reason; follow the "
            "allowed correction values above and explain the archival judgment."
        )
    return result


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
