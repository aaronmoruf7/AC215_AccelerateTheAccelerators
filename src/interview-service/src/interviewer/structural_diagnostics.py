"""Pure, bounded diagnostics for graph-writing proposals before state application.

This mirrors a deliberately narrow subset of state.py's structural checks so
independent mistakes can be repaired together. It neither remaps IDs nor applies
patches. Passing this preflight is NOT structural or semantic approval:
apply_bundle and the evidence-review gates remain authoritative.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from hashlib import sha256

from .state import InvalidProposal

STRUCTURAL_RULES_VERSION = "graph_structure_v2"
MAX_DIAGNOSTIC_ISSUES = 24
MAX_DIAGNOSTIC_CHARACTERS = 12000
PARKING_REASONS = (
    "needs_external_evidence", "founder_unavailable_or_declined", "deferred_low_priority",
)


def graph_writer_rules() -> dict:
    """Request-local explanation of existing rules; not a new domain schema."""
    return {
        "version": STRUCTURAL_RULES_VERSION,
        "authority": "state.apply_bundle and state.validate_declared_ids; preflight is not exhaustive or semantic approval",
        "entity_ids": {
            "new": "Every new entity declaration must use a unique new: temporary ID. Reuse that exact temporary ID in its references; the server assigns persistent IDs.",
            "existing": "Use an exact existing ID only for the same entity type. Do not redeclare an ID twice in one proposal, including nested requirements.",
        },
        "resolution_contract": {
            "definition": "All contract fields except contract_version, and all information_requirements fields except coverage and linked_claim_ids. Requirement IDs and ordering are part of the definition.",
            "changed_definition": "For an existing target, increment contract_version by exactly one and supply nonblank target.change_reason. accepted_uncertainty and reopening_triggers are definition fields.",
            "unchanged_definition": "Keep the same contract_version. Coverage/linked_claim_ids updates alone do not justify a version increment.",
            "evidence_absence": "Assessor sufficiency unavailable may mean the source contains no requested observation. It does not require coverage unavailable: an unasked/unreported topic may stay unexplored. Coverage unavailable requires an attributed claim of absence, inability or decline; do not invent a claim to fill silence. Captured/unavailable coverage requires linked_claim_ids.",
        },
        "target_disposition": {
            "active": "disposition_reason may explain the material gap in prose.",
            "parked": {"disposition_reason": list(PARKING_REASONS), "explanation_field": "change_reason"},
            "closed_for_now": {
                "not_applicable": "target.coverage must be not_applicable",
                "adequately_characterized": "target.coverage must be addressed and the contract must contain requirements, all with coverage captured or not_applicable. Unavailable/partial/unexplored requirements cannot satisfy this closure.",
            },
            "reopening": "Changing a non-active target to active requires trigger_claim_ids including a new claim in this update or a claim from the latest founder turn.",
            "all_updates": "target.change_reason must be nonblank; changed targets/conditions also require corresponding criterion_map updates.",
        },
        "interpretation_limit": "These are representation rules only. Do not change supported meaning, invent evidence, or relax the information need to obtain acceptance.",
    }


def _safe_identity(value: str) -> str:
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9:_-]{0,95}", value):
        return value
    return "invalid_id_sha256_" + sha256(value.encode()).hexdigest()[:16]


def _definition(contract):
    return {
        **{k: v for k, v in contract.items() if k not in {"contract_version", "information_requirements"}},
        "information_requirements": [
            {k: v for k, v in r.items() if k not in {"coverage", "linked_claim_ids"}}
            for r in contract["information_requirements"]
        ],
    }


def _descriptor(value):
    """Show difference shape/hash without copying applicant or proposed prose."""
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    result = {"type": type(value).__name__, "sha256": sha256(encoded.encode()).hexdigest()[:16]}
    if isinstance(value, (list, dict, str)):
        result["length"] = len(value)
    return result


def _definition_changes(before, after):
    changes = []
    for key in sorted(set(before) | set(after)):
        if before.get(key) == after.get(key):
            continue
        if key == "information_requirements" and len(before[key]) == len(after[key]):
            for index, (old, new) in enumerate(zip(before[key], after[key], strict=True)):
                for field in sorted(set(old) | set(new)):
                    if old.get(field) != new.get(field):
                        changes.append({"path": f"{key}[{index}].{field}",
                                        "before": _descriptor(old.get(field)), "after": _descriptor(new.get(field))})
        else:
            changes.append({"path": key, "before": _descriptor(before.get(key)), "after": _descriptor(after.get(key))})
    return changes


def diagnose_graph_structure(session: dict, bundle) -> list[dict]:
    """Collect independent faults in a schema-validated bundle without mutation.

    Output contains bounded IDs, generated paths and fixed corrective rules, not
    quotes or arbitrary proposal prose. Omitted issue counts remain explicit.
    """
    data = bundle.model_dump()
    patch = data["patch"]
    issues, omitted = [], 0

    def add(code, identity, path, issue, required_change, **details):
        nonlocal omitted
        row = {"code": code, "record_id": _safe_identity(identity), "path": path,
               "issue": issue, "required_change": required_change, **details}
        # Reserve space for the final explicit overflow notice.
        if (len(issues) >= MAX_DIAGNOSTIC_ISSUES - 1
                or len(json.dumps([*issues, row], ensure_ascii=True)) > MAX_DIAGNOSTIC_CHARACTERS - 500):
            omitted += 1
        else:
            issues.append(row)

    registry, declarations = {}, []
    for group, key in (("claims", "claim_id"), ("conditions", "condition_id"),
                       ("hypotheses", "hypothesis_id"), ("opportunity_paths", "opportunity_id")):
        registry.update({r[key]: key for r in session["venture"][group]})
        declarations.extend((r[key], key, f"patch.{group}[{i}].{key}") for i, r in enumerate(patch[group]))
    for target in session["plan"]["targets"]:
        registry[target["target_id"]] = "target_id"
        registry.update({r["requirement_id"]: "requirement_id" for r in target["resolution_contract"]["information_requirements"]})
    for i, target in enumerate(patch["targets"]):
        path = f"patch.targets[{i}]"
        declarations.append((target["target_id"], "target_id", f"{path}.target_id"))
        declarations.extend((r["requirement_id"], "requirement_id", f"{path}.resolution_contract.information_requirements[{j}].requirement_id")
                            for j, r in enumerate(target["resolution_contract"]["information_requirements"]))
    for group, key in (("nodes", "node_id"), ("edges", "edge_id")):
        registry.update({r[key]: key for r in session["context_graph"][group]})
        declarations.extend((r[key], key, f"context_{group}[{i}].{key}") for i, r in enumerate(data.get(f"context_{group}", [])))
    declarations.extend((r["candidate_id"], "candidate_id", f"candidates[{i}].candidate_id") for i, r in enumerate(data.get("candidates", [])))
    seen = set()
    for identity, kind, path in declarations:
        if identity in seen:
            add("duplicate_entity_id", identity, path, "Entity ID is declared more than once in this proposal.", "Declare each entity ID once, without cross-type reuse.")
        seen.add(identity)
        if identity in registry and registry[identity] != kind:
            add("entity_type_changed", identity, path, "Existing entity ID cannot change type.", f"This existing ID belongs to {registry[identity]}, not {kind}.")
        elif identity not in registry and not identity.startswith("new:"):
            add("new_entity_id", identity, path, "New entities require new: temporary IDs; persistent IDs are server-assigned.", "Use a unique new: temporary ID for this declaration and every reference to it.")

    old_targets = {t["target_id"]: t for t in session["plan"]["targets"]}
    prior_claim_ids = {c["claim_id"] for c in session["venture"]["claims"]}
    recent_claims = {c["claim_id"] for c in patch["claims"]} - prior_claim_ids
    latest_turn = next((t["turn_id"] for t in reversed(session["transcript"]) if t["role"] == "founder"), None)
    recent_claims.update(c["claim_id"] for c in session["venture"]["claims"] if c["source_id"] == latest_turn)
    for i, target in enumerate(patch["targets"]):
        identity, path = target["target_id"], f"patch.targets[{i}]"
        contract, old = target["resolution_contract"], old_targets.get(identity)
        if not target["change_reason"].strip():
            add("missing_change_reason", identity, f"{path}.change_reason", "Target update requires a nonblank reason.", "Explain the supported change without altering its meaning.")
        if old:
            before = old["resolution_contract"]
            changed = _definition_changes(_definition(before), _definition(contract))
            expected = before["contract_version"] + bool(changed)
            if contract["contract_version"] != expected:
                add("contract_version", identity, f"{path}.resolution_contract.contract_version",
                    "Changed resolution contract needs next version and reason." if changed else "Contract version changed without a definition change.",
                    f"Expected contract_version={expected}; existing={before['contract_version']}, proposed={contract['contract_version']}. Preserve the supported definition; do not silently normalize it.",
                    definition_changes=changed[:12], omitted_definition_changes=max(0, len(changed) - 12))
            if old["disposition"] != "active" and target["disposition"] == "active" and not set(target["trigger_claim_ids"]) & recent_claims:
                add("reopening_trigger", identity, f"{path}.trigger_claim_ids", "Reopening needs material evidence from this update or the latest founder turn.", "Supply an applicable new/correction claim trigger; do not invent one.")
        if target["disposition"] == "parked" and target["disposition_reason"] not in PARKING_REASONS:
            add("parking_reason", identity, f"{path}.disposition_reason", "Invalid parking reason.", f"Use one of {', '.join(PARKING_REASONS)}; put the explanation in change_reason.")
        if target["disposition"] == "closed_for_now":
            reason = target["disposition_reason"]
            if reason not in {"not_applicable", "adequately_characterized"}:
                add("closure_reason", identity, f"{path}.disposition_reason", "Invalid closure reason.", "Use not_applicable or adequately_characterized only when their coverage rules are satisfied.")
            elif reason == "not_applicable" and target["coverage"] != "not_applicable":
                add("closure_coverage", identity, f"{path}.coverage", "Inapplicable closure must identify inapplicable coverage.", "Target coverage must be not_applicable for this reason.")
            elif reason == "adequately_characterized":
                requirements = contract["information_requirements"]
                if not requirements or any(r["coverage"] not in {"captured", "not_applicable"} for r in requirements):
                    add("closure_requirements", identity, f"{path}.resolution_contract.information_requirements", "Incomplete/unavailable information cannot satisfy a contract.", "Adequate closure requires nonempty requirements all captured or not_applicable; preserve unknowns instead of manufacturing coverage.")
                if target["coverage"] != "addressed":
                    add("closure_coverage", identity, f"{path}.coverage", "Adequate closure requires addressed target coverage.", "Do not use adequate closure unless target coverage is addressed.")
    if omitted:
        issues.append({"code": "diagnostic_limit", "record_id": None, "path": "proposal",
                       "issue": f"{omitted} additional structural issue(s) omitted by diagnostic limits.",
                       "required_change": "Check every declaration and target against structural_rules; all authoritative validators still run.",
                       "omitted_issue_count": omitted})
    return issues


class StructuralPreflightError(InvalidProposal):
    def __init__(self, issues):
        self.issues = deepcopy(issues)
        super().__init__("Structural preflight failed: " + "; ".join(
            f"{row['path']}: {row['issue']}" for row in issues
        ))
