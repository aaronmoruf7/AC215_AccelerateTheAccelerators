"""Read-only graph changes and strategy at exact saved interview boundaries.

The projection describes persisted records and the recorded selection mechanism.
It does not infer missing evidence, reconstruct model reasoning, or advance a session.
"""

from copy import deepcopy

from .explanations import target_axes
from .graph_view import build_graph
from .state import candidate_sort_key

ORDERING = [
    "Answerable blocking ambiguity first", "Higher mandate relevance",
    "Earlier profile criterion priority", "Higher discrimination",
    "Higher answerability", "Lower burden", "Candidate ID breaks exact ties",
]
LIMITS = [
    "Graph, changes and strategy use the exact selected saved revision; timeline entries expose revision metadata only.",
    "Timeline stages label observable saved records. A question cycle can contain several internal saves; no missing stage is invented.",
    "Changes show recorded differences, not independently verified facts or hidden model reasoning.",
    "Focused changes describe membership and records in that focused view, not necessarily creation or deletion in the whole session.",
]
INVESTIGATION_LABELS = {
    "strategy": "Investigation action selected", "research": "Public research saved",
    "retrieval": "Context retrieval saved", "proposal": "Proposal awaiting review",
    "review": "Proposal review saved", "accepted": "Reviewed proposal accepted",
    "budget": "Investigation budget decision saved",
    "requirement_assessment": "Source-only requirement assessment saved",
}


def _answers(state):
    return [t for t in state.get("transcript", []) if t.get("role") == "founder"]


def _stage(state, previous=None):
    status = state.get("status")
    if status in {"finished", "error"}:
        return status
    if status == "ready":
        return "prepared"
    if status == "active":
        if any(d.get("revision") == state["revision"] for d in state.get("decisions", [])):
            return "strategy_selected"
        if state.get("started_at") and (
            (previous is not None and not previous.get("started_at"))
            or (state.get("turn_count") == 1 and not _answers(state))
        ):
            return "started"
        return "active"
    events = (state.get("investigation") or {}).get("events", [])
    latest = events[-1] if events else {}
    if latest.get("revision") == state.get("revision") and latest.get("kind") in INVESTIGATION_LABELS:
        return f"investigation_{latest['kind']}"
    event = state.get("processing_answer")
    if event:
        assessed = any(a.get("turn_id") == event.get("turn_id") for a in state.get("assessments", []))
        if assessed and state.get("recovery_stage") == "plan":
            return "evidence_updated"
        if state.get("recovery_stage") == "update" and any(
            t.get("turn_id") == event.get("turn_id") for t in _answers(state)
        ):
            return "answer_received"
    if status == "preparing" and state.get("recovery_stage") == "plan":
        if any(c.get("stage") == "initialize" and c.get("status") == "succeeded"
               for c in state.get("model_calls", [])):
            return "evidence_updated"
    return "preparing" if status == "preparing" else "saved_state"


def _timeline(states):
    result, previous = [], None
    for state in states:
        stage = _stage(state, previous)
        answers = _answers(state)
        question = state.get("pending_question") or state.get("prepared_question") or {}
        labels = {
            "prepared": "Opening strategy prepared", "started": "Interview started",
            "answer_received": "Answer received; update pending",
            "evidence_updated": "Evidence updated; strategy pending",
            "strategy_selected": "Next strategy selected", "finished": "Interview finished",
            "error": "Saved error; stage incomplete", "preparing": "Preparation pending",
            "active": "Active interview snapshot", "saved_state": "Saved snapshot",
            **{f"investigation_{kind}": label for kind, label in INVESTIGATION_LABELS.items()},
        }
        result.append({
            "revision": state["revision"], "label": labels[stage], "stage": stage,
            "status": state.get("status"), "turn_count": state.get("turn_count", 0),
            "answer_count": len(answers),
            "milestone": stage.startswith("investigation_") or stage in {"prepared", "started", "strategy_selected", "active", "finished", "error"},
            "created_at": state.get("updated_at") or state.get("created_at"),
            "answer_id": answers[-1].get("turn_id") if answers else None,
            "question_id": question.get("question_id"),
        })
        previous = state
    return result


def _default_baseline(states, snapshot):
    prior = [s for s in states if s["revision"] < snapshot["revision"]]
    answers = _answers(snapshot)
    if answers:
        # Compare the entire most recent answer cycle with the last completed
        # boundary before its answer, including while update/plan is pending.
        latest = answers[-1]["turn_id"]
        before_answer = [s for s in prior if s.get("status") in {"ready", "active"}
                         and all(a.get("turn_id") != latest for a in _answers(s))]
        return before_answer[-1]["revision"] if before_answer else None
    milestones = [s for s in prior if s.get("status") in {"ready", "active", "finished"}]
    if milestones:
        return milestones[-1]["revision"]
    # A prepared initial graph can be compared with the actual empty initial
    # save, rather than just the immediately preceding initialize patch.
    return prior[0]["revision"] if prior else None


