"""Pure qualitative projections of saved evidence; no scoring or model calls.

Resolution describes information adequacy. Finding describes the recorded
direction toward the target's propositions, which may themselves be negative.
Neither field is an admissions recommendation or independent verification.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Literal

from pydantic import Field

from .models import (
    BusinessField,
    Claim,
    Condition,
    Hypothesis,
    InformationRequirement,
    Record,
    ResolutionContract,
)

Phase = Literal["pre_interview", "post_interview"]
Resolution = Literal["sufficiently_addressed", "partly_addressed", "still_open", "not_applicable"]
Finding = Literal["supports", "challenges", "mixed", "insufficient_evidence"]


class EvaluationEvidence(Claim):
    active: bool
    superseded_by: list[str] = Field(default_factory=list)


class EvaluatedQuestion(Record):
    target_id: str
    question: str
    resolution: Resolution
    finding: Finding
    explanation: str
    evidence_note: str
    next_steps: list[str]
    criterion_ids: list[str]
    condition_ids: list[str]
    hypothesis_ids: list[str]
    claim_ids: list[str]
    requirements: list[InformationRequirement]
    resolution_contract: ResolutionContract
    hypotheses: list[Hypothesis]
    conditions: list[Condition]
    evidence: list[EvaluationEvidence]
    interview_attention: dict | None = None


class EvaluationSummary(Record):
    established: list[str] = Field(default_factory=list)
    favorable_findings: list[str] = Field(default_factory=list)
    concerns: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)


class EvaluationInput(Record):
    source_id: str
    source_type: Literal["application", "team_context"]
    quote: str
    provenance: str = "founder_supplied_unverified"


class Evaluation(Record):
    schema_version: str = "1.0.0"
    phase: Phase
    session_id: str
    source_revision: int
    profile_id: str
    profile_version: str
    mode: str
    basis: str = "recorded_state"
    method: str = "deterministic_qualitative_projection_v2"
    proposal: list[BusinessField] = Field(default_factory=list)
    input_materials: list[EvaluationInput] = Field(default_factory=list)
    summary: EvaluationSummary
    questions: list[EvaluatedQuestion]
    limits: list[str]
    unassessed_answer_ids: list[str]


class EvaluationChange(Record):
    target_id: str
    question: str
    change: Literal["changed", "added", "removed", "unchanged"]
    before_resolution: Resolution | None
    after_resolution: Resolution | None
    before_finding: Finding | None
    after_finding: Finding | None
    before_attention: str | None = None
    after_attention: str | None = None
    details: list[str]


class EvaluationComparison(Record):
    changes: list[EvaluationChange]
    summary: str


def _unique(values):
    return list(dict.fromkeys(value for value in values if value))


def _supersession(claims: dict, scoped_ids: set[str]) -> dict[str, list[str]]:
    """Only in-scope corrections invalidate support; follow their full lineage."""
    result: dict[str, list[str]] = {}
    for claim_id in sorted(scoped_ids):
        pending = list(claims[claim_id].get("supersedes", []))
        visited = set()
        while pending:
            previous = pending.pop()
            if previous in visited:
                continue
            visited.add(previous)
            result.setdefault(previous, []).append(claim_id)
            pending.extend(claims.get(previous, {}).get("supersedes", []))
    return {key: sorted(set(value)) for key, value in result.items()}


def _history_ids(seed: set[str], claims: dict, scoped_ids: set[str]) -> set[str]:
    """Expose corrections as history without transferring a support relationship."""
    result = set(seed)
    changed = True
    while changed:
        changed = False
        for claim_id in scoped_ids:
            previous = set(claims[claim_id].get("supersedes", []))
            if claim_id in result or previous & result:
                additions = {claim_id, *previous} - result
                if additions:
                    result.update(additions)
                    changed = True
    return result & scoped_ids


def _question(target, conditions, hypotheses, claims, scoped_ids, active_ids, superseded):
    contract = target["resolution_contract"]
    requirements = contract["information_requirements"]
    required_ids = _unique(
        [
            *target.get("condition_ids", []),
            *(cid for requirement in requirements for cid in requirement.get("condition_ids", [])),
        ]
    )
    selected_hypotheses = [
        hypotheses[hid] for hid in target.get("hypothesis_ids", []) if hid in hypotheses
    ]
    display_condition_ids = _unique(
        [
            *required_ids,
            *(cid for h in selected_hypotheses for cid in h.get("condition_ids", [])),
        ]
    )
    selected_conditions = [conditions[cid] for cid in display_condition_ids if cid in conditions]
    notes, next_steps, covered = [], list(target.get("remaining_gaps", [])), []
    for requirement in requirements:
        coverage = requirement.get("coverage", "unexplored")
        linked = set(requirement.get("linked_claim_ids", []))
        usable = bool(linked) and linked <= active_ids
        if coverage == "not_applicable":
            covered.append("not_applicable")
        elif coverage == "captured" and usable:
            covered.append("captured")
        elif coverage in {"captured", "partial"} and linked & active_ids:
            covered.append("partial")
        else:
            covered.append("unexplored")
        if coverage != "not_applicable" and covered[-1] != "captured":
            next_steps.append(requirement["information_need"])
        if linked - active_ids:
            notes.append(
                f"Requirement {requirement['requirement_id']} has superseded, missing, or out-of-scope evidence links; recorded coverage is not sufficient by itself."
            )
        if coverage == "unavailable":
            notes.append(
                f"Requirement {requirement['requirement_id']} is unavailable; this does not establish an adverse finding."
            )

    if (
        covered
        and all(c == "not_applicable" for c in covered)
        and target.get("coverage") == "not_applicable"
    ):
        resolution = "not_applicable"
    elif (
        covered
        and all(c in {"captured", "not_applicable"} for c in covered)
        and target.get("coverage") == "addressed"
    ):
        resolution = "sufficiently_addressed"
    elif any(c in {"captured", "partial"} for c in covered):
        resolution = "partly_addressed"
    else:
        resolution = "still_open"

    directions, unresolved = [], []
    for cid in required_ids:
        condition = conditions.get(cid)
        if condition is None:
            unresolved.append(f"Required condition {cid} is missing.")
            continue
        linked = set(condition.get("claim_ids", []))
        status = condition.get("status", "unknown")
        if status == "unknown" or not linked or not linked <= active_ids:
            unresolved.append(f"Unresolved proposition: {condition['proposition']}")
            if linked - active_ids:
                notes.append(
                    f"Condition {cid} retains superseded, missing, or out-of-scope evidence links; its recorded direction needs review."
                )
        elif status in {"supported", "challenged", "mixed"}:
            directions.append(status)
        else:
            unresolved.append(f"Condition {cid} has an unrecognized interpretation.")
    if not required_ids or unresolved or resolution == "not_applicable":
        finding = "insufficient_evidence"
    elif "mixed" in directions or {"supported", "challenged"} <= set(directions):
        finding = "mixed"
    elif directions and set(directions) == {"supported"}:
        finding = "supports"
    elif directions and set(directions) == {"challenged"}:
        finding = "challenges"
    else:
        finding = "insufficient_evidence"

    next_steps.extend(unresolved)
    next_steps.extend(contract.get("external_verification_needs", []))
    for hypothesis in selected_hypotheses:
        next_steps.extend(
            f"Hypothesis {hypothesis['hypothesis_id']}: {gap}"
            for gap in hypothesis.get("missing_evidence", [])
        )
    missing_hypotheses = set(target.get("hypothesis_ids", [])) - set(hypotheses)
    if missing_hypotheses:
        notes.append(
            "Some linked hypotheses are missing: " + ", ".join(sorted(missing_hypotheses)) + "."
        )

    seed = set(target.get("relevant_claim_ids", [])) | set(target.get("trigger_claim_ids", []))
    seed.update(cid for r in requirements for cid in r.get("linked_claim_ids", []))
    seed.update(cid for c in selected_conditions for cid in c.get("claim_ids", []))
    seed.update(
        cid
        for h in selected_hypotheses
        for cid in [*h.get("supporting_claim_ids", []), *h.get("challenging_claim_ids", [])]
    )
    evidence_ids = _history_ids(seed, claims, scoped_ids)
    evidence = [
        EvaluationEvidence(**claim, active=cid in active_ids, superseded_by=superseded.get(cid, []))
        for cid, claim in claims.items()
        if cid in evidence_ids
    ]
    if seed - set(claims):
        notes.append(
            "Referenced evidence is missing: " + ", ".join(sorted(seed - set(claims))) + "."
        )
    if any(not item.active for item in evidence):
        notes.append(
            "Superseded claims are retained only as correction history and excluded from active support; replacement claims do not inherit old support relationships."
        )
    if any(
        (set(h.get("supporting_claim_ids", [])) | set(h.get("challenging_claim_ids", [])))
        - active_ids
        for h in selected_hypotheses
    ):
        notes.append(
            "Hypothesis records retain historical links; superseded or out-of-scope links are not current support or challenge."
        )
    notes.append(
        "Quotes remain attributed applicant reports with their recorded provenance; they are not independently verified."
    )
    explanation = (
        f"Information resolution: {resolution.replace('_', ' ')}. "
        f"Recorded target disposition: {target.get('disposition', 'unknown')} ({target.get('disposition_reason', 'No reason recorded')}). "
        "Finding concerns the target's required propositions, not whether the company is favorable. "
        "Every required condition must have a current, in-scope interpretation; related hypotheses are shown without voting or counting them."
    )
    if unresolved:
        explanation += " " + " ".join(unresolved)
    if resolution == "sufficiently_addressed":
        explanation += " Enough information to characterize this question can include an unfavorable answer or accepted uncertainty."
    return EvaluatedQuestion(
        target_id=target["target_id"],
        question=target["case_specific_question"],
        resolution=resolution,
        finding=finding,
        explanation=explanation,
        evidence_note=" ".join(_unique(notes)),
        next_steps=_unique(next_steps),
        criterion_ids=target.get("criterion_ids", []),
        condition_ids=display_condition_ids,
        hypothesis_ids=target.get("hypothesis_ids", []),
        claim_ids=[cid for cid in claims if cid in evidence_ids & active_ids],
        requirements=requirements,
        resolution_contract=contract,
        hypotheses=selected_hypotheses,
        conditions=selected_conditions,
        evidence=evidence,
        interview_attention={
            "disposition": target.get("disposition", "active"),
            "reason": target.get("disposition_reason", ""),
            "remaining_gaps": target.get("remaining_gaps", []),
            "qualification": "Moving on or parking a target does not establish evidence sufficiency or an adverse business finding.",
        },
    )


def build_evaluation(state: dict, phase: Phase, *, source_revision: int | None = None) -> dict:
    """Project the provided snapshot; callers own when and where snapshots are saved."""
    if phase not in {"pre_interview", "post_interview"}:
        raise ValueError("Unknown evaluation phase")
    if phase == "pre_interview" and (
        state.get("started_at")
        or any(t.get("role") == "founder" for t in state.get("transcript", []))
    ):
        raise ValueError(
            "Pre-interview evaluation requires an archived snapshot from before the interview started"
        )
    claims = {c["claim_id"]: c for c in state.get("venture", {}).get("claims", [])}
    conditions = {c["condition_id"]: c for c in state.get("venture", {}).get("conditions", [])}
    hypotheses = {h["hypothesis_id"]: h for h in state.get("venture", {}).get("hypotheses", [])}
    assessments = state.get("assessments", [])
    assessed = {a["turn_id"] for a in assessments}
    answers = [t for t in state.get("transcript", []) if t.get("role") == "founder"]
    unassessed = [t["turn_id"] for t in answers if t["turn_id"] not in assessed]
    scoped_ids = {
        cid
        for cid, c in claims.items()
        if c["source_type"] in {"application", "team_context"}
        or (
            phase == "post_interview"
            and c["source_type"] == "interview"
            and c["source_id"] in assessed
        )
    }
    superseded = _supersession(claims, scoped_ids)
    active_ids = scoped_ids - set(superseded)
    proposal_ids = {
        cid for cid in active_ids if claims[cid]["source_type"] in {"application", "team_context"}
    }
    proposal = [
        field
        for field in state.get("venture", {}).get("business", [])
        if field.get("claim_ids") and set(field["claim_ids"]) <= proposal_ids
    ]
    input_materials = [
        EvaluationInput(
            source_id=state.get(f"{kind}_source_id") or kind, source_type=kind, quote=state[kind]
        )
        for kind in ("application", "team_context")
        if state.get(kind)
    ]
    questions = [
        _question(t, conditions, hypotheses, claims, scoped_ids, active_ids, superseded)
        for t in state.get("plan", {}).get("targets", [])
    ]
    summary = EvaluationSummary()
    summary.established.extend(
        f"Reported in proposal: {field['name']}: {field['value']}"
        for field in proposal
        if field.get("basis") == "reported"
    )
    for question in questions:
        if question.resolution == "sufficiently_addressed":
            summary.established.append(
                "Characterized from attributed evidence: " + question.question
            )
        elif question.resolution == "not_applicable":
            summary.established.append("Recorded as not applicable: " + question.question)
        else:
            summary.unresolved_questions.append(question.question)
        for condition in question.conditions:
            linked = set(condition.claim_ids)
            if condition.status != "unknown" and linked and linked <= active_ids:
                summary.established.append(
                    f"Recorded condition direction ({condition.status}): {condition.proposition}"
                )
            elif condition.condition_id in question.condition_ids:
                summary.unresolved_questions.append(
                    "Unresolved proposition: " + condition.proposition
                )
        summary.next_steps.extend(question.next_steps)
    for criterion in state.get("criterion_map", []):
        label = criterion["criterion_id"]
        linked = set(criterion.get("claim_ids", []))
        current = bool(linked) and linked <= active_ids
        if current:
            summary.favorable_findings.extend(
                f"Recorded criterion assessment ({label}): {item}"
                for item in criterion.get("favorable_indications", [])
            )
            summary.concerns.extend(
                f"Recorded criterion assessment ({label}): {item}"
                for item in criterion.get("concerns", [])
            )
        elif criterion.get("favorable_indications") or criterion.get("concerns"):
            summary.unresolved_questions.append(
                f"Criterion {label} has a recorded interpretation that requires current, in-scope evidence review."
            )
        if not linked or current:
            summary.unresolved_questions.extend(
                f"Criterion {label}: {item}" for item in criterion.get("unknowns", [])
            )
    summary = EvaluationSummary(
        **{key: _unique(values) for key, values in summary.model_dump().items()}
    )
    limits = [
        "This is a deterministic projection of the supplied saved state, not a new model assessment, score, ranking, or admission recommendation.",
        "Established means characterized within attributed records; applicant claims and their exact quotes remain unverified.",
        "Resolution, evidence direction, and interview attention are separate. Moving on supplies no missing evidence. Support for a negative proposition is not automatically favorable.",
        "Findings require all target/requirement conditions; related hypotheses do not vote. Unknown conditions and unavailable information remain unresolved.",
        "Requirements, conditions, and hypotheses preserve recorded rows; superseded or out-of-scope references are excluded from active interpretation and called out separately.",
        "Pre-interview uses application/team context; post-interview additionally uses assessed interview answers. Later answers cannot update an already saved evaluation.",
    ]
    if state.get("mode") == "demo":
        limits.append(
            "Demo interpretations come from limited scripted heuristics; these are not human evaluations or measured model accuracy."
        )
    if phase == "post_interview" and not answers:
        limits.append(
            "No interview answers were recorded; this post-interview evaluation adds no interview evidence, including when finished before Start."
        )
    if phase == "post_interview" and unassessed:
        limits.append(
            "Recorded but unassessed answers are excluded from findings and listed in unassessed_answer_ids."
        )
    profile = state["profile_snapshot"]
    result = Evaluation(
        phase=phase,
        session_id=state["session_id"],
        source_revision=state["revision"] if source_revision is None else source_revision,
        profile_id=profile["profile_id"],
        profile_version=profile["version"],
        mode=state.get("mode", "unknown"),
        summary=summary,
        questions=questions,
        basis=(
            "Application and optional team materials available before the interview."
            if phase == "pre_interview"
            else "Proposal materials and assessed interview answers available in this saved state."
        ),
        proposal=proposal,
        input_materials=input_materials,
        limits=limits,
        unassessed_answer_ids=unassessed if phase == "post_interview" else [],
    )
    return result.model_dump(mode="json")


def compare_evaluations(before: dict, after: dict) -> dict:
    """Compare saved projections, including evidence/contract changes under equal labels."""
    first, second = Evaluation.model_validate(before), Evaluation.model_validate(after)
    if first.phase != "pre_interview" or second.phase != "post_interview":
        raise ValueError("Comparison requires pre_interview followed by post_interview")
    if first.session_id != second.session_id:
        raise ValueError("Cannot compare evaluations from different sessions")
    if (first.profile_id, first.profile_version) != (second.profile_id, second.profile_version):
        raise ValueError(
            "Cannot attribute changes to an interview across different program profiles or versions"
        )
    previous = {q.target_id: q for q in first.questions}
    current = {q.target_id: q for q in second.questions}
    changes = []
    fields = {
        "question": "Question meaning/text changed.",
        "criterion_ids": "Criterion links changed.",
        "condition_ids": "Required or related condition links changed.",
        "hypothesis_ids": "Hypothesis links changed.",
        "resolution_contract": "Resolution contract or requirement coverage/evidence links changed.",
        "conditions": "Recorded condition propositions, directions, qualifications, or evidence links changed.",
        "hypotheses": "Recorded hypothesis mechanisms, directions, gaps, or evidence links changed.",
        "evidence": "Attributed evidence or correction/supersession history changed.",
        "claim_ids": "Active in-scope evidence changed.",
        "next_steps": "Remaining information needs or follow-up steps changed.",
        "explanation": "Recorded disposition or evaluation explanation changed.",
        "interview_attention": "Interview attention changed; evidence sufficiency and business findings are separate.",
        "evidence_note": "Evidence qualifications changed.",
    }
    for tid in _unique([*previous, *current]):
        old, new = previous.get(tid), current.get(tid)
        details = []
        if old is None:
            change, details = (
                "added",
                ["This inquiry target was added after the earlier evaluation."],
            )
        elif new is None:
            change, details = (
                "removed",
                [
                    "This target is absent from the later evaluation; absence does not mean it was resolved."
                ],
            )
        else:
            if old.resolution != new.resolution:
                details.append(
                    f"Information resolution changed from {old.resolution} to {new.resolution}."
                )
            if old.finding != new.finding:
                details.append(
                    f"Recorded evidence direction changed from {old.finding} to {new.finding}."
                )
            for field, message in fields.items():
                if getattr(old, field) != getattr(new, field):
                    details.append(message)
            change = "changed" if details else "unchanged"
            if not details:
                details.append(
                    "No change in the saved question, interpretation, contract, or linked evidence."
                )
        changes.append(
            EvaluationChange(
                target_id=tid,
                question=(new or old).question,
                change=change,
                before_resolution=old.resolution if old else None,
                after_resolution=new.resolution if new else None,
                before_finding=old.finding if old else None,
                after_finding=new.finding if new else None,
                before_attention=(old.interview_attention or {}).get("disposition") if old else None,
                after_attention=(new.interview_attention or {}).get("disposition") if new else None,
                details=details,
            )
        )
    summary = (
        "Saved inquiry targets are compared independently. Changes describe information, interpretations, and evidence; they do not measure founder quality or interview effectiveness."
        if any(c.change != "unchanged" for c in changes)
        else "No changes were found in the saved inquiry targets. This is not evidence of interview effectiveness or founder quality."
    )
    if first.summary != second.summary:
        summary += " The recorded criterion summary or unresolved questions also changed."
    if first.unassessed_answer_ids != second.unassessed_answer_ids:
        summary += " The set of unassessed answers changed; they remain excluded from findings."
    if first.proposal != second.proposal or first.input_materials != second.input_materials:
        summary += " The displayed proposal or original input materials changed."
    return deepcopy(EvaluationComparison(changes=changes, summary=summary).model_dump(mode="json"))
