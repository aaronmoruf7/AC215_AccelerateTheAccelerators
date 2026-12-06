"""Read-only, versioned reviewer presentation of authoritative saved evaluations.

No provider, retrieval or persistence dependencies. This layer joins evidence and
actual interview events; it does not make new business or admission judgments.
"""

from copy import deepcopy

from .evaluation import build_evaluation
from .evaluation_history import read_evaluations


def _unique(values):
    return list(dict.fromkeys(x for x in values if x))


def _activity(current, states):
    transcript = current.get("transcript", [])
    questions = {t["question_id"]: t for t in transcript
                 if t.get("role") == "interviewer" and t.get("question_id")}
    answers = {t["turn_id"]: t for t in transcript
               if t.get("role") == "founder" and t.get("turn_id")}
    assessments = {a["turn_id"]: a for a in current.get("assessments", [])
                   if a.get("turn_id") in answers
                   and a.get("question_id") == answers[a["turn_id"]].get("question_id")}
    decisions = {d["decision_id"]: d for s in states for d in s.get("decisions", [])
                 if d.get("decision_id")}
    pending = {q["question_id"]: q for s in states
               if (q := s.get("pending_question")) and q.get("question_id")}
    links = {}
    for qid, event in questions.items():
        record = pending.get(qid, event)
        decision = decisions.get(event.get("decision_id") or record.get("decision_id"))
        if decision is None:
            cid = event.get("candidate_id") or record.get("candidate_id")
            matches = [d for d in decisions.values()
                       if cid and (d.get("selected") or {}).get("candidate_id") == cid]
            decision = matches[0] if len(matches) == 1 else None
        target = ((decision or {}).get("selected") or {}).get("inquiry_target_id")
        # Historical pending records also have an explicit target, never inferred from prose.
        target = target or record.get("inquiry_target_id")
        if target:
            links[qid] = target
    unlinked = [qid for qid in questions if qid not in links]
    complete = "transcript" in current and not unlinked and all(
        a.get("question_id") in questions for a in answers.values()
    )
    global_activity = {
        "asked_count": len(questions), "answered_count": len(answers),
        "assessed_count": len(assessments),
        "unassessed_answer_ids": [tid for tid in answers if tid not in assessments],
        "skipped_answer_ids": [tid for tid, a in answers.items() if a.get("skip")],
        "unlinked_question_ids": unlinked, "linkage_complete": complete,
    }
    rows = {}
    for target in current.get("plan", {}).get("targets", []):
        tid = target["target_id"]
        qids = [qid for qid, linked in links.items() if linked == tid]
        assessed = [aid for aid, a in assessments.items()
                    if tid in a.get("target_ids", []) or a.get("question_id") in qids]
        answered = _unique([*[aid for aid, a in answers.items() if a.get("question_id") in qids],
                            *assessed])
        rows[tid] = {
            "asked": True if qids else (False if complete else None),
            "answered": True if answered else (False if complete else None),
            "assessed": True if assessed else (
                False if complete and "assessments" in current else None),
            "question_ids": qids, "answer_ids": answered,
            "assessed_answer_ids": assessed,
            "unassessed_answer_ids": [aid for aid in answered if aid not in assessments],
            "skipped_answer_ids": [aid for aid in answered if answers[aid].get("skip")],
            "linkage_complete": complete,
        }
    return global_activity, rows, answers, assessments


def _item(text, *, kind, evidence_ids=(), target_ids=(), criterion_ids=()):
    return {"text": text, "kind": kind, "evidence_ids": list(evidence_ids),
            "target_ids": list(target_ids), "criterion_ids": list(criterion_ids)}


def _display_support(question, target, eligible):
    """Withhold unsupported display labels without replacing saved judgments."""
    requirements = question["requirements"]
    required = set(target.get("condition_ids", [])) | {
        cid for r in requirements for cid in r.get("condition_ids", [])}
    adequacy_links = {cid for r in requirements if r.get("coverage") in {"captured", "partial"}
                      for cid in r.get("linked_claim_ids", [])}
    direction_links = {cid for c in question.get("conditions", [])
                       if c["condition_id"] in required and c.get("status") != "unknown"
                       for cid in c.get("claim_ids", [])}
    bad_adequacy, bad_direction = adequacy_links - eligible, direction_links - eligible
    resolution, finding = question["resolution"], question["finding"]
    if bad_adequacy and resolution in {"sufficiently_addressed", "partly_addressed"}:
        resolution = None
    if bad_direction and finding in {"supports", "challenges", "mixed"}:
        finding = None
    excluded = sorted(bad_adequacy | bad_direction)
    qualification = (
        "Saved evaluation labels are retained as recorded history. This reviewer view withholds any "
        "conclusion that depends on excluded evidence: verify exact quote/source matches, current "
        "claim status, and the answer-to-assessment question link before relying on it."
        if excluded else "Display labels retain the saved evaluation; evidence links are eligible, not independently verified."
    )
    return {"resolution": resolution, "finding": finding,
            "recorded_resolution": question["resolution"], "recorded_finding": question["finding"],
            "recorded_explanation": question["explanation"],
            "support_status": "needs_review" if excluded else "eligible",
            "excluded_evidence_ids": excluded, "support_qualification": qualification,
            "explanation": qualification if resolution is None or finding is None else question["explanation"]}


