"""Scripted counterfactuals from one synthetic preparation, with saved histories.

This deliberately narrow fixture is not a general session-forking API. No caller
application or existing session ID can be supplied, and no live provider is used.
"""

from __future__ import annotations

from copy import deepcopy

from .configuration import digest
from .controller import InterviewController
from .demo_provider import DemoProvider
from .models import AnswerRequest, CreateSession
from .state import new_id

APPLICATION = (
    "We make industrial quotation software for machine shops. Across two installations, "
    "delivery fell from six weeks with two staff to two weeks with six staff. "
    "We do not yet know whether calendar speed means reusable learning."
)
POSITIVE_ANSWER = (
    "We reused the same connector on three comparable projects. Logged engineering work "
    "fell from 80 hours to 20 hours. Scope was comparable and the logs can be supplied later."
)
BRANCHES = (
    {
        "id": "positive",
        "label": "Concrete reuse and measured effort",
        "answer": POSITIVE_ANSWER,
    },
    {
        "id": "adverse",
        "label": "Explicit bespoke work, adequately characterized",
        "answer": "Every installation remains bespoke and no components have transferred to another customer.",
    },
    {
        "id": "ambiguous",
        "label": "Calendar and staffing only, still insufficient",
        "answer": "Delivery went from six weeks with two staff to two weeks with six staff. The calendar is faster.",
    },
    {
        "id": "correction",
        "label": "Later correction",
        "answer": "Correction: the supposedly reused connector was rebuilt for each customer; the original reuse claim was wrong.",
        "preceding_answers": [POSITIVE_ANSWER],
    },
)


class ContrastDemoError(ValueError):
    """A safe, user-facing failure of the scripted demonstration."""


def _provider(mode, runtime):
    if mode != "demo":
        raise ContrastDemoError("Contrasting answers requires scripted demo mode")
    return DemoProvider(runtime)


def _canonical_baseline(value):
    """Ignore ownership/lineage only; retain all evidence, record IDs and clocks."""
    if isinstance(value, dict):
        return {
            key: _canonical_baseline(item)
            for key, item in value.items()
            if key not in {"session_id", "demo_lineage"}
        }
    if isinstance(value, list):
        return [_canonical_baseline(item) for item in value]
    return value


def _remap_owner(value, source_id, branch_id):
    if isinstance(value, dict):
        return {
            key: branch_id if key == "session_id" and item == source_id
            else _remap_owner(item, source_id, branch_id)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_remap_owner(item, source_id, branch_id) for item in value]
    return value


def _validate_history(history):
    if not history or [row["revision"] for row in history] != list(range(len(history))):
        raise ContrastDemoError("The synthetic preparation requires complete consecutive history")
    for state in history:
        if state["application"] != APPLICATION or state["team_context"]:
            raise ContrastDemoError("Only the built-in synthetic application may be branched")
        if any(turn["role"] == "founder" for turn in state["transcript"]):
            raise ContrastDemoError("The common baseline must precede every founder answer")
        for lookup in state["lookups"]:
            if lookup.get("filters", {}).get("scope") == "venture_private" or any(
                chunk.get("scope") == "venture_private" or chunk.get("session_id")
                for chunk in lookup.get("chunks", [])
            ):
                # Private chunk identities include session ownership. Refuse to
                # copy them instead of leaving graph references in another scope.
                raise ContrastDemoError("This fixture cannot clone retrieved private context")


def _clone_history(controller, history, demo_id, branch_id, prepared_revision):
    session_id = new_id("session")
    source_id = history[-1]["session_id"]
    lineage = {
        "demo_id": demo_id,
        "fixture_version": "industrial-contrast-v1",
        "branch_id": branch_id,
        "source_session_id": source_id,
        "source_prepared_revision": prepared_revision,
        "source_opening_revision": history[-1]["revision"],
        "synthetic_only": True,
    }
    # The application is the only private input at this boundary. Reindex its
    # exact synthetic text with the destination owner; never copy private rows.
    controller.retrieval.ingest_private(session_id, APPLICATION, "application", "Applicant application")
    with controller.store.session_lock(session_id):
        for original in history:
            state = _remap_owner(original, source_id, session_id)
            state["demo_lineage"] = deepcopy(lineage)
            if state["revision"] == 0:
                controller.store.create(state)
            else:
                controller.store.save(state, expected_revision=state["revision"] - 1)
    return controller.store.get(session_id)


