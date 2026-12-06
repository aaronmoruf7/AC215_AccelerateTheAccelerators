"""Opt-in Gemini investigation reasoning; no legacy provider behavior changes.

This adapter proposes actions and reviews evidence. The runner executes research,
checks references/budgets and saves accepted state. No recursive/automatic repair
or research call occurs here, and no model thought parts are requested or saved.
"""

import json
import re
from collections import Counter
from copy import deepcopy

from .consequential_review import build_review_obligations
from .google_provider import GoogleVertexProvider
from .investigation_models import EvidenceReview, LegacyEvidenceReview, StrategyDecision
from .models import PlanBundle
from .ports import ProviderError
from .provider_context import request_context
from .requirement_evidence import RequirementEvidenceAssessment, build_requirement_evidence_request
from .review_feedback import (
    project_review_feedback,
    review_field_contract,
    review_obligation_contract,
)
from .state import ENTITY_KEYS, REFERENCE_KEYS
from .structural_diagnostics import STRUCTURAL_RULES_VERSION, graph_writer_rules

OPERATIONS = {"initialize", "update", "refine", "strategy", "review", "assess_requirements"}
MAX_RESEARCH_RECORDS = 4
MAX_RECENT_EVENTS = 8
MAX_LOOKUPS = 6
MAX_SAVED_PASSAGES = 18
MAX_KNOWLEDGE_NEEDS = 6
MAX_EVIDENCE_PASSAGES = 64
MAX_EVIDENCE_CHARACTERS = 96000
INVESTIGATION_CONTEXT_VERSION = "consequential_evidence_v8"
STATE_FIELDS = (
    "session_id",
    "revision",
    "venture",
    "plan",
    "criterion_map",
    "context_graph",
    "assessment",
    "assessments",
    "pending_question",
    "prepared_question",
)


def _state_preview(value: dict) -> dict:
    return {key: deepcopy(value[key]) for key in STATE_FIELDS if key in value}


def _proposal_view(value: dict | None, *, include_preview=True) -> dict | None:
    if not value:
        return None
    kind = value.get("kind")
    fields = {
        "initialize": {"patch", "assessment", "knowledge_needs"},
        "update": {"patch", "assessment", "knowledge_needs"},
        "refine": {"patch", "context_nodes", "context_edges", "candidates"},
        "strategy": set(StrategyDecision.model_fields),
    }.get(kind)
    if fields is None:
        raise ProviderError("Unknown investigation proposal kind; no live request was made.")
    bundle = value.get("bundle") or {}
    if hasattr(bundle, "model_dump"):
        bundle = bundle.model_dump()
    result = {
        "kind": kind,
        "bundle": {key: deepcopy(item) for key, item in bundle.items() if key in fields},
    }
    if include_preview and isinstance(value.get("preview"), dict):
        result["preview"] = _state_preview(value["preview"])
    if "review_obligations" in value:
        result["review_obligations"] = deepcopy(value["review_obligations"])
    if "requirement_assessment" in value:
        result["requirement_assessment"] = deepcopy(value["requirement_assessment"])
    if "review_scope" in value:
        result["review_scope"] = deepcopy(value["review_scope"])
    return result


def _review_feedback(value):
    if not isinstance(value, dict):
        return None
    return project_review_feedback({
        key: deepcopy(value[key])
        for key in ("verdict", "summary", "issues", "additional_issues", "supports", "stage", "message")
        if key in value
    })


def _deduplicate_review_claims(proposal: dict) -> list[dict]:
    """Keep exact claim text once across consequential obligations on the wire.

    Stored obligations retain their complete evidence for replay/validation.
    This request-local projection does not truncate required evidence.
    """
    claims = {}
    for obligation in proposal.get("review_obligations", []):
        evidence = obligation.pop("evidence", [])
        obligation["evidence_ids"] = []
        for claim in evidence:
            identity = claim["claim_id"]
            if identity in claims and claims[identity] != claim:
                raise ProviderError("Conflicting review evidence records; no live request was made.")
            claims[identity] = deepcopy(claim)
            obligation["evidence_ids"].append(identity)
    return list(claims.values())


