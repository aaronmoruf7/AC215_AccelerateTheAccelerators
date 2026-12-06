"""Evidence-linked explanations projected from saved revisions, with no model call.

Interpretations are the application's recorded justifications. They are not a
reconstruction of private model reasoning or a claim that cited evidence is true.
"""

from copy import deepcopy

from .state import candidate_sort_key

KINDS = {"question", "answer", "target", "finish"}
LIMITS = [
    "This explanation uses the saved evidence and explicit justifications at the displayed revision. It makes no new model call.",
    "Enough information to characterize a target does not mean a favorable result or independently verified evidence.",
    "Evidence coverage, recorded business findings, and interview attention are separate. Parking or moving on does not supply missing evidence.",
    "Founder statements remain attributed reports. Hypotheses are conditional interpretations; source context does not verify the venture.",
    "Later answers and corrections are not included in a historical explanation. Inspect the latest review for the current state.",
]


def target_axes(target, state):
    """Label three saved dimensions without deriving a venture score or decision."""
    requirements = target.get("resolution_contract", {}).get("information_requirements", [])
    claims = {c["claim_id"]: c for c in state.get("venture", {}).get("claims", [])}
    superseded = {cid for c in claims.values() for cid in c.get("supersedes", [])}
    active_ids = claims.keys() - superseded
    requirements = [{**r, "evidence_current": bool(r.get("linked_claim_ids"))
                     and set(r["linked_claim_ids"]) <= active_ids} for r in requirements]
    unresolved = [r for r in requirements if r.get("coverage") not in {"captured", "not_applicable"}
                  or (r.get("coverage") == "captured" and not r["evidence_current"])]
    condition_ids = set(target.get("condition_ids", [])) | {cid for r in requirements for cid in r.get("condition_ids", [])}
    conditions = [c for c in state.get("venture", {}).get("conditions", []) if c["condition_id"] in condition_ids]
    disposition = target.get("disposition", "active")
    return deepcopy({
        "target_id": target["target_id"], "question": target.get("case_specific_question", target["target_id"]),
        "basis": "recorded_state",
        "evidence": {
            "coverage": target.get("coverage", "unexplored"),
            "requirements": requirements, "unresolved_requirements": unresolved,
            "remaining_gaps": target.get("remaining_gaps", []),
            "qualification": "Captured describes requested information, not a favorable business finding. Unavailable information remains a gap even after the interview moves on.",
        },
        "business_finding": {
            "conditions": [{**c, "evidence_current": bool(c.get("claim_ids"))
                            and set(c["claim_ids"]) <= active_ids}
                           for c in conditions],
            "qualification": "These are recorded interpretations of specific propositions. Unknown is not adverse; support for a negative proposition is not favorable. Historical or missing evidence links require review.",
        },
        "interview_attention": {
            "disposition": disposition,
            "label": {"active": "Continue investigating", "closed_for_now": "Move on for now",
                      "parked": "Parked; attention moved on"}.get(disposition, disposition),
            "reason": target.get("disposition_reason", ""),
            "reopening_triggers": target.get("reopening_triggers") or target.get("resolution_contract", {}).get("reopening_triggers", []),
            "qualification": "Attention describes what the interview does next. It does not establish evidence sufficiency or business merit.",
        },
    })


def _targets(state):
    return state.get("plan", {}).get("targets", [])


def _find(rows, field, value):
    return next((r for r in rows if r.get(field) == value), None)


def _first(states, predicate):
    for index, state in enumerate(states):
        record = predicate(state)
        if record is not None:
            return state, record, states[index - 1] if index else None
    raise ValueError("The requested record has no archived explanation in this session")


def _question_decision(states, record_id):
    if record_id is None:
        decisions = states[-1].get("decisions", [])
        if not decisions:
            raise ValueError("No question selection has been recorded yet")
        record_id = decisions[-1]["decision_id"]
    for state in states:
        decision = _find(state.get("decisions", []), "decision_id", record_id)
        if decision:
            return decision["decision_id"], None
        event = _find(state.get("transcript", []), "question_id", record_id)
        if event and event.get("role") == "interviewer" and event.get("decision_id"):
            return event["decision_id"], event
        # Older sessions predate explicit question -> decision links. The saved
        # pending question still contains its unique server-assigned candidate ID.
        question = state.get("pending_question")
        if question and question.get("question_id") == record_id:
            for decision in state.get("decisions", []):
                if (decision.get("selected") or {}).get("candidate_id") == question.get("candidate_id"):
                    return decision["decision_id"], question
    raise ValueError("Question or decision not found in this session's saved history")