def _changed_fields(before, after, prefix=""):
    if before == after:
        return []
    if isinstance(before, dict) and isinstance(after, dict):
        result = []
        for key in sorted(before.keys() | after.keys()):
            path = f"{prefix}.{key}" if prefix else key
            if key not in before or key not in after:
                result.append(path)
            else:
                result.extend(_changed_fields(before[key], after[key], path))
        return result
    return [prefix]


def _diff(before, after):
    old, new = ({r["id"]: r for r in records} for records in (before, after))
    return (
        [new[key] for key in sorted(new.keys() - old.keys())],
        [old[key] for key in sorted(old.keys() - new.keys())],
        [{"id": key, "before": old[key], "after": new[key],
          "changed_fields": _changed_fields(old[key], new[key])}
         for key in sorted(old.keys() & new.keys()) if old[key] != new[key]],
    )


def _rank(decision, origin):
    raw = decision.get("candidates", [])
    selected_id = (decision.get("selected") or {}).get("candidate_id")
    if decision.get("selector") == "gemini_strategy_v1":
        return {
            "available": True, "selector": decision["selector"],
            "basis": "recorded_model_selection", "ordering": [],
            "rules": [
                "The saved model strategy selected this action and candidate.",
                "Displayed alternatives and explanations are recorded proposals, not reconstructed rankings.",
            ],
            "limits": "No deterministic ordering, feasible rank, or calibrated score is inferred for model-selected actions.",
        }, [
            {**candidate, "selection": {
                "selected": candidate.get("candidate_id") == selected_id,
                "feasible_rank": None, "sort_key": None,
                "status": "model_selected" if candidate.get("candidate_id") == selected_id else "recorded_alternative",
                "why_not_selected": None,
            }} for candidate in raw
        ]
    if origin is None or decision.get("selector") != "deterministic_ordinal_v1":
        return {"available": False, "selector": decision.get("selector"),
                "limits": "Original selection snapshot or recognized selector is unavailable; no ranking is reconstructed."}, [
            {**c, "selection": {"selected": c.get("candidate_id") == selected_id,
                                "feasible_rank": None, "status": "ranking_unavailable",
                                "sort_key": None, "why_not_selected": None}}
            for c in raw
        ]
    order = origin["profile_snapshot"]["question_priority_policy"]["criterion_order"]
    remaining = decision.get("remaining_seconds")
    affordable = [c for c in raw if c["action"] != "finish"
                  and (remaining is None or c["estimated_seconds"] <= remaining)]
    ranked = sorted(affordable, key=lambda c: candidate_sort_key(c, order))
    ranks = {c["candidate_id"]: i + 1 for i, c in enumerate(ranked)}
    selected = next((c for c in affordable if c["candidate_id"] == selected_id), None)
    candidates = []
    for candidate in raw:
        cid = candidate["candidate_id"]
        chosen = cid == selected_id
        sort_key = list(candidate_sort_key(candidate, order)) if candidate["action"] != "finish" else None
        reason = None
        if candidate["action"] == "finish":
            status = "finish_fallback"
            if not chosen:
                reason = "A feasible question takes precedence over a finish fallback." if ranked else "This was not the recorded selected finish candidate."
        elif cid not in ranks:
            status = "estimated_duration_exceeds_budget"
            reason = "Its saved estimated duration exceeds the saved remaining time."
        else:
            status = "within_budget"
            if not chosen and selected:
                selected_key = candidate_sort_key(selected, order)
                difference = next((i for i, (a, b) in enumerate(zip(selected_key, sort_key)) if a != b), None)
                reason = f"Lower order than the recorded selection at: {ORDERING[difference]}." if difference is not None else "Tied with the recorded selection under the saved ordering."
        candidates.append({**candidate, "selection": {
            "selected": chosen, "feasible_rank": ranks.get(cid), "status": status,
            "sort_key": sort_key, "why_not_selected": reason,
        }})
    return {
        "available": True, "selector": decision["selector"], "basis": "deterministic_policy_projection",
        "criterion_order": order, "remaining_seconds": remaining, "ordering": ORDERING,
        "rules": [
            "Candidates were validated against active targets and current contracts before selection.",
            "Exclude questions whose estimated duration exceeds the saved remaining time.",
            "Choose the first feasible question by the recorded ordering; finish is a fallback.",
            "Time and turn limits are checked again before question release.",
        ],
        "limits": "Provider-supplied ordinal labels and duration estimates are heuristics, not calibrated probabilities or venture scores.",
    }, candidates