def _repair_reference_map(session: dict, pending: dict) -> dict[str, str]:
    """Invert only a proven original→canonical bundle remap, never label-match.

    The quarantined canonical IDs are not accepted entities. A repair must use
    its original temporary namespace while retaining already accepted IDs.
    """
    original, canonical = pending.get("bundle"), pending.get("accepted")
    if not isinstance(original, dict) or not isinstance(canonical, dict):
        return {}
    forward = {}

    def pair(left, right):
        if isinstance(left, dict) and isinstance(right, dict) and left.keys() == right.keys():
            for key, value in left.items():
                other = right[key]
                if key in ENTITY_KEYS and isinstance(value, str) and value.startswith("new:"):
                    if not isinstance(other, str) or other.startswith("new:"):
                        raise ValueError
                    if value in forward and forward[value] != other:
                        raise ValueError
                    forward[value] = other
                pair(value, other)
        elif isinstance(left, list) and isinstance(right, list) and len(left) == len(right):
            for value, other in zip(left, right, strict=True):
                pair(value, other)
        elif isinstance(left, (dict, list)) or isinstance(right, (dict, list)):
            raise ValueError

    def rebind(value, key=""):
        if isinstance(value, dict):
            return {name: rebind(item, name) for name, item in value.items()}
        if isinstance(value, list):
            return [rebind(item, key) for item in value]
        if isinstance(value, str) and (
            key in REFERENCE_KEYS or key.endswith("_ids") or key in {"supersedes", "source_refs"}
        ):
            return forward.get(value, value)
        return value

    accepted_ids = set()

    def collect(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ENTITY_KEYS and isinstance(item, str):
                    accepted_ids.add(item)
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    try:
        pair(original, canonical)
        collect(_state_preview(session))
        if (len(set(forward.values())) != len(forward)
                or accepted_ids.intersection(forward.values())
                or rebind(original) != canonical):
            raise ValueError
    except (ValueError, TypeError, KeyError) as exc:
        raise ProviderError("Cannot establish a unique repair reference namespace from the saved bundles; no model call was made.") from exc
    return {canonical_id: original_id for original_id, canonical_id in forward.items()}


def _rebind_repair_view(value, mapping: dict[str, str]):
    """Rewrite generated references only; never change source quotations/text."""
    if not mapping:
        return deepcopy(value)
    alternatives = "|".join(re.escape(identity) for identity in sorted(mapping, key=len, reverse=True))
    pattern = re.compile(r"(?<![\w:/.-])(?:" + alternatives + r")(?![\w:/-]|\.[\w])")
    prose_fields = {"summary", "issue", "required_change", "explanation", "required_observation",
                    "observed_evidence", "remaining_gap", "message"}

    def visit(item, key=""):
        if isinstance(item, dict):
            return {name: visit(child, name) for name, child in item.items()}
        if isinstance(item, list):
            return [visit(child, key) for child in item]
        if isinstance(item, str):
            if key in REFERENCE_KEYS or key.endswith("_ids") or key in {"record_id", "supersedes", "source_refs"}:
                return mapping.get(item, item)
            if key in prose_fields:
                matches = list(pattern.finditer(item))
                spans = {(match.start(), match.end()) for match in matches}
                if any((match.start(), match.end()) not in spans
                       for identity in mapping for match in re.finditer(re.escape(identity), item)):
                    raise ProviderError("A generated repair reference is ambiguous; no model call was made.")
                return pattern.sub(lambda match: mapping[match.group()], item)
        return deepcopy(item)

    return visit(value)


def _compact_records(value: dict) -> dict:
    """Losslessly share repeated record bodies; obligations/quotes are not cut.

    Only equal structured values are interned, not source strings or judgments.
    References are request encoding, never IDs for a domain record or evidence.
    """
    counts, originals = Counter(), {}

    def signature(item):
        if not isinstance(item, dict) or "context_ref" in item:
            return None
        # Obligation metadata stays inline. Full records and nested contracts
        # can repeat across preview, obligations and the original repair patch.
        if not (set(item).intersection(ENTITY_KEYS | {"criterion_id", "name"})
                or "information_requirements" in item):
            return None
        serialized = json.dumps(item, ensure_ascii=False, sort_keys=True)
        return serialized if len(serialized) >= 180 else None

    def collect(item):
        key = signature(item)
        if key:
            counts[key] += 1
            originals.setdefault(key, item)
        if isinstance(item, dict):
            for child in item.values():
                collect(child)
        elif isinstance(item, list):
            for child in item:
                collect(child)

    collect(value)
    identities = {key: f"context_record_{index + 1}" for index, key in
                  enumerate(key for key, count in counts.items() if count > 1)}
    if not identities:
        return value

    def encode(item, root=False):
        key = signature(item)
        if not root and key in identities:
            return {"context_ref": identities[key]}
        if isinstance(item, dict):
            return {name: encode(child) for name, child in item.items()}
        if isinstance(item, list):
            return [encode(child) for child in item]
        return deepcopy(item)

    result = encode(value)
    result["context_records"] = {identity: encode(originals[key], root=True)
                                 for key, identity in identities.items()}
    result["context_encoding"] = {
        "version": "shared_records_v1",
        "instruction": "An object containing only context_ref stands for the complete object at context_records[context_ref]. Resolve it wherever it appears, including nested contracts and obligation before/after fields. This is lossless sharing: all obligations, fields and exact evidence are present. context_record_* values are transport references, NEVER record IDs or citation IDs; use the real IDs inside the resolved records. Output the original response schema, not this request encoding.",
    }
    return result


def _passage_view(passage: dict, session_id: str | None) -> dict | None:
    owner = passage.get("session_id")
    if owner is not None and owner != session_id:
        return None
    if passage.get("scope") == "venture_private" and (not session_id or owner != session_id):
        return None
    if not isinstance(passage.get("chunk_id"), str) or not passage["chunk_id"]:
        return None
    row = {
        key: deepcopy(passage[key])
        for key in (
            "chunk_id",
            "source_id",
            "source_ids",
            "session_id",
            "title",
            "text",
            "scope",
            "original_or_derived",
            "retrieval_mode",
            "provenance",
            "retrieved_at",
            "source_role",
            "access_date",
            "publication_date",
            "parent_source_ids",
            "interpretation_limit",
            "research_id",
            "limitations",
        )
        if key in passage
    }
    if passage.get("sources"):
        row["sources"] = [
            {key: source[key] for key in ("source_id", "title") if key in source}
            for source in passage["sources"]
        ]
    return row


def _lookup_view(session: dict) -> list[dict]:
    result = []
    session_id = session.get("session_id")
    for lookup in reversed(session.get("lookups", [])[-MAX_LOOKUPS:]):
        owner = (lookup.get("filters") or {}).get("session_id")
        if owner is not None and owner != session_id:
            continue
        row = {
            key: deepcopy(lookup[key])
            for key in (
                "route",
                "query",
                "reason",
                "revision",
                "gap",
                "corpus_release_id",
                "corpus_release_digest",
            )
            if key in lookup
        }
        row["chunk_ids"] = []
        for passage in lookup.get("chunks", []):
            item = _passage_view(passage, session_id)
            if item is not None:
                row["chunk_ids"].append(item["chunk_id"])
        result.append(row)
    return list(reversed(result))


def _citation_ids(value) -> list[str]:
    """Typed source links in record order; ordinary prose is not a citation."""
    result = []

    def visit(item):
        if isinstance(item, dict):
            for key, child in item.items():
                if key in {"source_chunk_ids", "source_refs"} and isinstance(child, list):
                    result.extend(identity for identity in child if isinstance(identity, str))
                elif (
                    key == "target_id"
                    and item.get("relation") == "supported_by_source"
                    and isinstance(child, str)
                ):
                    result.append(child)
                else:
                    visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)

    visit(value)
    return list(dict.fromkeys(result))


