"""Pure review obligations and completeness checks; never judge prose entailment.

The model judges sufficiency and contradictions. This module identifies changed
or dependent assertions and checks whether that judgment was explicitly supplied.
Callers decide whether this contract applies to a pinned session.
"""

import hashlib
import json
from collections import defaultdict, deque
from copy import deepcopy

from pydantic import ValidationError

from .investigation_models import ReviewCheck

OPPORTUNITY_FIELDS = (
    "enabling_change",
    "initial_use_case",
    "newly_possible_demand",
    "accumulated_capabilities",
    "possible_expansion",
    "value_capture",
    "qualification",
)
TARGET_FIELDS = (
    "case_specific_question",
    "coverage",
    "disposition",
    "disposition_reason",
    "remaining_gaps",
    "resolution_contract",
)
QUESTIONS = {
    "claim": "Does this attributed statement preserve its exact source meaning and use supersession only for an actual correction?",
    "condition": "Does evidence support the entire proposition and direction, without treating unknown outcomes as adverse observations?",
    "hypothesis": "Are this mechanism, status and supporting/challenging edges consistent with current evidence and alternatives?",
    "opportunity": "Is this exact opportunity field reported, evidenced, explicitly hypothetical, or contradicted by current evidence?",
    "requirement": "Does current evidence satisfy the full specific information need and acceptable forms, rather than merely establish that evidence is missing?",
    "target": "Are evidence coverage and interview attention separate, and does closure follow the actual unchanged requirements?",
    "criterion": "Are every favorable indication, concern and unknown consistent with current evidence and corrections?",
    "business": "Does this reported/inferred business field remain consistent with its attributed evidence?",
    "context": "Does every clause follow from the cited passages with appropriate applicability and synthesis limitations?",
    "context_edge": "Is this source/context relationship appropriately qualified, with no applicant-specific proof inferred from general context?",
    "classification": "Is this classification explicitly reported or qualified as an inference, with uncertainty preserved?",
    "assessment": "Does this answer assessment distinguish responsiveness, information supplied and business implications, without equating missing evidence with failed outcomes?",
    "strategy": "Is the action useful and feasible without treating a plan as completed evidence or presupposing unsupported facts?",
}


def _index(state):
    records = {}
    venture = state.get("venture") or {}
    for name, kind, key in (
        ("claims", "claim", "claim_id"),
        ("conditions", "condition", "condition_id"),
        ("hypotheses", "hypothesis", "hypothesis_id"),
        ("opportunity_paths", "opportunity", "opportunity_id"),
        ("business", "business", "name"),
    ):
        for record in venture.get(name, []):
            identity = record[key] if kind != "business" else f"business:{record[key]}"
            records[identity] = (kind, record)
    for target in (state.get("plan") or {}).get("targets", []):
        records[target["target_id"]] = ("target", target)
        for requirement in target["resolution_contract"]["information_requirements"]:
            records[requirement["requirement_id"]] = ("requirement", requirement)
    for row in state.get("criterion_map", []):
        records[row["criterion_id"]] = ("criterion", row)
    for row in venture.get("classifications", []):
        records[f"classification:{row['label']}"] = ("classification", row)
    for node in (state.get("context_graph") or {}).get("nodes", []):
        records[node["node_id"]] = ("context", node)
    for edge in (state.get("context_graph") or {}).get("edges", []):
        records[edge["edge_id"]] = ("context_edge", edge)
    if state.get("assessment"):
        row = state["assessment"]
        records[f"assessment:{row['turn_id']}"] = ("assessment", row)
    return records


def _dependencies(kind, record):
    keys = {
        "claim": (),
        "condition": ("claim_ids",),
        "hypothesis": ("condition_ids", "supporting_claim_ids", "challenging_claim_ids"),
        "opportunity": ("condition_ids", "claim_ids"),
        "requirement": ("condition_ids", "linked_claim_ids"),
        "target": ("condition_ids", "hypothesis_ids", "relevant_claim_ids"),
        "criterion": ("condition_ids", "target_ids", "claim_ids"),
        "business": ("claim_ids",),
        "context": (),
        "context_edge": (),
        "classification": (),
        "assessment": ("claim_ids", "target_ids"),
    }.get(kind, ())
    result = {item for key in keys for item in record.get(key, [])}
    if kind == "target":
        result.update(
            r["requirement_id"] for r in record["resolution_contract"]["information_requirements"]
        )
    elif kind == "context_edge":
        result.update(record[k] for k in ("source_id", "target_id") if record.get(k))
    elif kind == "assessment":
        result.update(r["condition_id"] for r in record.get("condition_relevance", []))
    return result