def _target(state, target_id):
    return next(row for row in state["plan"]["targets"] if row["target_id"] == target_id)


def _answer(controller, state, text):
    updated = controller.answer(
        state["session_id"],
        AnswerRequest(
            expected_revision=state["revision"],
            client_message_id=new_id("demo_message"),
            answer=text,
        ),
    )
    if updated["status"] != "active":
        raise ContrastDemoError(
            "The synthetic answer did not produce an active follow-up; inspect its saved session"
        )
    return updated


def run_contrast_demo(controller: InterviewController) -> dict:
    """Create a fixed synthetic baseline and four isolated, inspectable branches.

    The input supplies configuration, persistence, retrieval and clock ports.
    Its provider factory is deliberately not used: this demo always constructs
    DemoProvider, so an injected live factory cannot accidentally incur LLM cost.
    Failures may leave labeled partial synthetic sessions for inspection; this
    multi-session operation is not a cross-session database transaction.
    """
    if controller.mode != "demo":
        raise ContrastDemoError("Contrasting answers is available only in demo mode")
    profile = controller.config.profiles.get("yc_public_guidance")
    if not profile or profile["interview_format"]["max_turns"] < 3:
        raise ContrastDemoError("The contrast fixture requires the YC demo profile and at least three turns")
    ctl = InterviewController(
        controller.store, controller.retrieval, controller.config, _provider,
        mode="demo", clock=controller.clock,
    )
    demo_id = new_id("contrast_demo")
    prepared = ctl.create(CreateSession(
        application=APPLICATION, sector="industrial software", stage="early pilots",
        profile_id="yc_public_guidance", clock_mode="untimed",
    ))
    if prepared["status"] != "ready":
        raise ContrastDemoError("The synthetic application could not be prepared; inspect its saved session")
    prepared_revision = prepared["revision"]
    opened = ctl.start(prepared["session_id"], prepared_revision)
    history = deepcopy(ctl.store.history(opened["session_id"]))
    _validate_history(history)
    baseline = history[-1]
    opening = baseline["pending_question"]
    compared_target_id = opening["inquiry_target_id"]
    fingerprint = digest(_canonical_baseline(baseline))
    baseline_conditions = {
        condition["canonical_key"]
        for condition in baseline["venture"]["conditions"]
        if condition["condition_id"] in _target(baseline, compared_target_id)["condition_ids"]
    }
    if "repeatable_delivery" not in baseline_conditions:
        raise ContrastDemoError("The configured opening no longer investigates the fixture's delivery target")

    branches, states, original_claims = [], {}, {}
    for fixture in BRANCHES:
        branch_id = fixture["id"]
        cloned = _clone_history(ctl, history, demo_id, branch_id, prepared_revision)
        branch_fingerprint = digest(_canonical_baseline(cloned))
        state = cloned
        preceding = fixture.get("preceding_answers", [])
        for text in preceding:
            state = _answer(ctl, state, text)
        before_revision = state["revision"]
        before_target = deepcopy(_target(state, compared_target_id))
        original_claims[branch_id] = deepcopy(state["venture"]["claims"])
        state = _answer(ctl, state, fixture["answer"])
        target = _target(state, compared_target_id)
        states[branch_id] = state
        branches.append({
            "id": branch_id, "label": fixture["label"], "answer": fixture["answer"],
            "kind": "correction_sequence" if preceding else "single_answer",
            "preceding_answers": list(preceding),
            "session_id": state["session_id"], "baseline_revision": baseline["revision"],
            "before_revision": before_revision, "after_revision": state["revision"],
            "compared_target_id": compared_target_id,
            "baseline_fingerprint": branch_fingerprint,
            "before_target_disposition": before_target["disposition"],
            "target_disposition": target["disposition"], "coverage": target["coverage"],
            "remaining_gaps": deepcopy(target["remaining_gaps"]),
            "next_question": deepcopy(state["pending_question"]),
            "assessment": deepcopy(state["assessment"]),
            "condition_findings": [
                deepcopy(condition) for condition in state["venture"]["conditions"]
                if condition["condition_id"] in target["condition_ids"]
            ],
            "hypotheses": [
                deepcopy(hypothesis) for hypothesis in state["venture"]["hypotheses"]
                if set(hypothesis["condition_ids"]) & set(target["condition_ids"])
            ],
        })

    rows = {row["id"]: row for row in branches}

    def closes_and_advances(row):
        return (row["target_disposition"] == "closed_for_now" and row["coverage"] == "addressed"
                and not row["remaining_gaps"]
                and row["next_question"]["inquiry_target_id"] != compared_target_id)

    def probes_same(row):
        return (row["target_disposition"] == "active" and row["coverage"] == "partial"
                and bool(row["remaining_gaps"])
                and row["next_question"]["inquiry_target_id"] == compared_target_id
                and row["next_question"]["text"] != opening["text"])

    correction = states["correction"]
    prior_claims = original_claims["correction"]
    prior_interview_ids = {c["claim_id"] for c in prior_claims if c["source_type"] == "interview"}
    checks = {
        "same_prepared_records_and_opening": all(row["baseline_fingerprint"] == fingerprint for row in branches),
        "distinct_session_owners": len({baseline["session_id"], *(row["session_id"] for row in branches)}) == len(branches) + 1,
        "source_baseline_unchanged": ctl.store.history(baseline["session_id"]) == history,
        "positive_closes_and_advances": closes_and_advances(rows["positive"]),
        "adverse_closes_and_advances": closes_and_advances(rows["adverse"]),
        "ambiguous_retains_gap_and_probes": probes_same(rows["ambiguous"]),
        "actual_next_action_differs": (
            rows["positive"]["next_question"]["inquiry_target_id"] != rows["ambiguous"]["next_question"]["inquiry_target_id"]
            and rows["positive"]["next_question"]["text"] != rows["ambiguous"]["next_question"]["text"]
        ),
        "adverse_evidence_is_distinct_from_adequacy": (
            any(c["canonical_key"] == "repeatable_delivery" and c["status"] == "supported"
                for c in rows["positive"]["condition_findings"])
            and any(c["canonical_key"] == "repeatable_delivery" and c["status"] == "challenged"
                    for c in rows["adverse"]["condition_findings"])
        ),
        "correction_reopens_closed_target": (
            rows["correction"]["before_target_disposition"] == "closed_for_now"
            and probes_same(rows["correction"])
        ),
        "correction_supersedes_but_preserves_claims": (
            bool(prior_interview_ids)
            and all(claim in correction["venture"]["claims"] for claim in prior_claims)
            and any(prior_interview_ids & set(claim["supersedes"])
                    for claim in correction["venture"]["claims"])
        ),
        "scripted_provider_only": all(
            call.get("provider") == "scripted_demo" and call.get("model") == "none"
            for state in states.values() for call in state["model_calls"]
        ),
        "histories_available": all(
            ctl.graph(row["session_id"], revision=row["before_revision"])["as_of_revision"] == row["before_revision"]
            and ctl.graph(row["session_id"], revision=row["after_revision"])["as_of_revision"] == row["after_revision"]
            for row in branches
        ),
    }
    return {
        "schema_version": 1, "demo_id": demo_id, "mode": "scripted_demo",
        "fixture_description": "Synthetic industrial quotation software: identical application, preparation, record IDs, opening and budget; contrasting scripted answers.",
        "paid_llm_calls": 0,
        "baseline": {
            "session_id": baseline["session_id"], "revision": baseline["revision"],
            "prepared_revision": prepared_revision, "opening_question": deepcopy(opening),
            "application": APPLICATION, "profile_id": baseline["profile_id"],
            "clock_mode": baseline["clock_mode"], "max_turns": baseline["max_turns"],
            "time_target_seconds": baseline["time_target_seconds"],
            "baseline_fingerprint": fingerprint,
        },
        "compared_target_id": compared_target_id, "branches": branches,
        "retrieval": deepcopy(getattr(controller.retrieval, "info", {})),
        "checks": checks, "passed": all(checks.values()),
        "limitations": [
            "Scripted fixture heuristics know this mechanism; this is not live-model generalization or a controlled quality experiment.",
            "Positive and adverse adequate answers may select the same next question; the difference is evidence direction, not resolution adequacy.",
            "The correction branch contains two answers; its before_revision follows the positive answer and is not the common opening boundary.",
            "Untimed mode removes elapsed-time variation; all branches inherit the same turn cap and profile budget.",
            "Only built-in synthetic materials are branched. This is not an arbitrary-user-session cloning feature or authentication boundary.",
            "Histories share baseline record IDs within separate session namespaces; branch private inputs are independently indexed.",
        ],
    }