def _evidence_for_call(session: dict, operation: str, extra: dict) -> tuple[list[dict], dict]:
    """One evidence body, with complete mandatory citations before background."""
    session_id = session.get("session_id")
    available, background = {}, []
    for lookup in session.get("lookups", []):
        owner = (lookup.get("filters") or {}).get("session_id")
        if owner is not None and owner != session_id:
            continue
        for raw in lookup.get("chunks", []):
            row = _passage_view(raw, session_id)
            if row is not None:
                available[row["chunk_id"]] = row
        # Most recent lookup is optional-background priority, source order intact.
        background = [
            p["chunk_id"]
            for p in lookup.get("chunks", [])
            if _passage_view(p, session_id) is not None
        ] + background
    current_ids = []
    for raw in extra.get("retrieved_passages", []):
        row = _passage_view(raw, session_id)
        if row is not None:
            available[row["chunk_id"]] = row
            current_ids.append(row["chunk_id"])
    if operation == "review":
        required = _citation_ids(extra.get("proposal", {}))
    else:
        required = _citation_ids(session.get("context_graph", {}))
        pending = (session.get("investigation") or {}).get("pending") or {}
        required += _citation_ids(pending.get("bundle", {}))
        if operation == "refine":
            required = current_ids + required
    required = list(dict.fromkeys(required))
    if any(identity not in available for identity in required):
        raise ProviderError(
            "A cited passage is not available to this session; no review/model call was made."
        )
    selected = [available[identity] for identity in required]
    if any(not isinstance(row.get("text"), str) or not row["text"] for row in selected):
        raise ProviderError(
            "A cited passage has no available source text; no review/model call was made."
        )
    size = len(json.dumps(selected, ensure_ascii=False))
    if len(selected) > MAX_EVIDENCE_PASSAGES or size > MAX_EVIDENCE_CHARACTERS:
        raise ProviderError(
            "Required cited evidence exceeds the safe request context bound; narrow the proposal before retrying. No model call was made."
        )
    selected_ids = set(required)
    optional_count = 0
    for identity in dict.fromkeys(current_ids + background):
        if identity in selected_ids or optional_count >= MAX_SAVED_PASSAGES:
            continue
        row = available[identity]
        if not isinstance(row.get("text"), str) or not row["text"]:
            continue
        added_size = len(json.dumps(row, ensure_ascii=False)) + 2
        if len(selected) >= MAX_EVIDENCE_PASSAGES or size + added_size > MAX_EVIDENCE_CHARACTERS:
            continue
        selected.append(row)
        selected_ids.add(identity)
        size += added_size
        optional_count += 1
    return selected, {
        "version": INVESTIGATION_CONTEXT_VERSION,
        "mandatory_chunk_ids": required,
        "included_passage_count": len(selected),
        "available_passages_omitted": len(set(available) - selected_ids),
        "limit_passages": MAX_EVIDENCE_PASSAGES,
        "limit_characters": MAX_EVIDENCE_CHARACTERS,
        "basis": "Stored original or derived passage text; citation existence does not establish entailment.",
    }