def _claim_impact(before, after):
    """Directed dependencies avoid broadcasting through shared profile criteria."""
    reverse = defaultdict(set)
    for records in (before, after):
        for identity, (kind, record) in records.items():
            for dependency in _dependencies(kind, record):
                reverse[dependency].add(identity)
    impact = defaultdict(set)
    for identity, (kind, claim) in after.items():
        if kind != "claim" or before.get(identity) == after[identity]:
            continue
        seeds = {identity, *claim.get("supersedes", []), *claim.get("condition_ids", [])}
        for old_id in claim.get("supersedes", []):
            old = before.get(old_id) or after.get(old_id)
            if old:
                seeds.update(old[1].get("condition_ids", []))
        queue, seen = deque(sorted(seeds)), set()
        while queue:
            current = queue.popleft()
            if current in seen:
                continue
            seen.add(current)
            impact[current].add(identity)
            queue.extend(sorted(reverse[current] - seen))
    return impact


def _evidence_for(identity, before, after, trigger_ids):
    all_records = {**before, **after}
    claim_ids, seen, queue = set(trigger_ids), set(), deque([identity])
    while queue:
        current = queue.popleft()
        if current in seen or current not in all_records:
            continue
        seen.add(current)
        kind, row = all_records[current]
        if kind == "claim":
            claim_ids.add(current)
            claim_ids.update(row.get("supersedes", []))
        else:
            for collection in (before, after):
                if current in collection:
                    queue.extend(sorted(_dependencies(*collection[current])))
    for cid in list(claim_ids):
        if cid in all_records:
            claim_ids.update(all_records[cid][1].get("supersedes", []))
    superseded = {
        old for kind, row in after.values() if kind == "claim" for old in row.get("supersedes", [])
    }
    return [
        {**deepcopy(all_records[cid][1]), "active": cid not in superseded}
        for cid in sorted(claim_ids)
        if cid in all_records and all_records[cid][0] == "claim"
    ]


def build_review_obligations(session: dict, proposal: dict) -> list[dict]:
    """Project canonical before/after records; never mutate or apply a proposal."""
    if proposal.get("kind") not in {"initialize", "update", "refine", "strategy"}:
        raise ValueError("Unknown review proposal kind")
    before = _index(session)
    if proposal["kind"] == "strategy":
        bundle = deepcopy(proposal.get("bundle") or {})
        records = {
            **before,
            "strategy": (
                "target",
                {
                    "condition_ids": bundle.get("condition_ids", []),
                    "hypothesis_ids": [],
                    "relevant_claim_ids": [],
                    "resolution_contract": {"information_requirements": []},
                },
            ),
        }
        specs = [("strategy", "strategy", "action", None, bundle, set())]
        after, impact = records, {}
    else:
        if not isinstance(proposal.get("preview"), dict):
            raise ValueError("Canonical proposed preview is required for consequential review")
        after = _index(proposal["preview"])
        impact = _claim_impact(before, after)
        specs = []
        for identity in sorted(before.keys() | after.keys()):
            kind = (after.get(identity) or before[identity])[0]
            old = before.get(identity, (kind, None))[1]
            new = after.get(identity, (kind, None))[1]
            triggers = impact.get(identity, set())
            if old == new and not triggers:
                continue
            if kind == "opportunity":
                dependencies_changed = old is not None and _dependencies(
                    kind, old
                ) != _dependencies(kind, new or {})
                for field in OPPORTUNITY_FIELDS:
                    left, right = (old or {}).get(field), (new or {}).get(field)
                    if left != right or triggers or dependencies_changed:
                        specs.append((identity, kind, field, left, right, triggers))
            elif kind == "target":
                left = {k: old[k] for k in TARGET_FIELDS if k in old} if old else None
                right = {k: new[k] for k in TARGET_FIELDS if k in new} if new else None
                if left != right or triggers:
                    specs.append((identity, kind, "attention_and_contract", left, right, triggers))
            else:
                specs.append((identity, kind, "record", old, new, triggers))
    superseded = {
        old_id
        for kind, record in after.values()
        if kind == "claim"
        for old_id in record.get("supersedes", [])
    }
    obligations = []
    for identity, kind, field, old, new, triggers in specs:
        row = (after.get(identity) or before.get(identity) or (kind, {}))[1]
        fingerprint = json.dumps(
            [kind, identity, field, old, new, sorted(triggers)], sort_keys=True, ensure_ascii=False
        )
        obligation = {
            "obligation_id": "review:" + hashlib.sha256(fingerprint.encode()).hexdigest()[:20],
            "kind": kind,
            "record_id": identity,
            "field_path": field,
            "before": deepcopy(old),
            "after": deepcopy(new),
            "change_type": "added"
            if old is None
            else "removed"
            if new is None
            else "dependency_impact"
            if old == new
            else "changed",
            "trigger_claim_ids": sorted(triggers),
            "requires_dependency_resolution": bool(
                old is not None and old == new and not (kind == "claim" and identity in superseded)
            ),
            "evidence": _evidence_for(identity, before, after, triggers),
            "related_record_ids": sorted(_dependencies(kind, row)),
            "review_question": QUESTIONS[kind],
        }
        if kind == "requirement":
            obligation["asserted_coverage"] = (new or {}).get("coverage")
        if kind == "claim" and identity in superseded:
            obligation["historical_only"] = True
            obligation["review_question"] = (
                "Is this exact attributed claim appropriately preserved as superseded history? "
                "Archival retention does not assert that it remains current evidence."
            )
        obligations.append(obligation)
    return obligations


