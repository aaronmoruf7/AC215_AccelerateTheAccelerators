"""Complete an explicit live synthetic interview and verify its saved artifacts.

Requires authorized provider credentials and a prepared DATABASE_URL. No fallback.
Tests inject controllers; importing this module never calls a paid model.
"""

from __future__ import annotations

import argparse
import json
import os
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from interviewer.bootstrap import build_controller
from interviewer.configuration import Configuration
from interviewer.evaluation import Evaluation, compare_evaluations
from interviewer.models import AnswerRequest, CreateSession

APPLICATION = (
    "Synthetic demo: we make quotation software for machine shops. Calendar delivery fell "
    "from six weeks with two staff to two weeks with six staff. We are investigating whether "
    "reusable technology or changed staffing explains the change."
)
ANSWER = (
    "We reused one connector across three comparable projects and logged engineering work "
    "falling from 80 hours to 20 hours. These are founder-reported numbers; we can supply the logs later."
)


def _historical_graph(graph: dict) -> dict:
    return {key: value for key, value in graph.items() if key not in {"current_revision", "revisions"}}


def _historical_explanation(explanation: dict) -> dict:
    return {key: value for key, value in explanation.items() if key != "current_revision"}


def _opening_reads(controller, state: dict) -> dict:
    """Capture views before the answer so a later read can detect future leakage."""
    sid, revision = state["session_id"], state["revision"]
    before = deepcopy(controller.store.get(sid))
    history = deepcopy(controller.store.history(sid))
    graph = controller.graph(sid, revision=revision)
    explanation = controller.explain(sid, "question", state["pending_question"]["question_id"])
    return {
        "graph": graph,
        "question_explanation": explanation,
        "reads_preserved_state": controller.store.get(sid) == before,
        "reads_preserved_history": controller.store.history(sid) == history,
    }


def _verify_read_views(controller, state: dict, opening: dict, captured: dict) -> dict:
    sid, revision = state["session_id"], state["revision"]
    before = deepcopy(controller.store.get(sid))
    history = deepcopy(controller.store.history(sid))
    revisions = [snapshot["revision"] for snapshot in history]
    question = opening["pending_question"]
    historical = controller.graph(sid, revision=opening["revision"])
    current = controller.graph(sid, revision=revision)
    evolution = controller.evolution(sid, revision=revision, baseline_revision=opening["revision"])
    question_explanation = controller.explain(sid, "question", question["question_id"])
    answer_explanations = [
        controller.explain(sid, "answer", event["turn_id"])
        for event in state.get("transcript", []) if event.get("role") == "founder"
    ]
    finish_explanation = controller.explain(sid, "finish")
    evaluations = controller.evaluations(sid)
    after, after_history = controller.store.get(sid), controller.store.history(sid)
    archived = {snapshot["revision"]: snapshot for snapshot in history}

    def attributed(explanation):
        snapshot = archived.get(explanation.get("as_of_revision"))
        if snapshot is None or explanation.get("session_id") != sid:
            return False
        claims = {claim["claim_id"]: claim for claim in snapshot["venture"]["claims"]}
        chunks = {chunk["chunk_id"]: chunk for lookup in snapshot["lookups"] for chunk in lookup.get("chunks", [])}
        return (
            all(claim == claims.get(claim.get("claim_id")) for claim in explanation.get("claims", []))
            and all(chunk == chunks.get(chunk.get("chunk_id")) for chunk in explanation.get("context", []))
        )

    checks = {
        "opening_reads_preserved_state_and_history": captured["reads_preserved_state"] and captured["reads_preserved_history"],
        "history_complete_and_session_scoped": bool(history)
        and revisions == list(range(revision + 1))
        and all(snapshot.get("session_id") == sid for snapshot in history),
        "history_matches_current_store": bool(history) and history[-1] == before,
        "graph_revisions_exact": historical.get("session_id") == current.get("session_id") == sid
        and historical.get("as_of_revision") == opening["revision"]
        and current.get("as_of_revision") == revision,
        "historical_graph_unchanged": _historical_graph(historical) == _historical_graph(captured["graph"]),
        "historical_question_explanation_unchanged": _historical_explanation(question_explanation)
        == _historical_explanation(captured["question_explanation"]),
        "evolution_uses_exact_boundaries": evolution.get("session_id") == sid
        and evolution.get("as_of_revision") == revision
        and evolution.get("changes", {}).get("available") is True
        and evolution["changes"].get("baseline_revision") == opening["revision"]
        and evolution["changes"].get("as_of_revision") == revision
        and evolution.get("graph") == current,
        "finished_strategy_has_no_next_question": evolution.get("strategy", {}).get("status") == "finished"
        and evolution["strategy"].get("selected_is_next_question") is False,
        "explanations_use_saved_evidence": all(attributed(item) for item in [question_explanation, *answer_explanations, finish_explanation]),
        "answer_explanations_match_assessments": bool(answer_explanations) and all(
            item.get("answer") in before["transcript"]
            and item.get("assessment") in before["assessments"]
            and item["answer"].get("turn_id") == item["assessment"].get("turn_id") == item.get("record_id")
            for item in answer_explanations
        ),
        "finish_explanation_matches_saved_finish": finish_explanation.get("kind") == "finish"
        and finish_explanation.get("as_of_revision") == revision
        and finish_explanation.get("stop_reason") == before.get("stop_reason"),
        "evaluation_read_matches_saved_snapshots": evaluations == before.get("evaluations"),
        "reads_preserved_state": after == before,
        "reads_preserved_revision_and_model_calls": after.get("revision") == before.get("revision")
        and after.get("model_calls") == before.get("model_calls"),
        "reads_preserved_history": after_history == history,
    }
    return {
        "passed": all(checks.values()), "checks": checks, "history_revisions": revisions,
        "opening_graph": historical, "current_graph": current, "evolution": evolution,
        "question_explanation": question_explanation, "answer_explanations": answer_explanations,
        "finish_explanation": finish_explanation,
    }