def _event_view(event: dict) -> dict:
    row = {
        key: deepcopy(event[key])
        for key in (
            "event_id",
            "kind",
            "cycle",
            "revision",
            "timestamp",
            "status",
            "stage",
        )
        if key in event
    }
    fields = {
        "strategy": set(StrategyDecision.model_fields),
        "research": {"research_id", "query", "grounding_status", "passage_count"},
        "retrieval": {"query", "route", "chunk_ids", "result"},
        "accepted": {"kind", "change_reason"},
        "review": {"proposal_kind", "verdict", "summary", "issues", "supports", "checks"},
        "proposal": {"kind", "status"},
        "budget": {"reason"},
        "required_transition": {"source", "action", "rule", "reason"},
    }.get(event.get("kind"), set())
    row["data"] = {
        key: deepcopy(value) for key, value in (event.get("data") or {}).items() if key in fields
    }
    return row


def _research_view(records: list[dict], session_id: str | None) -> list[dict]:
    result = []
    for record in records[-MAX_RESEARCH_RECORDS:]:
        if record.get("session_id") not in {None, session_id}:
            continue
        item = {
            key: deepcopy(record[key])
            for key in (
                "research_id",
                "query",
                "expected_information",
                "retrieved_at",
                "status",
                "grounding_status",
                "limitations",
                "target_ids",
                "condition_ids",
                "action",
            )
            if key in record
        }
        item["basis"] = (
            "Generated grounded segments are available in retrieved_passages; not webpage quotations or applicant proof."
        )
        item["sources"] = [
            {
                key: deepcopy(source[key])
                for key in (
                    "source_id",
                    "title",
                )
                if key in source
            }
            for source in record.get("sources", [])[:12]
        ]
        item["passage_ids"] = []
        for passage in record.get("passages", []):
            row = _passage_view(passage, session_id)
            if row is not None:
                item["passage_ids"].append(row["chunk_id"])
        result.append(item)
    return result