def validate_review_checks(obligations: list[dict], review: dict, evidence_ids) -> list[dict]:
    """Return contract defects or blocking judgments; [] means checks agree.

    kind='contract' means missing/malformed review, suitable for bounded review
    repair. kind='judgment' means revise the proposal, never pressure the reviewer
    to turn a concern into a pass. Semantic entailment remains a model judgment.
    """
    issues = []
    expected = {o["obligation_id"]: o for o in obligations}
    if len(expected) != len(obligations):
        raise ValueError("Duplicate review obligation IDs")
    known = set(evidence_ids)
    seen = set()

    def issue(kind, identity, message, change):
        issues.append(
            {"kind": kind, "record_id": identity, "issue": message, "required_change": change}
        )

    checks = review.get("checks", [])
    if not isinstance(checks, list):
        issue(
            "contract",
            None,
            "Consequential review checks must be a list",
            "Return a typed check for each supplied obligation.",
        )
        checks = []
    for raw in checks:
        try:
            check = ReviewCheck.model_validate(raw).model_dump()
        except (ValidationError, TypeError):
            issue(
                "contract",
                None,
                "Malformed consequential review check",
                "Return a typed check for each supplied obligation.",
            )
            continue
        oid = check["obligation_id"]
        if oid not in expected or oid in seen:
            issue(
                "contract",
                None,
                "Unknown or duplicate review obligation ID",
                "Use each supplied obligation ID exactly once.",
            )
            continue
        seen.add(oid)
        obligation = expected[oid]
        identity = obligation["record_id"]
        linked = set(check["evidence_ids"])
        if not check["explanation"].strip():
            issue(
                "contract",
                identity,
                "Review explanation is empty",
                "Explain the actual evidence judgment for this obligation.",
            )
        if not linked <= known or len(linked) != len(check["evidence_ids"]):
            issue(
                "contract",
                identity,
                "Unknown or duplicate evidence reference in review check",
                "Cite only actual supplied claim or passage IDs, without duplicates.",
            )
        if check["verdict"] != "pass":
            issue(
                "judgment",
                identity,
                check["explanation"],
                check["remaining_gap"]
                or "Resolve this reviewer concern before accepting the proposal.",
            )
            continue
        if (
            check["correction_resolution"] == "corrected"
            and obligation["before"] == obligation["after"]
        ):
            issue(
                "contract",
                identity,
                "Unchanged assertion cannot be reported as corrected",
                "Explain an evidence-backed retention or request a correction to the proposed assertion.",
            )
        if (
            obligation["requires_dependency_resolution"]
            and check["correction_resolution"] != "retained_with_reason"
        ):
            issue(
                "contract",
                identity,
                "Unchanged dependent assertion lacks an explicit retention judgment",
                "Use retained_with_reason and explain why the unchanged assertion remains consistent with the new evidence, or request revision.",
            )
        coverage = obligation.get("asserted_coverage")
        sufficiency = check["evidence_sufficiency"]
        if coverage in {"captured", "unavailable", "not_applicable"}:
            required = {
                "captured": "sufficient",
                "unavailable": "unavailable",
                "not_applicable": "not_applicable",
            }[coverage]
            if sufficiency != required:
                issue(
                    "judgment",
                    identity,
                    f"Proposed {coverage} coverage disagrees with reviewer evidence sufficiency {sufficiency}",
                    "Revise the proposed requirement coverage or supply the missing evidence; do not relabel the review merely to accept.",
                )
            if coverage in {"captured", "unavailable"}:
                declared = set((obligation.get("after") or {}).get("linked_claim_ids", []))
                active = {r["claim_id"] for r in obligation["evidence"] if r.get("active")}
                if not linked or not linked <= declared or not linked <= active:
                    issue(
                        "contract",
                        identity,
                        "Requirement judgment lacks current evidence linked by the proposed requirement",
                        "Cite current linked claim IDs for this requirement; historical or unrelated citations cannot establish its coverage.",
                    )
    for oid in sorted(expected.keys() - seen):
        issue(
            "contract",
            expected[oid]["record_id"],
            "Consequential review obligation is unchecked",
            f"Return a check for {oid}.",
        )
    return issues