def build_reviewer_view(history: list[dict], current: dict) -> dict:
    """Join one saved state to its own history; return detached JSON, never write."""
    states = [s for s in history if s["revision"] <= current["revision"]]
    if any(s["session_id"] != current["session_id"] for s in states):
        raise ValueError("Reviewer history contains another session")
    states = sorted([s for s in states if s["revision"] != current["revision"]] + [current],
                    key=lambda s: s["revision"])
    evaluations = read_evaluations(states, current)
    # A current projection is provisional until Finish; it does not invent a frozen post artifact.
    evaluation = evaluations["post_interview"] or build_evaluation(current, "post_interview")
    activity, activities, answers, assessments = _activity(current, states)
    claims = {c["claim_id"]: c for c in current.get("venture", {}).get("claims", [])}
    evidence = {e["claim_id"]: deepcopy(e) for q in evaluation["questions"] for e in q["evidence"]}
    # Proposal business fields have already passed evaluation.py's active/in-scope filter.
    for field in evaluation.get("proposal", []):
        for cid in field.get("claim_ids", []):
            if cid in claims and cid not in evidence:
                evidence[cid] = {**deepcopy(claims[cid]), "active": True, "superseded_by": []}
    # A criterion can reference evidence that no target or business field references.
    # Its narrative is eligible only when evaluation.py has already admitted it.
    for criterion in current.get("criterion_map", []):
        cid = criterion["criterion_id"]
        admitted = any(
            f"Recorded criterion assessment ({cid}): {text}" in evaluation["summary"][key]
            for key, original in (("favorable_findings", "favorable_indications"), ("concerns", "concerns"))
            for text in criterion.get(original, [])
        )
        if admitted:
            for claim_id in criterion.get("claim_ids", []):
                if claim_id in claims and claim_id not in evidence:
                    evidence[claim_id] = {**deepcopy(claims[claim_id]), "active": True, "superseded_by": []}
    limits = list(evaluation["limits"])
    for e in evidence.values():
        source = (answers.get(e["source_id"], {}).get("text", "")
                  if e["source_type"] == "interview" else current.get(e["source_type"], ""))
        e["quote_matches_source"] = bool(e.get("quote")) and e["quote"] in source
        e["eligible_for_summary"] = bool(e["active"] and e["quote_matches_source"] and (
            e["source_type"] != "interview" or e["source_id"] in assessments))
    eligible = {cid for cid, e in evidence.items() if e["eligible_for_summary"]}
    if any(not e["quote_matches_source"] for e in evidence.values()):
        limits.append("Some legacy quotes cannot be matched to their saved source; they remain visible but are excluded from the reviewer summary.")
    if not activity["linkage_complete"]:
        limits.append("Some historical question-to-target links are unavailable. Unknown activity is not proof that a target was untouched.")
    if not evaluations["pre_interview"]:
        limits.append("No frozen pre-interview evaluation or eligible archived ready snapshot is available; no retrospective baseline was invented.")
    if current.get("status") != "finished":
        limits.append("This is a provisional saved-state view. The interview has no final post-interview evaluation yet.")
    summary = {key: [] for key in ("established", "learned", "favorable_findings", "concerns", "unresolved", "next_steps")}
    for field in evaluation.get("proposal", []):
        linked = field.get("claim_ids", [])
        if (linked and set(linked) <= eligible and
                f"Reported in proposal: {field['name']}: {field['value']}" in evaluation["summary"]["established"]):
            summary["established"].append(_item(
                f"Reported in proposal: {field['name']}: {field['value']}",
                kind="reported_business_interpretation", evidence_ids=linked))
    target_records = {t["target_id"]: t for t in current.get("plan", {}).get("targets", [])}
    condition_interpretations = {}
    targets = []
    for q in evaluation["questions"]:
        tid = q["target_id"]
        active = [cid for cid in q["claim_ids"] if cid in eligible]
        interpretations = []
        for condition in q.get("conditions", []):
            linked = condition.get("claim_ids", [])
            direction = condition.get("status", "unknown")
            admitted = f"Recorded condition direction ({direction}): {condition['proposition']}"
            if not (linked and set(linked) <= eligible and admitted in evaluation["summary"]["established"]):
                continue
            cid = condition["condition_id"]
            if cid not in condition_interpretations:
                text = f"{condition['proposition']} (recorded direction: {direction})."
                interpretation = condition.get("interpretation", "")
                if interpretation and interpretation != "Unexplored":
                    text += " " + interpretation
                item = _item(text, kind="recorded_condition_interpretation", evidence_ids=linked)
                item.update(condition_id=cid, proposition=condition["proposition"], direction=direction,
                            interpretation=interpretation, qualifications=deepcopy(condition.get("qualifications", [])))
                condition_interpretations[cid] = item
            item = condition_interpretations[cid]
            item["target_ids"] = _unique([*item["target_ids"], tid])
            item["criterion_ids"] = _unique([*item["criterion_ids"], *q["criterion_ids"]])
            interpretations.append(item)
        support = _display_support(q, target_records.get(tid, {}), eligible)
        targets.append({
            **{key: deepcopy(q[key]) for key in (
                "target_id", "question", "criterion_ids", "resolution", "finding",
                "interview_attention", "next_steps", "evidence_note", "explanation")},
            **support,
            "activity": activities.get(tid, {"asked": None, "answered": None, "assessed": None,
                "question_ids": [], "answer_ids": [], "assessed_answer_ids": [],
                "unassessed_answer_ids": [], "skipped_answer_ids": [], "linkage_complete": False}),
            "evidence_ids": active, "interpretations": interpretations,
            "history_evidence_ids": [e["claim_id"] for e in q["evidence"] if not e["active"]],
            "requirements": [{**deepcopy(r), "recorded_coverage": r["coverage"],
                "evidence_eligible": bool(r.get("linked_claim_ids")) and set(r["linked_claim_ids"]) <= eligible}
                for r in q["requirements"]],
        })
        if support["resolution"] in {None, "still_open", "partly_addressed"} or support["finding"] in {None, "insufficient_evidence"}:
            summary["unresolved"].append(_item(q["question"], kind="open_question", target_ids=[tid],
                                               criterion_ids=q["criterion_ids"]))
        if support["resolution"] is None or support["finding"] is None:
            summary["next_steps"].append(_item(
                "Review excluded quote/source or answer-assessment links before relying on this target's conclusion.",
                kind="evidence_link_review", target_ids=[tid], criterion_ids=q["criterion_ids"]))
        summary["next_steps"].extend(_item(text, kind="recorded_information_need", target_ids=[tid],
                                           criterion_ids=q["criterion_ids"]) for text in q["next_steps"])
    summary["established"].extend(condition_interpretations.values())
    for cid, e in evidence.items():
        if cid in eligible:
            linked = [t for t in targets if cid in t["evidence_ids"]]
            item = _item(e["quote"], kind="attributed_report", evidence_ids=[cid],
                         target_ids=[t["target_id"] for t in linked],
                         criterion_ids=_unique(c for t in linked for c in t["criterion_ids"]))
            item.update(source_id=e["source_id"], source_type=e["source_type"], provenance=e["provenance"])
            summary["learned"].append(item)
    criteria = []
    definitions = {c["criterion_id"]: c for c in current.get("profile_snapshot", {}).get("criteria", [])}
    for criterion in current.get("criterion_map", []):
        cid = criterion["criterion_id"]
        linked = criterion.get("claim_ids", [])
        usable = bool(linked) and set(linked) <= eligible
        row = {"criterion_id": cid, "name": definitions.get(cid, {}).get("name", cid),
               "target_ids": criterion.get("target_ids", []), "coverage": criterion.get("coverage", "unexplored"),
               "evidence_ids": list(linked) if usable else [],
               "favorable_findings": [], "concerns": [], "unknowns": []}
        for key, original in (("favorable_findings", "favorable_indications"), ("concerns", "concerns")):
            for text in criterion.get(original, []):
                # Preserve the authoritative evaluator's exact filter, without comparing text to a quote.
                if usable and f"Recorded criterion assessment ({cid}): {text}" in evaluation["summary"][key]:
                    row[key].append(text)
                    summary[key].append(_item(text, kind="recorded_criterion_interpretation", evidence_ids=linked,
                                              target_ids=row["target_ids"], criterion_ids=[cid]))
        for text in criterion.get("unknowns", []):
            if f"Criterion {cid}: {text}" in evaluation["summary"]["unresolved_questions"]:
                row["unknowns"].append(text)
                summary["unresolved"].append(_item(text, kind="recorded_unknown", target_ids=row["target_ids"], criterion_ids=[cid]))
        criteria.append(row)
    saved = current.get("evaluations") or {}
    statuses = {}
    for phase in ("pre_interview", "post_interview"):
        value = evaluations[phase]
        statuses[phase] = {"available": value is not None,
                           "source_revision": value.get("source_revision") if value else None,
                           "origin": "saved" if saved.get(phase) else "archived_projection" if value else "unavailable"}
    statuses.update(comparison_available=bool(evaluations["comparison"]),
                    display_basis="frozen_post_interview" if evaluations["post_interview"] else "provisional_current_state")
    result = {
        "schema_version": "1.0.0", "method": "saved_evaluation_reviewer_projection_v1",
        "session_id": current["session_id"], "revision": current["revision"],
        "status": current.get("status", "unknown"), "mode": current.get("mode", "unknown"),
        "summary": summary, "targets": targets, "criteria": criteria,
        "evidence": list(evidence.values()), "activity": activity,
        "evaluation_status": statuses, "input_materials": evaluation.get("input_materials", []),
        "limits": _unique([*limits, "Reviewer summaries retain attributed quotes and recorded interpretations; exact quotation does not establish semantic correctness or independent verification."]),
    }
    return deepcopy(result)