def investigation_context(session: dict) -> dict:
    """Bounded task context; omit raw search HTML, runtime and whole event history."""
    value = session.get("investigation") or {}
    result = {
        key: deepcopy(value[key])
        for key in (
            "engine",
            "version",
            "cycle",
            "phase",
            "limits",
            "budget",
            "allowed_actions",
            "context_pending",
        )
        if key in value
    }
    result["research"] = _research_view(value.get("research", []), session.get("session_id"))
    result["research_records_omitted"] = max(
        0, len(value.get("research", [])) - MAX_RESEARCH_RECORDS
    )
    result["lookups"] = _lookup_view(session)
    result["knowledge_needs"] = []
    for need in session.get("knowledge_needs", [])[:MAX_KNOWLEDGE_NEEDS]:
        row = {
            key: deepcopy(need[key])
            for key in (
                "route",
                "query",
                "expected_use",
                "reason",
                "target_ids",
                "condition_ids",
            )
            if key in need
        }
        for key in ("query", "expected_use", "reason"):
            if isinstance(row.get(key), str) and len(row[key]) > 2000:
                row[key] = row[key][:2000]
                row["context_truncated"] = True
        result["knowledge_needs"].append(row)
    result["events"] = [
        _event_view(event) for event in value.get("events", [])[-MAX_RECENT_EVENTS:]
    ]
    result["pending"] = _proposal_view(value.get("pending"), include_preview=False)
    result["review_feedback"] = _review_feedback(value.get("review_feedback"))
    result["context_limits"] = {
        "research_records": MAX_RESEARCH_RECORDS,
        "events": MAX_RECENT_EVENTS,
        "lookups": MAX_LOOKUPS,
        "saved_lookup_passages": MAX_SAVED_PASSAGES,
        "knowledge_needs": MAX_KNOWLEDGE_NEEDS,
    }
    return result


