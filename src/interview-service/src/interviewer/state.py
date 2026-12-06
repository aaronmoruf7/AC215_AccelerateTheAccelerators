"""Reference validation, provenance protection, and bounded state transitions."""

from __future__ import annotations

from copy import deepcopy
from uuid import uuid4

from .models import Candidate, PlanBundle, UpdateBundle


class InvalidProposal(ValueError):
    pass


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:16]}"


ENTITY_KEYS = {
    "claim_id",
    "condition_id",
    "hypothesis_id",
    "opportunity_id",
    "target_id",
    "requirement_id",
    "node_id",
    "edge_id",
    "candidate_id",
}
REFERENCE_KEYS = ENTITY_KEYS | {"source_id", "inquiry_target_id", "question_id", "turn_id"}


def validate_declared_ids(session, bundle):
    """Only the server may mint persistent IDs, and IDs cannot change entity type."""
    data = bundle.model_dump()
    registry = {}
    declarations = []
    for group, id_key in (
        ("claims", "claim_id"),
        ("conditions", "condition_id"),
        ("hypotheses", "hypothesis_id"),
        ("opportunity_paths", "opportunity_id"),
    ):
        registry.update({item[id_key]: id_key for item in session["venture"][group]})
        declarations.extend((item[id_key], id_key) for item in data["patch"][group])
    for target in session["plan"]["targets"]:
        registry[target["target_id"]] = "target_id"
        registry.update(
            {
                r["requirement_id"]: "requirement_id"
                for r in target["resolution_contract"]["information_requirements"]
            }
        )
    for target in data["patch"]["targets"]:
        declarations.append((target["target_id"], "target_id"))
        declarations.extend(
            (r["requirement_id"], "requirement_id")
            for r in target["resolution_contract"]["information_requirements"]
        )
    for collection, id_key in (("nodes", "node_id"), ("edges", "edge_id")):
        registry.update({item[id_key]: id_key for item in session["context_graph"][collection]})
        declarations.extend(
            (item[id_key], id_key) for item in data.get(f"context_{collection}", [])
        )
    declarations.extend(
        (item["candidate_id"], "candidate_id") for item in data.get("candidates", [])
    )
    seen = set()
    for identity, kind in declarations:
        if identity in seen:
            raise InvalidProposal("Duplicate or cross-type entity ID declaration")
        seen.add(identity)
        if identity in registry:
            if registry[identity] != kind:
                raise InvalidProposal("Entity ID cannot change type")
        elif not identity.startswith("new:"):
            raise InvalidProposal(
                "New entities require new: temporary IDs; persistent IDs are server-assigned"
            )


