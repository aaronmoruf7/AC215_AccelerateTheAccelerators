"""Transparent scripted development comparison; no model-quality measurement.

Both arms share the updater, controller, source cards, profile, application,
founder facts and turn budget. Only the planner's question policy differs.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from interviewer.configuration import ROOT, Configuration, digest
from interviewer.controller import InterviewController
from interviewer.models import AnswerRequest, Candidate, CreateSession, PlanBundle
from interviewer.providers import DemoProvider
from interviewer.retrieval import RetrievalService
from interviewer.storage import create_store

APPLICATION = (
    "We build industrial quotation software for machine shops. Calendar deployment "
    "fell from six weeks with two staff to two weeks with six staff. The cause of "
    "the change and the opportunity for reusable learning remain to be characterized."
)
TURN_BUDGET = 4
FACTS = {
    "problem_value": "We interviewed three machine-shop operators. Their manual quotation workflow causes a time problem: copying measurements into spreadsheets before estimating each job.",
    "execution_capability": "Our team built the first working prototype. I led the integration work and our second founder owns the next customer pilot.",
    "opportunity_conditions": "If the same connector can transfer to adjacent shops, we could expand into job planning. We would test demand through customer interviews and a paid workflow pilot first.",
    "critical_dependency": "The next obstacle is access to a supplier interface. We will test the integration in a sandbox and decide whether to proceed based on error rates.",
}
CASES = {
    "positive": "We reused the same connector on three comparable projects. Logged engineering work fell from 80 hours to 20 hours. These are reported observations and original logs have not been inspected.",
    "unavailable": "We do not know the actual effort and cannot supply a concrete reuse example during this interview.",
}
CHECKLIST = (
    ("problem_value", "What customer problem does your product address?"),
    ("execution_capability", "What has your team built or accomplished?"),
    (
        "repeatable_delivery",
        "What progress have you made with delivery, reuse and measured effort?",
    ),
    ("opportunity_conditions", "How could your initial product expand into a larger opportunity?"),
    ("critical_dependency", "What is the most important obstacle and next test?"),
)


def target_keys(session: dict, target: dict) -> list[str]:
    return [
        c["canonical_key"]
        for c in session["venture"]["conditions"]
        if c["condition_id"] in target["condition_ids"]
    ]


class FixedChecklistProvider(DemoProvider):
    """Frozen question order with the same mandatory state and action guards.

    An ineligible target is skipped, never forcibly reopened. This guard is
    required for safe controller use; it is recorded and is not semantic planning.
    """

    def plan(self, session: dict, passages: list[dict]) -> PlanBundle:
        proposed = super().plan(session, passages)
        asked_text = {t["text"] for t in session["transcript"] if t["role"] == "interviewer"}
        skipped = []
        candidate = None
        for key, question in CHECKLIST:
            if question in asked_text:
                continue
            target = next(
                (t for t in session["plan"]["targets"] if key in target_keys(session, t)), None
            )
            if not target or target["disposition"] != "active":
                skipped.append(
                    {"canonical_key": key, "reason": "Target absent or not active; guard retained."}
                )
                continue
            candidate = Candidate(
                candidate_id="new:fixed_candidate",
                action="ask",
                purpose="fill_gap",
                inquiry_target_id=target["target_id"],
                condition_ids=target["condition_ids"],
                criterion_ids=target["criterion_ids"],
                requirement_ids=[
                    r["requirement_id"]
                    for r in target["resolution_contract"]["information_requirements"]
                ],
                contract_version=target["resolution_contract"]["contract_version"],
                text=question,
                rationale="Next eligible question in the frozen development checklist.",
                answer_distinction="The shared updater records supplied evidence, including negative findings and unavailable information.",
                source_chunk_ids=[p["chunk_id"] for p in passages if p.get("chunk_id")],
                mandate_relevance=2,
                discrimination=2,
                answerability=2,
                burden=1,
                estimated_seconds=45,
            )
            break
        if candidate is None:
            candidate = Candidate(
                candidate_id="new:fixed_finish",
                action="finish",
                purpose="finish",
                rationale="No unasked eligible question remains in the fixed checklist.",
            )
        proposed.candidates = [candidate]
        self.last_call.update(
            provider="scripted_demo_fixed_checklist", checklist_guard_skips=skipped
        )
        return proposed


def run_arm(case: str, arm: str, database_path: Path) -> dict:
    config = Configuration()
    # Identical explicit experimental budget override, pinned in both snapshots.
    config.profiles["yc_public_guidance"]["interview_format"]["max_turns"] = TURN_BUDGET
    config.profiles["yc_public_guidance"]["interview_format"]["time_basis"] += (
        " Comparison harness uses a four-turn untimed budget in both arms."
    )
    url = f"sqlite:///{database_path}"
    retrieval = RetrievalService(url, "hash")
    cards = retrieval.ingest_cards()
    provider_class = DemoProvider if arm == "adaptive" else FixedChecklistProvider
    controller = InterviewController(
        create_store(url),
        retrieval,
        config,
        lambda mode, runtime: provider_class(runtime),
        mode="demo",
    )
    session = controller.create(
        CreateSession(
            profile_id="yc_public_guidance",
            application=APPLICATION,
            sector="industrial software",
            stage="early pilots",
            clock_mode="untimed",
        )
    )
    if session["status"] != "ready":
        raise RuntimeError(f"{arm} initialization failed: {session['error']}")
    session = controller.start(session["session_id"], session["revision"])
    facts = {**FACTS, "repeatable_delivery": CASES[case]}
    questions = []
    while session["status"] == "active":
        question = session["pending_question"]
        target = next(
            t for t in session["plan"]["targets"] if t["target_id"] == question["inquiry_target_id"]
        )
        keys = target_keys(session, target)
        key = next((k for k in keys if k in facts), None)
        if key is None:
            raise RuntimeError(f"Fixture has no declared answer for target keys {keys}")
        answer = facts[key]
        question_record = {
            "position": len(questions) + 1,
            "question_id": question["question_id"],
            "text": question["text"],
            "target_id": target["target_id"],
            "canonical_keys": keys,
            "criterion_ids": question["criterion_ids"],
            "requirement_ids": question["requirement_ids"],
            "scripted_founder_answer": answer,
        }
        session = controller.answer(
            session["session_id"],
            AnswerRequest(
                expected_revision=session["revision"],
                client_message_id=f"comparison-{case}-{arm}-{len(questions)}",
                answer=answer,
            ),
        )
        if session["status"] == "error":
            raise RuntimeError(f"{arm} answer processing failed: {session['error']}")
        after = next(t for t in session["plan"]["targets"] if t["target_id"] == target["target_id"])
        question_record.update(
            coverage_after=after["coverage"],
            disposition_after=after["disposition"],
            disposition_reason=after["disposition_reason"],
            claim_ids=after["relevant_claim_ids"],
        )
        questions.append(question_record)
    if session["status"] != "finished":
        raise RuntimeError(f"Unexpected terminal status: {session['status']}")
    normalized = [" ".join(q["text"].lower().split()) for q in questions]
    target_visits = Counter(q["target_id"] for q in questions)
    targets = session["plan"]["targets"]
    return {
        "arm": arm,
        "provider": "scripted_demo",
        "live_model_calls": False,
        "application_hash": digest(APPLICATION),
        "founder_facts_hash": digest(facts),
        "profile_snapshot_hash": session["snapshot_hashes"]["profile_snapshot"],
        "turn_budget": TURN_BUDGET,
        "clock_mode": "untimed",
        "stop_reason": session["stop_reason"],
        "retrieval": retrieval.info,
        "card_ingestion": cards,
        "questions": questions,
        "mechanical_counts": {
            "questions_released": len(questions),
            "distinct_targets_asked": len(target_visits),
            "addressed_targets": sum(t["coverage"] == "addressed" for t in targets),
            "parked_targets": sum(t["disposition"] == "parked" for t in targets),
            "unexplored_targets": sum(t["coverage"] == "unexplored" for t in targets),
            "exact_duplicate_questions": len(normalized) - len(set(normalized)),
            "additional_visits_to_same_target": sum(
                max(0, count - 1) for count in target_visits.values()
            ),
        },
        "semantic_redundancy": "Not human-evaluated. A repeated target can be a useful follow-up.",
        "targets": [
            {
                "target_id": t["target_id"],
                "canonical_keys": target_keys(session, t),
                "coverage": t["coverage"],
                "disposition": t["disposition"],
                "remaining_gaps": t["remaining_gaps"],
                "resolution_contract": t["resolution_contract"],
            }
            for t in targets
        ],
        "claims": session["venture"]["claims"],
        "checklist_guard_skips": [
            skip
            for call in session["model_calls"]
            for skip in call.get("checklist_guard_skips", [])
        ],
    }


def run_comparison(database_directory: Path) -> dict:
    cases = []
    for case, evidence_answer in CASES.items():
        arms = {
            arm: run_arm(case, arm, database_directory / f"{case}-{arm}.sqlite")
            for arm in ("adaptive", "fixed_checklist")
        }
        same_inputs = all(
            arms["adaptive"][key] == arms["fixed_checklist"][key]
            for key in (
                "application_hash",
                "founder_facts_hash",
                "profile_snapshot_hash",
                "turn_budget",
                "clock_mode",
            )
        )
        if not same_inputs:
            raise RuntimeError("Comparison arm inputs diverged")
        cases.append(
            {
                "case": case,
                "application": APPLICATION,
                "scripted_founder_facts": {**FACTS, "repeatable_delivery": evidence_answer},
                "same_inputs_verified": same_inputs,
                "arms": arms,
            }
        )
    return {
        "comparison_version": "1.0.0",
        "evaluation_kind": "synthetic_scripted_development_comparison",
        "human_review_status": "not_yet_reviewed",
        "decisions_experiment": "off",
        "fixed_checklist": [{"canonical_key": key, "question": q} for key, q in CHECKLIST],
        "case_count": len(cases),
        "cases": cases,
        "interpretation_limits": [
            "The planner and updater are deterministic scripts, not live models.",
            "Both arms use the same updater; automatic target labels are implementation output, not independent evaluation.",
            "Answers are selected from disclosed target-specific facts, so wording sensitivity is not measured.",
            "The fixed order is one team-authored comparator, not an optimized checklist or real institutional practice.",
            "Exact duplicate counts do not establish semantic redundancy or question usefulness.",
            "Two development cases do not establish statistical significance, generalization or admissions validity.",
            "Untimed equal-turn comparison does not measure human response time or live-model latency.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "evidence/comparison.json")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="interviewer-comparison-") as temporary:
        result = run_comparison(Path(temporary))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(
        json.dumps(
            {
                "output": str(args.out),
                "cases": result["case_count"],
                "same_inputs_verified": all(c["same_inputs_verified"] for c in result["cases"]),
                "live_model_calls": False,
                "human_review_status": result["human_review_status"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