class InvestigationProvider(GoogleVertexProvider):
    """Pinned prompts and Gemini transport, with an optional explicit review model.

    Review defaults to the planner model in a separate request. Neither separate
    requests nor a configured alternate reviewer independently verify evidence.
    """

    def _call(self, session, operation, schema, extra=None):
        # Preflight/context errors can occur before the transport resets metadata.
        # A reused adapter must never attribute an earlier request's usage here.
        self.last_call = {
            "operation": operation,
            "engine": "investigation_v1",
            "investigation_context_version": INVESTIGATION_CONTEXT_VERSION,
        }
        if operation not in OPERATIONS:
            raise ProviderError("Investigation mode uses refine/strategy instead of legacy plan.")
        prepared = deepcopy(session)
        prompts = prepared.get("prompts_snapshot") or {}
        common_name = "investigation_common.txt"
        if operation == "review" and prompts.get("investigation_review_common.txt"):
            common_name = "investigation_review_common.txt"
        if operation == "assess_requirements":
            common_name = "investigation_evidence_common.txt"
        # Old snapshots remain pinned to their original common instructions;
        # new sessions separate semantic review from proposal-authoring rules.
        common = prompts.get(common_name)
        stage = prompts.get(f"investigation_{operation}.txt")
        if not common or not stage:
            raise ProviderError(
                f"Session lacks pinned investigation common/{operation} prompts; prepare a new investigation session."
            )
        prepared["prompts_snapshot"] = {"common.txt": common, f"{operation}.txt": stage}
        runtime = deepcopy(prepared.get("runtime_snapshot") or self.runtime)
        # The inherited transport uses updater_model outside operation='plan'.
        # Select the pinned planner for the new planning/review operations on a
        # request-local copy; never rewrite session runtime snapshots.
        if operation in {"refine", "strategy", "review", "assess_requirements"}:
            runtime["updater_model"] = runtime["planner_model"]
        if operation in {"review", "assess_requirements"} and runtime.get("reviewer_model"):
            runtime["updater_model"] = runtime["reviewer_model"]
        if operation == "review" and runtime.get("reviewer_reasoning_effort"):
            runtime["reasoning_effort"] = runtime["reviewer_reasoning_effort"]
        prepared["runtime_snapshot"] = runtime
        if operation == "assess_requirements":
            # Only immutable source text + the information need enter this call.
            # In particular no full state, proposed status, prior review, graph
            # interpretations, retrieval opinions or previous answers' summaries.
            prepared = {key: prepared[key] for key in (
                "session_id", "revision", "prompts_snapshot", "runtime_snapshot",
            ) if key in prepared}
            try:
                return super()._call(prepared, operation, schema, extra)
            finally:
                self.last_call.update({
                    "engine": "investigation_v1", "prompt_family": "investigation_v1",
                    "investigation_context_version": INVESTIGATION_CONTEXT_VERSION,
                    "common_prompt": common_name, "model_role": "requirement_assessor",
                    "reviewer_model_override": bool(runtime.get("reviewer_model")),
                    "review_limitation": "Source-only model judgment; not independent evidence verification.",
                })
        context = investigation_context(session)
        if operation == "review":
            # The runner supplies a canonical, remapped proposal for review.
            # Its pending copy may still contain original new:* identifiers for
            # repair. Do not expose two competing namespaces to the reviewer.
            context["pending"] = None
            # A new review evaluates this canonical proposal, not the verdict
            # on a rejected predecessor. Keep only machine citation-repair
            # feedback when re-reviewing the very same pending review output.
            inv = session.get("investigation") or {}
            pending = inv.get("pending") or {}
            last_review = next(
                (
                    event
                    for event in reversed(inv.get("events", []))
                    if event.get("kind") == "review"
                ),
                {},
            )
            marker = last_review.get("data") or {}
            citation_retry = (
                pending.get("review") is not None
                and marker.get("reviewer") in {"citation_validator", "consequential_validator"}
                and marker.get("proposal_kind") == pending.get("kind")
                and (inv.get("review_feedback") or {}).get("summary")
                in {"Reviewer citation validation failed", "Consequential review incomplete"}
            )
            if not citation_retry:
                context["review_feedback"] = None
            context["events"] = [
                event for event in context["events"] if event.get("kind") != "review"
            ]
            prepared["validation_feedback"] = None
        extra = dict(extra or {})
        review_scope = (extra.get("proposal") or {}).get("review_scope") if operation == "review" else None
        evidence, evidence_context = _evidence_for_call(session, operation, extra)
        extra.pop("retrieved_passages", None)
        pending = (session.get("investigation") or {}).get("pending") or {}
        repairing = operation in {"initialize", "update", "refine", "strategy"} and bool(context.get("pending"))
        if repairing:
            mapping = _repair_reference_map(session, pending)
            context["pending"] = _rebind_repair_view(context["pending"], mapping)
            context["review_feedback"] = _rebind_repair_view(context["review_feedback"], mapping)
            if context["review_feedback"] is not None:
                checks = (pending.get("review") or {}).get("checks", [])
                context["review_feedback"]["checks"] = _rebind_repair_view(
                    [check for check in checks if check.get("verdict") != "pass"], mapping)
                context["review_feedback"]["passed_checks_omitted"] = sum(
                    check.get("verdict") == "pass" for check in checks)
            # Historical review bodies duplicate the current feedback, can use
            # rejected namespaces, and should not anchor a repaired judgment.
            for event in context["events"]:
                if event.get("kind") == "review":
                    event["data"] = {key: value for key, value in event.get("data", {}).items()
                                     if key in {"proposal_kind", "verdict"}}
            if context["pending"].get("review_obligations"):
                extra["repair_evidence"] = _deduplicate_review_claims(context["pending"])
            extra["repair_context"] = {
                "field_contract": review_field_contract(),
                "reference_namespace": "original_proposal_with_accepted_ids_preserved",
                "rebound_unaccepted_records": len(mapping),
                "instruction": "investigation.pending.bundle is the original unaccepted proposal to repair. Its consequential obligations, requirement assessment and current actionable feedback use that SAME proposal namespace; existing accepted IDs remain unchanged. All obligations are retained; exact attributed obligation evidence is in repair_evidence. Historical passing review explanations are omitted, not new judgments. Correct the current issues without changing supported meaning. A requirement assessor's unavailable judgment does not require unavailable coverage: an unasked/unreported topic may remain unexplored; unavailable coverage requires an attributed report of absence or inability.",
            }
        if operation == "review" and runtime.get("investigation_review_contract") == "consequential_v1":
            proposal = extra.get("proposal") or {}
            for obligation in proposal.get("review_obligations", []):
                obligation["response_contract"] = review_obligation_contract(obligation)
            extra["review_evidence"] = _deduplicate_review_claims(proposal)
            if proposal.get("kind") != "strategy":
                # Keep one complete proposed state plus the obligations' exact
                # before/after records. The full old graph and sparse patch
                # otherwise repeat the same assertions several times.
                for key in ("venture", "plan", "criterion_map", "context_graph", "investigation_graph",
                            "assessment", "assessments"):
                    prepared.pop(key, None)
                proposal.pop("bundle", None)
            else:
                prepared.pop("investigation_graph", None)
            context["events"] = []
            extra["review_contract"] = {
                "version": "consequential_v1",
                "field_contract": review_field_contract(),
                "instruction": "Check every review_obligation exactly once. Proposed state is in proposal.preview; before values are in obligations. Exact attributed claims and active/historical flags are in review_evidence, keyed by the obligations' evidence_ids; public passages are in retrieved_passages. Evidence sufficiency, business direction and interview attention are independent. An assessor's unavailable judgment does NOT mandate unavailable coverage: unexplored is allowed for an unasked/unreported topic; unavailable coverage requires an attributed report of absence or inability. A passed reference check is not semantic approval.",
            }
            if review_scope:
                extra["accepted_state"] = _state_preview(session)
                extra["review_contract"]["scope"] = deepcopy(review_scope)
                extra["review_contract"]["instruction"] += (
                    " This call reviews ONLY the explicitly supplied batch obligations. "
                    "The complete accepted_state and proposal.preview remain available to check contradictions. "
                    "Return no checks for obligations outside this batch. A batch verdict is not whole-proposal approval; "
                    "every original obligation must pass the runner's complete aggregate gate."
                )
        payload = {
            **extra,
            "retrieved_passages": evidence,
            "evidence_context": evidence_context,
            "investigation": context,
        }
        if operation in {"initialize", "update", "refine"}:
            payload["structural_rules"] = graph_writer_rules()
        projection = {}
        if repairing or (operation == "review" and runtime.get("investigation_review_contract") == "consequential_v1"):
            # Encode the whole request together so repeated records in the
            # original bundle, canonical preview and obligations share one body.
            _, complete = request_context(prepared, operation, payload)
            payload = _compact_records(complete)
            projection = {"context_unshared_characters": len(json.dumps(complete, ensure_ascii=False)),
                          "context_record_count": len(payload.get("context_records", {})),
                          "context_record_encoding": "shared_records_v1"}
            prepared = {key: prepared[key] for key in (
                "session_id", "revision", "prompts_snapshot", "runtime_snapshot", "lookups",
            ) if key in prepared}
        try:
            return super()._call(prepared, operation, schema, payload)
        finally:
            self.last_call.update(
                {
                    "engine": "investigation_v1",
                    "prompt_family": "investigation_v1",
                    "investigation_context_version": INVESTIGATION_CONTEXT_VERSION,
                    "common_prompt": common_name,
                    "model_role": "updater" if operation in {"initialize", "update"} else "planner",
                    **projection,
                }
            )
            if operation == "review":
                if review_scope:
                    self.last_call.update({
                        "review_batch_index": review_scope["batch_index"],
                        "review_batch_count": review_scope["batch_count"],
                        "review_batch_obligation_count": review_scope["obligation_count"],
                        "review_total_obligation_count": review_scope["total_obligation_count"],
                        "review_proposal_digest": review_scope["proposal_digest"],
                    })
                self.last_call["model_role"] = (
                    "reviewer" if runtime.get("reviewer_model") else "planner"
                )
                self.last_call["reviewer_model_override"] = bool(runtime.get("reviewer_model"))
                self.last_call["reviewer_reasoning_effort_override"] = bool(runtime.get("reviewer_reasoning_effort"))
                self.last_call["review_limitation"] = (
                    "Separate model request; not independent evidence verification."
                )
            if operation in {"initialize", "update", "refine"}:
                self.last_call["structural_rules_version"] = STRUCTURAL_RULES_VERSION

    def refine(self, session: dict, passages: list[dict]) -> PlanBundle:
        result = self._call(session, "refine", PlanBundle, {"retrieved_passages": passages})
        if result.candidates:
            raise ProviderError(
                "Refinement must not select questions; return candidates=[] and use strategy separately."
            )
        return result

    def strategy(self, session: dict) -> StrategyDecision:
        return self._call(session, "strategy", StrategyDecision)

    def assess_requirements(self, session: dict, proposal: dict) -> RequirementEvidenceAssessment:
        self.last_call = {"operation": "assess_requirements", "engine": "investigation_v1",
                          "investigation_context_version": INVESTIGATION_CONTEXT_VERSION}
        try:
            request = build_requirement_evidence_request(session, proposal)
        except (KeyError, ValueError) as exc:
            raise ProviderError("Requirement assessment needs complete canonical requirements and source evidence; no live request was made.") from exc
        payload = {"requirement_evidence": request}
        feedback = ((session.get("investigation") or {}).get("pending") or {}).get("assessment_feedback")
        if feedback:
            # Machine completeness/citation feedback only, never a rejected
            # semantic opinion or an instruction to reach a favorable label.
            payload["assessment_validation_feedback"] = deepcopy(feedback)
        return self._call(session, "assess_requirements", RequirementEvidenceAssessment, payload)

    def review(self, session: dict, proposal: dict) -> EvidenceReview:
        # Caller contract: the runner already validated and remapped the proposal.
        # This metadata says nothing about semantic correctness or entailment.
        strict = session.get("runtime_snapshot", {}).get("investigation_review_contract") == "consequential_v1"
        proposal = deepcopy(proposal)
        if strict and "review_obligations" not in proposal:
            self.last_call = {"operation": "review", "engine": "investigation_v1",
                              "investigation_context_version": INVESTIGATION_CONTEXT_VERSION}
            try:
                proposal["review_obligations"] = build_review_obligations(session, proposal)
            except (KeyError, ValueError) as exc:
                raise ProviderError("Consequential review requires a complete canonical proposal preview; no live request was made.") from exc
        return self._call(
            session,
            "review",
            EvidenceReview if strict else LegacyEvidenceReview,
            {
                "structural_validation": {
                    "schema_passed": True,
                    "references_passed": True,
                    "canonical_ids": "server_assigned",
                    "semantic_entailment": "not_validated",
                    "source": "Runner checks before review; caller supplies the canonical validated proposal.",
                },
                "proposal": _proposal_view(proposal),
            },
        )