def remap_new_ids(bundle: UpdateBundle | PlanBundle) -> dict:
    data = bundle.model_dump()
    mapping = {}

    def collect(value):
        if isinstance(value, dict):
            for key, val in value.items():
                if key in ENTITY_KEYS and isinstance(val, str) and val.startswith("new:"):
                    mapping.setdefault(val, new_id(key.removesuffix("_id")))
                collect(val)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    def replace(value, key=""):
        if isinstance(value, dict):
            return {k: replace(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [replace(v, key) for v in value]
        if isinstance(value, str) and (
            key in REFERENCE_KEYS or key.endswith("_ids") or key in {"supersedes", "source_refs"}
        ):
            if value.startswith("new:") and value not in mapping:
                raise InvalidProposal(f"Unresolved local reference: {value}")
            return mapping.get(value, value)
        return value

    collect(data)
    return replace(data)


def _upsert(existing, updates, key):
    result = deepcopy(existing)
    positions = {item[key]: i for i, item in enumerate(result)}
    seen = set()
    for item in updates:
        identity = item[key]
        if identity in seen:
            raise InvalidProposal(f"Duplicate proposed {key}")
        seen.add(identity)
        if identity in positions:
            result[positions[identity]] = deepcopy(item)
        else:
            positions[identity] = len(result)
            result.append(deepcopy(item))
    return result


def _require(ids, allowed, label):
    missing = set(ids) - set(allowed)
    if missing:
        raise InvalidProposal(f"Unknown {label} reference: {', '.join(sorted(missing))[:240]}")


def apply_bundle(
    session: dict, bundle: UpdateBundle | PlanBundle, *, planner=False
) -> tuple[dict, dict]:
    """Validate a proposal on a copy. A failure leaves the saved session untouched."""
    validate_declared_ids(session, bundle)
    data = remap_new_ids(bundle)
    patch = data["patch"]
    state = deepcopy(session)
    venture = state["venture"]
    prior_claims = {c["claim_id"]: c for c in venture["claims"]}
    if planner and patch["claims"]:
        raise InvalidProposal("Planner cannot introduce applicant claims")
    originals = {"application": state["application"], "team_context": state["team_context"]}
    originals.update(
        {t["turn_id"]: t["text"] for t in state["transcript"] if t["role"] == "founder"}
    )
    for claim in patch["claims"]:
        if claim["claim_id"] in prior_claims and claim != prior_claims[claim["claim_id"]]:
            raise InvalidProposal("Existing claims are immutable; append a linked correction")
        text = originals.get(claim["source_id"])
        if not text or not claim["quote"] or claim["quote"] not in text:
            raise InvalidProposal(
                "Claim quote is not an exact passage of its attributed applicant source"
            )
        expected_source = (
            claim["source_id"]
            if claim["source_id"] in {"application", "team_context"}
            else "interview"
        )
        if (
            claim["source_type"] != expected_source
            or claim["provenance"] != "founder_reported_unverified"
        ):
            raise InvalidProposal("Applicant evidence must remain attributed and unverified")
        _require(claim["supersedes"], prior_claims, "earlier claim")
        if claim["claim_id"] in claim["supersedes"]:
            raise InvalidProposal("A claim cannot supersede itself")
    for collection, key in (
        ("claims", "claim_id"),
        ("conditions", "condition_id"),
        ("hypotheses", "hypothesis_id"),
        ("opportunity_paths", "opportunity_id"),
    ):
        venture[collection] = _upsert(venture[collection], patch[collection], key)
    if patch["business"]:
        venture["business"] = _upsert(venture["business"], patch["business"], "name")
    if patch["classifications"]:
        venture["classifications"] = patch["classifications"]

    old_targets = {t["target_id"]: t for t in state["plan"]["targets"]}
    for target in patch["targets"]:
        old = old_targets.get(target["target_id"])
        contract = target["resolution_contract"]
        if not target["change_reason"].strip():
            raise InvalidProposal("Target update requires a reason")
        if old:
            before = old["resolution_contract"]

            # Coverage/claim updates do not change the adequacy definition.
            def definition(c):
                return {
                    **{
                        k: v
                        for k, v in c.items()
                        if k not in {"contract_version", "information_requirements"}
                    },
                    "information_requirements": [
                        {k: v for k, v in r.items() if k not in {"coverage", "linked_claim_ids"}}
                        for r in c["information_requirements"]
                    ],
                }

            if definition(before) != definition(contract):
                if contract["contract_version"] != before["contract_version"] + 1:
                    raise InvalidProposal(
                        "Changed resolution contract needs next version and reason"
                    )
                state["plan"]["contract_history"].append(
                    {
                        "target_id": target["target_id"],
                        "contract": before,
                        "reason": target["change_reason"],
                    }
                )
            elif contract["contract_version"] != before["contract_version"]:
                raise InvalidProposal("Contract version changed without a definition change")
            if old["disposition"] != "active" and target["disposition"] == "active":
                if not target["trigger_claim_ids"]:
                    raise InvalidProposal("Reopening requires new evidence or a correction trigger")
                new_claim_ids = set(c["claim_id"] for c in patch["claims"]) - set(prior_claims)
                # Planner may use the just-assessed latest founder turn.
                latest_turn = next(
                    (t["turn_id"] for t in reversed(state["transcript"]) if t["role"] == "founder"),
                    None,
                )
                new_claim_ids.update(
                    c["claim_id"] for c in venture["claims"] if c["source_id"] == latest_turn
                )
                if not set(target["trigger_claim_ids"]) & new_claim_ids:
                    raise InvalidProposal("Reopening needs material evidence from this update")
            if old["disposition"] != target["disposition"]:
                state["transitions"].append(
                    {
                        "target_id": target["target_id"],
                        "from": old["disposition"],
                        "to": target["disposition"],
                        "reason": target["change_reason"],
                        "trigger_claim_ids": target["trigger_claim_ids"],
                        "revision": state["revision"] + 1,
                    }
                )
        if target["disposition"] == "closed_for_now":
            if target["disposition_reason"] == "not_applicable":
                if target["coverage"] != "not_applicable":
                    raise InvalidProposal(
                        "Inapplicable closure must identify inapplicable coverage"
                    )
            elif target["disposition_reason"] == "adequately_characterized":
                if not contract["information_requirements"] or any(
                    r["coverage"] not in {"captured", "not_applicable"}
                    for r in contract["information_requirements"]
                ):
                    raise InvalidProposal(
                        "Incomplete/unavailable information cannot satisfy a contract"
                    )
                if target["coverage"] != "addressed":
                    raise InvalidProposal("Adequate closure requires addressed target coverage")
            else:
                raise InvalidProposal("Invalid closure reason")
        if target["disposition"] == "parked" and target["disposition_reason"] not in {
            "needs_external_evidence",
            "founder_unavailable_or_declined",
            "deferred_low_priority",
        }:
            raise InvalidProposal("Invalid parking reason")
    state["plan"]["targets"] = _upsert(state["plan"]["targets"], patch["targets"], "target_id")
    if patch["targets"] or patch["conditions"]:
        state["plan"]["revision"] += 1
        state["plan"]["change_reason"] = patch["change_reason"]
    state["criterion_map"] = _upsert(state["criterion_map"], patch["criterion_map"], "criterion_id")
    # Interpretive revisions and profile projections must be accepted together.
    changed_conditions = {
        c["condition_id"] for c in patch["conditions"] if c not in session["venture"]["conditions"]
    }
    affected_criteria = {
        cid
        for t in state["plan"]["targets"]
        if set(t["condition_ids"]) & changed_conditions
        for cid in t["criterion_ids"]
    }
    affected_criteria.update(
        cid
        for t in patch["targets"]
        if t != old_targets.get(t["target_id"])
        for cid in t["criterion_ids"]
    )
    affected_criteria.update(
        cid
        for t in patch["targets"]
        if t != old_targets.get(t["target_id"])
        for cid in old_targets.get(t["target_id"], {}).get("criterion_ids", [])
    )
    if not affected_criteria <= {cm["criterion_id"] for cm in patch["criterion_map"]}:
        raise InvalidProposal(
            "Changed conditions/targets require corresponding criterion-map updates"
        )
    if data.get("assessment"):
        state["assessment"] = data["assessment"]
        state["assessments"].append(data["assessment"])
    if planner:
        state["context_graph"]["nodes"] = _upsert(
            state["context_graph"]["nodes"], data["context_nodes"], "node_id"
        )
        state["context_graph"]["edges"] = _upsert(
            state["context_graph"]["edges"], data["context_edges"], "edge_id"
        )
    validate_state(state)
    state["investigation_graph"] = investigation_graph(state)
    return state, data


def validate_state(state):
    venture = state["venture"]
    claims = {c["claim_id"] for c in venture["claims"]}
    conditions = {c["condition_id"] for c in venture["conditions"]}
    hypotheses = {h["hypothesis_id"] for h in venture["hypotheses"]}
    targets = {t["target_id"] for t in state["plan"]["targets"]}
    criteria = {c["criterion_id"] for c in state["profile_snapshot"]["criteria"]}
    all_requirements = [
        r["requirement_id"]
        for t in state["plan"]["targets"]
        for r in t["resolution_contract"]["information_requirements"]
    ]
    if len(all_requirements) != len(set(all_requirements)):
        raise InvalidProposal("Information requirements must have globally unique IDs")
    if len(targets) > state["policy_snapshot"].get("max_targets", 12):
        raise InvalidProposal("Inquiry plan exceeded target bound")
    for claim in venture["claims"]:
        _require(claim["condition_ids"], conditions, "condition")
        _require(claim["supersedes"], claims, "claim")
    for condition in venture["conditions"]:
        _require(condition["claim_ids"], claims, "claim")
        if condition["status"] != "unknown" and not condition["claim_ids"]:
            raise InvalidProposal("Company condition judgment needs applicant evidence")
    for h in venture["hypotheses"]:
        _require(h["condition_ids"], conditions, "condition")
        _require(h["supporting_claim_ids"] + h["challenging_claim_ids"], claims, "claim")
    for p in venture["opportunity_paths"]:
        _require(p["condition_ids"], conditions, "condition")
        _require(p["claim_ids"], claims, "claim")
    for field in venture["business"]:
        _require(field["claim_ids"], claims, "claim")
    for target in state["plan"]["targets"]:
        _require(target["criterion_ids"], criteria, "profile criterion")
        _require(target["condition_ids"], conditions, "condition")
        _require(target["hypothesis_ids"], hypotheses, "hypothesis")
        _require(target["relevant_claim_ids"] + target["trigger_claim_ids"], claims, "claim")
        if not target["criterion_ids"] or not target["condition_ids"]:
            raise InvalidProposal("Each target needs a criterion and condition")
        for req in target["resolution_contract"]["information_requirements"]:
            _require(req["condition_ids"], target["condition_ids"], "target condition")
            _require(req["linked_claim_ids"], claims, "claim")
            if req["coverage"] in {"captured", "unavailable"} and not req["linked_claim_ids"]:
                raise InvalidProposal(
                    "Captured/unavailable information requires attributed evidence"
                )
    for cm in state["criterion_map"]:
        _require([cm["criterion_id"]], criteria, "profile criterion")
        _require(cm["target_ids"], targets, "target")
        _require(cm["condition_ids"], conditions, "condition")
        _require(cm["claim_ids"], claims, "claim")
    assessment = state.get("assessment")
    if assessment:
        _require(assessment["target_ids"], targets, "target")
        _require(assessment["claim_ids"], claims, "claim")
        for item in assessment["condition_relevance"]:
            _require([item["condition_id"]], conditions, "condition")
            _require(item["claim_ids"], claims, "claim")
        if assessment["turn_id"] not in {
            t["turn_id"] for t in state["transcript"] if t["role"] == "founder"
        }:
            raise InvalidProposal("Assessment is not attributed to a founder answer")
    validate_context_graph(state)


def validate_context_graph(state):
    graph = state["context_graph"]
    if len(graph["nodes"]) > state["policy_snapshot"].get("max_context_nodes", 30):
        raise InvalidProposal("Context graph exceeded bound")
    chunks = {c["chunk_id"] for lookup in state["lookups"] for c in lookup.get("chunks", [])}
    node_ids = {n["node_id"] for n in graph["nodes"]}
    target_ids = {t["target_id"] for t in state["plan"]["targets"]}
    condition_ids = {c["condition_id"] for c in state["venture"]["conditions"]}
    types = {
        **dict.fromkeys(node_ids, "context"),
        **dict.fromkeys(chunks, "source"),
        **dict.fromkeys(target_ids, "target"),
        **dict.fromkeys(condition_ids, "condition"),
    }
    allowed = {
        "depends_on": {("context", "context")},
        "distinguished_from": {("context", "context")},
        "supported_by_source": {("context", "source")},
        "informs_target": {("context", "target")},
        "informs_interpretation": {("context", "condition")},
    }
    for node in graph["nodes"]:
        _require(node["source_chunk_ids"], chunks, "retrieved passage")
        if node["basis"] != "model_inference" and not node["source_chunk_ids"]:
            raise InvalidProposal("Source-backed context requires actual passages")
    for edge in graph["edges"]:
        pair = (types.get(edge["source_id"]), types.get(edge["target_id"]))
        if pair not in allowed.get(edge["relation"], set()):
            raise InvalidProposal(
                "Invalid context edge type; guidance cannot support a company condition"
            )
        _require(edge["source_refs"], chunks, "retrieved passage")


def investigation_graph(state):
    nodes, edges = [], []

    def node(identity, kind):
        nodes.append({"id": identity, "type": kind})

    def edge(source, relation, target):
        edges.append(
            {
                "edge_id": f"{source}:{relation}:{target}",
                "source_id": source,
                "relation": relation,
                "target_id": target,
            }
        )

    for c in state["profile_snapshot"]["criteria"]:
        node(c["criterion_id"], "criterion")
    for c in state["venture"]["claims"]:
        node(c["claim_id"], "claim")
        for previous in c["supersedes"]:
            edge(c["claim_id"], "supersedes", previous)
    for c in state["venture"]["conditions"]:
        node(c["condition_id"], "condition")
    for assessment in state["assessments"]:
        for relevance in assessment["condition_relevance"]:
            if relevance["relation"] in {"supports", "challenges"}:
                for claim in relevance["claim_ids"]:
                    edge(claim, relevance["relation"], relevance["condition_id"])
    for h in state["venture"]["hypotheses"]:
        node(h["hypothesis_id"], "hypothesis")
        for condition in h["condition_ids"]:
            edge(h["hypothesis_id"], "requires", condition)
    for t in state["plan"]["targets"]:
        node(t["target_id"], "target")
        for criterion in t["criterion_ids"]:
            edge(t["target_id"], "addresses_criterion", criterion)
        for condition in t["condition_ids"]:
            edge(t["target_id"], "tests_condition", condition)
        for requirement in t["resolution_contract"]["information_requirements"]:
            node(requirement["requirement_id"], "information_requirement")
            edge(t["target_id"], "specifies_need", requirement["requirement_id"])
    return {"nodes": nodes, "edges": edges}


def validate_candidate(candidate: dict, state: dict):
    c = Candidate.model_validate(candidate).model_dump()
    if c["action"] == "finish":
        if c["inquiry_target_id"] or c["text"] or c["criterion_ids"] or c["condition_ids"]:
            raise InvalidProposal("Finish has no fictitious question or target")
        return c
    target = next(
        (t for t in state["plan"]["targets"] if t["target_id"] == c["inquiry_target_id"]), None
    )
    if not target or target["disposition"] != "active":
        raise InvalidProposal("Question requires an active target")
    if (
        not c["text"]
        or not c["condition_ids"]
        or not c["criterion_ids"]
        or not c["requirement_ids"]
    ):
        raise InvalidProposal(
            "Question is missing text or target/condition/criterion/requirement links"
        )
    _require(c["condition_ids"], target["condition_ids"], "target condition")
    _require(c["criterion_ids"], target["criterion_ids"], "target criterion")
    contract = target["resolution_contract"]
    _require(
        c["requirement_ids"],
        [r["requirement_id"] for r in contract["information_requirements"]],
        "information requirement",
    )
    if c["contract_version"] != contract["contract_version"]:
        raise InvalidProposal("Candidate refers to stale contract")
    chunks = {p["chunk_id"] for x in state["lookups"] for p in x.get("chunks", [])}
    _require(c["source_chunk_ids"], chunks, "retrieved passage")
    normalized = " ".join(c["text"].lower().split())
    if (
        any(
            " ".join(t["text"].lower().split()) == normalized
            for t in state["transcript"]
            if t["role"] == "interviewer"
        )
        and not c["repeat_justification"]
    ):
        raise InvalidProposal("Exact repeat requires a justification")
    return c


def candidate_sort_key(candidate: dict, criterion_order: list[str]) -> tuple:
    """Shared deterministic ordering for selection and its recorded explanation."""
    c = candidate
    rank = min(
        (criterion_order.index(cid) for cid in c["criterion_ids"]), default=len(criterion_order)
    )
    return (
        -int(c["blocking_ambiguity"] and c["answerability"] > 0),
        -c["mandate_relevance"],
        rank,
        -c["discrimination"],
        -c["answerability"],
        c["burden"],
        c["candidate_id"],
    )


def select_candidate(candidates: list[dict], state: dict, remaining_seconds: float | None):
    valid = [validate_candidate(c, state) for c in candidates]
    asks = [c for c in valid if c["action"] != "finish"]
    # Estimates are planning hints, not evidence about founder speaking speed.
    if remaining_seconds is not None:
        affordable = [c for c in asks if c["estimated_seconds"] <= remaining_seconds]
        asks = affordable
    order = state["profile_snapshot"]["question_priority_policy"]["criterion_order"]

    if asks:
        return sorted(asks, key=lambda c: candidate_sort_key(c, order))[0]
    return next((c for c in valid if c["action"] == "finish"), None)