def _selection(decision, state):
    result = deepcopy(decision)
    if decision.get("selector") == "gemini_strategy_v1":
        result["selection_policy"] = {
            "selector": "gemini_strategy_v1",
            "rules": ["Gemini selected this action and question from the saved evidence and graph.",
                      "Evidence review and structural/budget checks passed before release."],
            "alternatives": deepcopy(decision.get("alternatives", [])),
            "limits": "Recorded justification only; no deterministic rank or calibrated quality score is inferred.",
        }
        return result
    if decision.get("selector") != "deterministic_ordinal_v1":
        result["selection_policy"] = {
            "selector": decision.get("selector"),
            "limits": "This selector's ranking explanation is unavailable. Recorded candidates and selection are shown without reconstructing its policy.",
        }
        return result
    order = state["profile_snapshot"]["question_priority_policy"]["criterion_order"]
    remaining = decision.get("remaining_seconds")
    asks = [c for c in decision["candidates"] if c["action"] != "finish"]
    affordable = [c for c in asks if remaining is None or c["estimated_seconds"] <= remaining]
    ranked = sorted(affordable, key=lambda c: candidate_sort_key(c, order))
    selected_id = (decision.get("selected") or {}).get("candidate_id")
    result["selection_policy"] = {
        "selector": decision.get("selector"),
        "criterion_order": order,
        "remaining_seconds": remaining,
        "ordering": [
            "Answerable blocking ambiguity first", "Higher mandate relevance",
            "Earlier profile criterion priority", "Higher discrimination",
            "Higher answerability", "Lower burden", "Candidate ID breaks exact ties",
        ],
        "rules": [
            "Only validated candidates enter selection. Questions must reference an active target and its current contract.",
            "When timed, exclude questions whose estimated duration exceeds the remaining budget.",
            "Choose the first ranked feasible question; choose a finish candidate only when no feasible question remains.",
            "The controller checks the actual time and turn budget again before releasing a selected question.",
        ],
        "candidates": [
            {
                "candidate_id": c["candidate_id"],
                "selected": c["candidate_id"] == selected_id,
                "feasible_rank": next((i + 1 for i, item in enumerate(ranked)
                                       if item["candidate_id"] == c["candidate_id"]), None),
                "status": "finish_fallback" if c["action"] == "finish" else (
                    "within_budget" if c in affordable else "estimated_duration_exceeds_budget"
                ),
                "sort_key": list(candidate_sort_key(c, order)) if c["action"] != "finish" else None,
            }
            for c in decision["candidates"]
        ],
        "limits": "Ordinal labels and time estimates are planning heuristics, not calibrated probabilities or founder scores.",
    }
    return result


def _requirements(targets, previous_targets):
    previous = {
        (t["target_id"], r["requirement_id"]): r
        for t in previous_targets
        for r in t["resolution_contract"]["information_requirements"]
    }
    return [
        {
            **r,
            "target_id": target["target_id"],
            "contract_version": target["resolution_contract"]["contract_version"],
            "before_coverage": previous.get((target["target_id"], r["requirement_id"]), {}).get("coverage"),
        }
        for target in targets
        for r in target["resolution_contract"]["information_requirements"]
    ]