def _strategy(snapshot, states, stage):
    status = snapshot.get("status")
    pending, prepared = snapshot.get("pending_question"), snapshot.get("prepared_question")
    answered = {a.get("question_id") for a in _answers(snapshot)}
    awaiting = bool(status == "active" and pending and pending.get("question_id") not in answered)
    state = "error" if status == "error" else "finished" if status == "finished" else (
        "prepared" if status == "ready" else "selected" if awaiting else "pending"
    )
    decision = None
    if state in {"prepared", "selected"}:
        question = prepared if state == "prepared" else pending
        if question:
            decision = next((d for d in reversed(snapshot.get("decisions", [])) if (
                d.get("decision_id") == question.get("decision_id")
                or (d.get("selected") or {}).get("candidate_id") == question.get("candidate_id")
            )), None)
    elif state == "finished":
        decision = next((d for d in reversed(snapshot.get("decisions", []))
                         if d.get("revision") == snapshot["revision"]), None)
    if state in {"prepared", "selected"} and decision is None:
        state = "unavailable"
    policy, candidates = None, []
    origin = None
    if decision:
        origin = next((s for s in states if s["revision"] == decision.get("revision") and any(
            d == decision for d in s.get("decisions", [])
        )), None)
        policy, candidates = _rank(decision, origin)
    selected = decision.get("selected") if decision else None
    target = next((t for t in (origin or snapshot).get("plan", {}).get("targets", [])
                   if t["target_id"] == (selected or {}).get("inquiry_target_id")), None)
    return {
        "status": state, "stage": stage, "decision": decision,
        "decision_revision": decision.get("revision") if decision else None,
        "selected": selected, "candidates": candidates, "selection_policy": policy,
        "target": target,
        "requirements": (target or {}).get("resolution_contract", {}).get("information_requirements", []),
        "pending_question": pending, "prepared_question": prepared,
        "awaiting_answer": awaiting,
        "next_decision_pending": state in {"pending", "error"},
        "selected_is_next_question": state in {"prepared", "selected"} and selected is not None,
        "error": snapshot.get("error"), "stop_reason": snapshot.get("stop_reason"),
        "limits": [
            "The rationale and answer distinction are stored candidate statements, not a reconstruction of hidden reasoning.",
            "During processing/error, a retained pending_question identifies the earlier question; it is not a newly selected strategy.",
            "If a saved question has no matching decision record, strategy is unavailable rather than inferred from its wording.",
            "Finished snapshots expose a decision only if it was saved at that finish revision; a selected question may have been stopped before release.",
        ],
    }


def build_evolution(history, current, revision=None, baseline_revision=None, target_id=None):
    graph = build_graph(history, current, revision, target_id)
    # build_graph has already rejected foreign sessions and non-exact revisions.
    by_revision = {s["revision"]: s for s in history if s["revision"] <= current["revision"]}
    by_revision[current["revision"]] = current
    states = [by_revision[r] for r in sorted(by_revision)]
    snapshot = by_revision[graph["as_of_revision"]]
    selected_states = [s for s in states if s["revision"] <= snapshot["revision"]]
    if baseline_revision is not None:
        if (isinstance(baseline_revision, bool) or not isinstance(baseline_revision, int)
                or baseline_revision not in by_revision or baseline_revision > snapshot["revision"]):
            raise ValueError("The exact requested baseline revision is unavailable or newer than the selected revision")
    else:
        baseline_revision = _default_baseline(selected_states, snapshot)
    changes = {"baseline_revision": baseline_revision, "as_of_revision": snapshot["revision"],
               "available": baseline_revision is not None}
    before = {"nodes": [], "edges": []}
    if baseline_revision is not None:
        baseline = by_revision[baseline_revision]
        if target_id is None or any(t["target_id"] == target_id for t in baseline.get("plan", {}).get("targets", [])):
            before = build_graph(history, current, baseline_revision, target_id)
    for kind in ("nodes", "edges"):
        added, removed, changed = _diff(before[kind], graph[kind]) if changes["available"] else ([], [], [])
        changes.update({f"added_{kind}": added, f"removed_{kind}": removed, f"changed_{kind}": changed})
    changes["summary"] = {key: len(changes[key]) for key in (
        "added_nodes", "removed_nodes", "changed_nodes", "added_edges", "removed_edges", "changed_edges"
    )}
    changes["basis"] = "Exact saved graph comparison" if changes["available"] else "No earlier completed boundary is available; no delta is inferred."
    timeline = _timeline(states)
    stage = next(row["stage"] for row in timeline if row["revision"] == snapshot["revision"])
    result = {
        "schema_version": "1.0.0", "session_id": current["session_id"],
        "as_of_revision": snapshot["revision"], "current_revision": current["revision"],
        "graph": graph, "timeline": timeline, "changes": changes,
        "target_axes": [target_axes(t, snapshot) for t in snapshot.get("plan", {}).get("targets", [])],
        "strategy": _strategy(snapshot, selected_states, stage), "limits": LIMITS,
        "investigation": ({
            **snapshot["investigation"], "as_of_revision": snapshot["revision"],
            "basis": "recorded_state",
            "interpretation_limits": [
                "Investigation events and research come only from the selected saved revision.",
                "Public research is external context; it does not verify founder claims.",
                "A proposal or review is provisional until a saved acceptance event; the accepted graph may remain unchanged.",
                "Grounding status is recorded provider metadata, not an independent accuracy assessment.",
            ],
        } if isinstance(snapshot.get("investigation"), dict) else None),
    }
    return deepcopy(result)