def run_live_smoke(controller) -> dict:
    """Run through Finish and return evidence plus explicit pass/fail checks.

    A successful request or a healthy service alone cannot pass. A failed update
    is preserved as an error rather than hidden behind a forced completion.
    """
    runtime = deepcopy(controller.config.runtime)
    provider = runtime.get("provider", "openai")
    retrieval = deepcopy(controller.retrieval.info)
    state, before, persisted, failure = {}, None, None, None
    ready_revision, calls_before_finish = None, None
    ready = started = answered = finish_requested = False
    opening, opening_views, read_verification = None, None, None
    stage = "initialize"
    try:
        state = controller.create(
            CreateSession(
                application=APPLICATION,
                sector="industrial software",
                stage="early pilots",
                clock_mode="untimed",
            )
        )
        ready = state.get("status") == "ready"
        if ready:
            ready_revision = state["revision"]
            before = deepcopy((state.get("evaluations") or {}).get("pre_interview"))
            stage = "start"
            state = controller.start(state["session_id"], state["revision"])
            started = state.get("status") == "active" and bool(state.get("pending_question"))
        if started:
            opening = deepcopy(state)
            stage = "opening_read_verification"
            opening_views = _opening_reads(controller, state)
            stage = "answer"
            state = controller.answer(
                state["session_id"],
                AnswerRequest(
                    expected_revision=state["revision"],
                    client_message_id=str(uuid4()),
                    answer=ANSWER,
                ),
            )
            answered = any(
                t.get("role") == "founder" and t.get("text") == ANSWER
                for t in state.get("transcript", [])
            )
        if answered and state.get("status") in {"active", "finished"} and not state.get("error"):
            stage = "finish"
            calls_before_finish = deepcopy(state.get("model_calls", []))
            finish_requested = True
            state = controller.finish(state["session_id"], state["revision"])
            stage = "read_saved_result"
            persisted = controller.get(state["session_id"])
            stage = "finished_read_verification"
            read_verification = _verify_read_views(controller, state, opening, opening_views)
        if state.get("error") or state.get("status") == "error":
            failure = {
                "stage": state.get("recovery_stage") or stage,
                "reason": "The session contains a recorded error; it was not force-finished.",
            }
    except Exception as exc:
        # Preserve the latest available session without exposing raw error bodies.
        failure = {"stage": stage, "error_type": type(exc).__name__}
        if state.get("session_id"):
            try:
                state = controller.get(state["session_id"])
            except Exception:
                pass

    calls = state.get("model_calls", [])
    successful = [call for call in calls if call.get("status") == "succeeded"]
    evaluations = state.get("evaluations") or {}
    pre, post, comparison = (
        evaluations.get(key) for key in ("pre_interview", "post_interview", "comparison")
    )
    evaluation_valid = comparison_valid = False
    if pre and post and comparison is not None:
        try:
            pre_model, post_model = Evaluation.model_validate(pre), Evaluation.model_validate(post)
            evaluation_valid = (
                pre_model.phase == "pre_interview"
                and post_model.phase == "post_interview"
                and pre_model.session_id == post_model.session_id == state.get("session_id")
                and pre_model.mode == post_model.mode == "live"
                and ready_revision is not None
                and pre_model.source_revision <= ready_revision
                and post_model.source_revision == state.get("revision")
            )
            comparison_valid = compare_evaluations(pre, post) == comparison
        except (ValueError, TypeError, KeyError):
            pass
    report = state.get("report") or {}
    answer_ids = {
        t.get("turn_id") for t in state.get("transcript", []) if t.get("role") == "founder"
    }
    assessed_ids = {a.get("turn_id") for a in state.get("assessments", [])}
    public_originals = [
        chunk
        for lookup in state.get("lookups", [])
        for chunk in lookup.get("chunks", [])
        if chunk.get("original_or_derived") == "original"
        and chunk.get("scope") in {"program_guidance", "shared_knowledge"}
        and chunk.get("chunk_id")
        and chunk.get("source_id")
        and chunk.get("text")
        and str(chunk.get("url", "")).startswith(("https://", "http://"))
    ]

    def correct_model(call):
        model_key = "planner_model" if call.get("stage") == "plan" else "updater_model"
        return (
            call.get("stage") in {"initialize", "update", "plan"}
            and call.get("provider") == provider
            and call.get("mode") == "live"
            and bool(call.get("model"))
            and call["model"] == runtime.get(model_key)
        )

    checks = {
        "live_mode": controller.mode == state.get("mode") == "live",
        "prepared_ready": ready,
        "started_with_question": started,
        "synthetic_answer_recorded": answered,
        "finish_requested": finish_requested,
        "finished": state.get("status") == "finished",
        "real_embeddings": retrieval.get("mode") == "sentence_transformers"
        and bool(retrieval.get("embedding_model")),
        "configured_provider_pinned": (state.get("runtime_snapshot") or {}).get(
            "provider", "openai"
        )
        == provider
        and provider in {"openai", "google_vertex"},
        "initialize_succeeded": any(call.get("stage") == "initialize" for call in successful),
        "update_succeeded": any(call.get("stage") == "update" for call in successful),
        "plan_succeeded": any(call.get("stage") == "plan" for call in successful),
        "interview_plan_succeeded": any(
            call.get("stage") == "plan" and call.get("phase") == "interview" for call in successful
        ),
        "configured_live_models_used": bool(calls) and all(correct_model(call) for call in calls),
        "no_failed_calls": bool(calls)
        and all(call.get("status") == "succeeded" for call in calls)
        and all(call.get("proposal_status", "accepted") == "accepted" for call in calls)
        and not state.get("error"),
        "answer_assessed": bool(state.get("assessments"))
        and bool(answer_ids)
        and answer_ids <= assessed_ids,
        "public_original_retrieved": bool(public_originals),
        "report_present": bool(report) and report.get("mode") == "live",
        "pre_evaluation_frozen": before is not None and before == pre,
        "pre_post_evaluations_valid": evaluation_valid,
        "comparison_matches_snapshots": comparison_valid,
        "report_contains_evaluations": bool(report) and report.get("evaluations") == evaluations,
        "no_unassessed_answers": bool(answer_ids)
        and not (answer_ids - assessed_ids)
        and report.get("unassessed_answer_ids") == []
        and (post or {}).get("unassessed_answer_ids") == [],
        "finish_makes_no_model_calls": calls_before_finish is not None
        and calls_before_finish == calls,
        "evaluations_and_report_saved": persisted is not None
        and persisted.get("evaluations") == evaluations
        and persisted.get("report") == report,
        "no_run_exception": failure is None,
        "saved_views_read_only_and_historically_consistent": bool(read_verification) and read_verification["passed"],
    }
    opening_question = (opening or {}).get("pending_question") or {}
    opening_target = next((target for target in (opening or {}).get("plan", {}).get("targets", [])
                           if target["target_id"] == opening_question.get("inquiry_target_id")), None)
    opening_assessments = [assessment for assessment in state.get("assessments", [])
                           if assessment.get("question_id") == opening_question.get("question_id")]
    return {
        "schema_version": "1.0.0",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "passed": all(checks.values()),
        "checks": checks,
        "failure": failure,
        "provider": provider,
        "retrieval": retrieval,
        "public_original_chunk_ids": list(
            dict.fromkeys(chunk["chunk_id"] for chunk in public_originals)
        ),
        "interaction": {
            "opening_revision": (opening or {}).get("revision"),
            "opening_question": deepcopy(opening_question) or None,
            "opening_target": deepcopy(opening_target),
            "resolution_contract": deepcopy((opening_target or {}).get("resolution_contract")),
            "synthetic_answer": ANSWER,
            "recorded_assessments": deepcopy(opening_assessments),
            "reported_responsiveness": [item.get("responsiveness") for item in opening_assessments],
            "answer_alignment": "not_evaluated",
            "qualification": "The fixed synthetic answer is not adapted to the live opening. Recorded responsiveness is the updater's assessment, not an independent semantic quality check; compare the actual question and contract manually.",
        },
        "read_verification": read_verification,
        "session": deepcopy(state),
        "limitations": [
            "Synthetic smoke input verifies execution and saved artifacts, not interview quality or admissions judgment.",
            "A returned public original proves retrieval was exercised, not that a passage was relevant or faithfully used. A legitimate no_lookup path does not satisfy this smoke's RAG exercise check.",
            "Historical view checks test exact saved records and read-only behavior; they do not validate the semantic entailment of a claim or an assessment.",
            "This result does not verify course-credit eligibility or deployment outside the environment where it ran.",
        ],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("evidence/live_smoke.json"))
    parser.add_argument("--overwrite", action="store_true", help="Explicitly replace an existing output artifact")
    parser.add_argument(
        "--release", type=Path, help="Replay a pinned corpus release before the smoke run"
    )
    parser.add_argument("--data-dir", type=Path, help="Writable corpus/model data directory")
    args = parser.parse_args(argv)
    if args.output.is_symlink() or (args.output.exists() and (not args.overwrite or not args.output.is_file())):
        print("BLOCKED: Output already exists or is a symlink. Choose a new --output, or use --overwrite for an ordinary file. No live requests made.")
        return 2
    config = Configuration()
    provider = config.runtime.get("provider", "openai")
    if provider == "openai" and not os.getenv("OPENAI_API_KEY"):
        print("BLOCKED: OPENAI_API_KEY is not configured. No live requests made.")
        return 2
    if provider == "google_vertex" and not config.runtime.get("google_project_id"):
        print("BLOCKED: GOOGLE_CLOUD_PROJECT is not configured. No live requests made.")
        return 2
    url = os.getenv("DATABASE_URL")
    if not url:
        print("BLOCKED: DATABASE_URL must identify the prepared index. No live requests made.")
        return 2
    try:
        controller = build_controller(
            mode="live",
            embedding_backend="sentence_transformers",
            database_url=url,
            data_dir=args.data_dir,
            corpus_release=args.release,
        )
        artifact = run_live_smoke(controller)
    except Exception as exc:
        artifact = {
            "schema_version": "1.0.0",
            "passed": False,
            "checks": {"setup_succeeded": False},
            "failure": {"stage": "setup", "error_type": type(exc).__name__},
            "session": None,
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.output.is_symlink():
        print("BLOCKED: Refusing to write an artifact through a symlink.")
        return 2
    with args.output.open("w" if args.overwrite else "x", encoding="utf-8") as output:
        output.write(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n")
    print(
        json.dumps(
            {
                "passed": artifact["passed"],
                "failed_checks": [key for key, passed in artifact["checks"].items() if not passed],
                "provider": provider,
                "artifact": str(args.output),
            }
        )
    )
    return 0 if artifact["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