def build_explanation(history: list[dict], current: dict, kind="question", record_id=None) -> dict:
    if kind not in KINDS:
        raise ValueError("Unknown explanation kind")
    # A concurrent save can arrive between get and history; this is a read-only
    # snapshot capped to the revision actually requested/read by the controller.
    states = {s["revision"]: s for s in history if s["revision"] <= current["revision"]}
    states[current["revision"]] = current
    states = [states[r] for r in sorted(states)]
    if any(s["session_id"] != current["session_id"] for s in states):
        raise ValueError("History contains another session")
    decision = assessment = question = None
    prior = None
    if kind == "question":
        decision_id, question = _question_decision(states, record_id)
        snapshot, decision, prior = _first(
            states, lambda s: _find(s.get("decisions", []), "decision_id", decision_id)
        )
        if snapshot["revision"] != decision.get("revision"):
            raise ValueError("The original question selection revision is unavailable; later state cannot explain it")
        selected = decision.get("selected") or {}
        record_id = record_id or decision_id
        question = {**selected, **(question or {})}
        target_ids = [selected["inquiry_target_id"]] if selected.get("inquiry_target_id") else []
        title = "Why this question?" if selected.get("action") != "finish" else "Why this selection?"
        summary = decision["reason"]
    elif kind == "answer":
        assessment = current.get("assessment") if record_id is None else _find(
            current.get("assessments", []), "turn_id", record_id
        )
        if assessment is None:
            raise ValueError("This answer has not received a saved assessment")
        record_id = assessment["turn_id"]
        snapshot, assessment, prior = _first(
            states, lambda s: _find(s.get("assessments", []), "turn_id", record_id)
        )
        recorded_revision = current.get("assessment_revisions", {}).get(record_id)
        if recorded_revision is not None:
            if snapshot["revision"] != recorded_revision:
                raise ValueError("The original assessment revision is unavailable; later state cannot explain it")
        elif [s["revision"] for s in states if s["revision"] <= snapshot["revision"]] != list(range(snapshot["revision"] + 1)):
            raise ValueError("The original assessment cannot be located reliably in incomplete legacy history")
        question = snapshot.get("pending_question")
        if not question or question.get("question_id") != assessment["question_id"]:
            _, question, _ = _first(states, lambda s: s.get("pending_question") if (
                (s.get("pending_question") or {}).get("question_id") == assessment["question_id"]
            ) else None)
        target_ids = assessment["target_ids"]
        title = "Why this answer assessment?"
        summary = (
            f"Responsiveness: {assessment['responsiveness'].replace('_', ' ')}; "
            f"evidence supplied: {assessment['evidence_supplied'].replace('_', ' ')}. "
            "Evidence coverage and business findings are shown separately from the decision to continue, move on, or park a target."
        )
    elif kind == "target":
        if not record_id:
            raise ValueError("A target explanation requires its target ID")
        target = _find(_targets(current), "target_id", record_id)
        if target is None:
            raise ValueError("Target not found in this session")
        snapshot = current
        prior = next((s for s in reversed(states) if _find(_targets(s), "target_id", record_id) != target), None)
        target_ids = [record_id]
        title, summary = "Why this target status?", target["disposition_reason"]
    else:
        snapshot, _, prior = _first(states, lambda s: s if s.get("status") == "finished" else None)
        if record_id is not None and record_id != current["session_id"]:
            raise ValueError("Finish explanation does not take another record's ID")
        record_id = current["session_id"]
        target_ids = [t["target_id"] for t in _targets(snapshot)]
        title = "Why did the interview stop?"
        reasons = {
            "explicit_user_request": "The user explicitly finished the interview. Unresolved targets remain unresolved.",
            "elapsed_target": "The elapsed-time target was reached. Time expiry does not make an answer adequate or a target complete.",
            "turn_limit": "The configured question limit was reached. Remaining gaps were retained.",
            "sufficiently_characterized": "The planner proposed finishing and all targets were closed for now under their contracts.",
            "no_feasible_material_action": "No further feasible material question was selected. Parked or unresolved gaps remain visible.",
        }
        summary = reasons.get(snapshot["stop_reason"], f"Recorded stop reason: {snapshot['stop_reason']}")
        # Only include a selector decision if this finish was actually selected
        # in the same persisted revision, not the question from an earlier turn.
        decision = next((d for d in reversed(snapshot.get("decisions", []))
                         if d.get("revision") == snapshot["revision"]), None)

    targets = [t for t in _targets(snapshot) if t["target_id"] in target_ids]
    previous_targets = [t for t in _targets(prior or {}) if t["target_id"] in target_ids]
    conditions_ids = {cid for t in targets for cid in t["condition_ids"]}
    if assessment:
        conditions_ids.update(r["condition_id"] for r in assessment.get("condition_relevance", []))
    venture = snapshot.get("venture", {})
    conditions = [c for c in venture.get("conditions", []) if c["condition_id"] in conditions_ids]
    hypothesis_ids = {hid for t in targets for hid in t.get("hypothesis_ids", [])}
    hypotheses = [h for h in venture.get("hypotheses", []) if (
        h["hypothesis_id"] in hypothesis_ids or conditions_ids.intersection(h["condition_ids"])
    )]
    requirements = _requirements(targets, previous_targets)
    claim_ids = {cid for t in targets for cid in t.get("relevant_claim_ids", [])}
    claim_ids.update(cid for r in requirements for cid in r.get("linked_claim_ids", []))
    claim_ids.update(cid for c in conditions for cid in c["claim_ids"])
    for h in hypotheses:
        claim_ids.update(h["supporting_claim_ids"] + h["challenging_claim_ids"])
    if assessment:
        claim_ids.update(assessment["claim_ids"])
        claim_ids.update(cid for r in assessment.get("condition_relevance", []) for cid in r["claim_ids"])
    claims = [c for c in venture.get("claims", []) if c["claim_id"] in claim_ids]
    # Retain the full correction lineage, including multi-step corrections.
    claims_by_id = {c["claim_id"]: c for c in venture.get("claims", [])}
    pending = list(claim_ids)
    while pending:
        claim_id = pending.pop()
        for prior_id in claims_by_id.get(claim_id, {}).get("supersedes", []):
            if prior_id not in claim_ids:
                claim_ids.add(prior_id)
                pending.append(prior_id)
    claims = [c for c in venture.get("claims", []) if c["claim_id"] in claim_ids]
    input_context = [
        {
            "source_id": c["source_id"], "claim_id": c["claim_id"], "quote": c["quote"],
            "source_type": c["source_type"], "provenance": c["provenance"],
            "qualification": "Original application context; not recorded as supporting or challenging this target.",
        }
        for c in venture.get("claims", [])
        if c["source_type"] in {"application", "team_context"}
        and c["claim_id"] not in {item["claim_id"] for item in claims}
    ]

    criterion_ids = {cid for t in targets for cid in t["criterion_ids"]}
    mappings = {c["criterion_id"]: c for c in snapshot.get("criterion_map", [])}
    criteria = [{**c, "assessment": mappings.get(c["criterion_id"])}
                for c in snapshot["profile_snapshot"]["criteria"] if c["criterion_id"] in criterion_ids]
    graph = snapshot.get("context_graph", {})
    related = set(target_ids) | conditions_ids | {h["hypothesis_id"] for h in hypotheses}
    context_edges = [e for e in graph.get("edges", []) if e["target_id"] in related]
    node_ids = {e["source_id"] for e in context_edges}
    context_nodes = [n for n in graph.get("nodes", []) if n["node_id"] in node_ids]
    chunk_ids = {cid for n in context_nodes for cid in n["source_chunk_ids"]}
    chunk_ids.update(cid for e in context_edges for cid in e.get("source_refs", []))
    chunk_ids.update((decision or {}).get("selected", {}).get("source_chunk_ids", [])
                     if (decision or {}).get("selected") else [])
    chunks = {c["chunk_id"]: c for lookup in snapshot.get("lookups", []) for c in lookup.get("chunks", [])}
    context = [chunks[cid] for cid in sorted(chunk_ids) if cid in chunks]
    result = {
        "schema_version": "1.0.0", "session_id": current["session_id"], "kind": kind,
        "record_id": record_id, "as_of_revision": snapshot["revision"],
        "current_revision": current["revision"], "basis": "recorded_state",
        "title": title, "summary": summary, "question": question, "assessment": assessment,
        "decision": _selection(decision, snapshot) if decision else None,
        "targets": targets, "previous_targets": previous_targets, "requirements": requirements,
        "target_axes": [target_axes(t, snapshot) for t in targets],
        "previous_target_axes": [target_axes(t, prior or {}) for t in previous_targets],
        "conditions": conditions, "hypotheses": hypotheses, "claims": claims,
        "input_context": input_context,
        "context": context, "context_nodes": context_nodes, "context_edges": context_edges,
        "criteria": criteria,
        "reviews": [event for event in (snapshot.get("investigation") or {}).get("events", [])
                    if event.get("kind") == "review" and event.get("revision", 0) <= snapshot["revision"]],
        "requirement_assessments": [event for event in (snapshot.get("investigation") or {}).get("events", [])
                                    if event.get("kind") == "requirement_assessment"
                                    and event.get("revision", 0) <= snapshot["revision"]],
        "transitions": [t for t in snapshot.get("transitions", []) if t["target_id"] in target_ids],
        "limits": LIMITS,
        "stop_reason": snapshot.get("stop_reason") if kind == "finish" else None,
        "budget": {"clock_mode": snapshot["clock_mode"], "time_target_seconds": snapshot["time_target_seconds"],
                   "max_turns": snapshot["max_turns"], "turn_count": snapshot["turn_count"]},
    }
    if kind == "finish":
        result["unassessed_answer_ids"] = (snapshot.get("report") or {}).get("unassessed_answer_ids", [])
    if kind == "answer":
        result["answer"] = _find(snapshot.get("transcript", []), "turn_id", record_id)
    if kind == "question" and snapshot.get("assessment"):
        preceding = snapshot["assessment"]
        result["preceding_answer"] = {
            "answer": _find(snapshot.get("transcript", []), "turn_id", preceding["turn_id"]),
            "assessment": preceding,
            "targets": [t for t in _targets(snapshot) if t["target_id"] in preceding["target_ids"]],
            "target_axes": [target_axes(t, snapshot) for t in _targets(snapshot) if t["target_id"] in preceding["target_ids"]],
            "qualification": "The preceding answer and its recorded assessment were available before this selection; they are not automatically evidence for the new target.",
        }
    return deepcopy(result)
