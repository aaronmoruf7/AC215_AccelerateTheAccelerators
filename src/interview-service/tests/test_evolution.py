"""Evolution projects saved evidence and strategy without any model or write."""

from copy import deepcopy

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from interviewer.api import create_app, create_router
from interviewer.evolution import build_evolution
from interviewer.models import AnswerRequest, CreateSession


@pytest.fixture
def cycle(controller):
    ready = controller.create(CreateSession(
        application="We build industrial quotation software. Calendar delivery fell from six weeks with two staff to two weeks with six staff.",
        sector="industrial software", clock_mode="untimed",
    ))
    assert ready["status"] == "ready", ready.get("error")
    started = controller.start(ready["session_id"], ready["revision"])
    answered = controller.answer(started["session_id"], AnswerRequest(
        expected_revision=started["revision"], client_message_id="evolution-positive",
        answer="We reused the same connector on three comparable projects. Logged engineering work fell from 80 hours to 20 hours.",
    ))
    assert answered["status"] == "active", answered.get("error")
    return controller, deepcopy(ready), deepcopy(started), deepcopy(answered)


def test_timeline_uses_real_saved_substages_and_default_cycle_baseline(cycle):
    controller, ready, started, answered = cycle
    history = controller.store.history(answered["session_id"])
    result = build_evolution(history, answered)
    assert [row["revision"] for row in result["timeline"]] == [s["revision"] for s in history]
    assert [row["stage"] for row in result["timeline"]] == [
        "preparing", "evidence_updated", "prepared", "started", "answer_received", "evidence_updated", "strategy_selected",
    ]
    assert [row["answer_count"] for row in result["timeline"]] == [0, 0, 0, 0, 1, 1, 1]
    assert result["timeline"][-1]["turn_count"] == 2
    assert result["changes"]["baseline_revision"] == started["revision"]
    assert result["changes"]["baseline_revision"] != answered["revision"] - 1
    assert result["changes"]["summary"]["added_nodes"] > 0
    assert result["strategy"]["selected"] == answered["decisions"][-1]["selected"]
    assert result["strategy"]["selected"]["answer_distinction"]
    assert result["strategy"]["awaiting_answer"]
    assert result["strategy"]["selected_is_next_question"]
    assert result["strategy"]["target"]["target_id"] == answered["pending_question"]["inquiry_target_id"]
    assert result["strategy"]["requirements"]
    prepared = build_evolution(history, answered, revision=ready["revision"])
    assert prepared["changes"]["baseline_revision"] == 0
    assert prepared["strategy"]["status"] == "prepared"


def test_received_and_assessed_answer_do_not_relabel_old_question_as_new_strategy(cycle):
    controller, _, started, answered = cycle
    history = controller.store.history(answered["session_id"])
    for revision, stage in ((started["revision"] + 1, "answer_received"), (started["revision"] + 2, "evidence_updated")):
        result = build_evolution(history, answered, revision=revision)
        strategy = result["strategy"]
        assert strategy["status"] == "pending" and strategy["stage"] == stage
        assert strategy["pending_question"]["question_id"] == started["pending_question"]["question_id"]
        assert strategy["decision"] is strategy["selected"] is None
        assert strategy["candidates"] == []
        assert strategy["next_decision_pending"] and not strategy["awaiting_answer"]
        assert not strategy["selected_is_next_question"]


def test_historical_view_has_no_future_evidence_or_strategy(cycle):
    controller, ready, _, answered = cycle
    result = build_evolution(controller.store.history(answered["session_id"]), answered, revision=ready["revision"])
    assert result["current_revision"] == answered["revision"]
    assert result["as_of_revision"] == ready["revision"]
    future_claim = answered["venture"]["claims"][-1]["claim_id"]
    assert future_claim not in {n["id"] for n in result["graph"]["nodes"]}
    assert result["strategy"]["decision"] == ready["decisions"][-1]
    assert result["strategy"]["decision_revision"] == ready["revision"]
    assert result["strategy"]["pending_question"] is None
    # Later timeline metadata may support navigation, but contains no quotes/candidates.
    assert all(set(row) == {"revision", "label", "stage", "status", "turn_count", "answer_count", "milestone", "created_at", "answer_id", "question_id"}
               for row in result["timeline"])


@pytest.mark.parametrize("baseline", [-1, True, "2", 999])
def test_invalid_or_missing_exact_baseline_rejected(cycle, baseline):
    controller, _, _, current = cycle
    with pytest.raises(ValueError, match="exact requested baseline"):
        build_evolution(controller.store.history(current["session_id"]), current, baseline_revision=baseline)


def test_newer_baseline_and_missing_selected_revision_rejected(cycle):
    controller, ready, _, current = cycle
    history = controller.store.history(current["session_id"])
    with pytest.raises(ValueError, match="newer"):
        build_evolution(history, current, revision=ready["revision"], baseline_revision=current["revision"])
    with pytest.raises(ValueError, match="exact requested graph"):
        build_evolution([s for s in history if s["revision"] != ready["revision"]], current, revision=ready["revision"])
    with pytest.raises(ValueError, match="another session"):
        build_evolution(history + [{**current, "session_id": "foreign", "revision": 999}], current)


def test_missing_history_does_not_invent_baseline_or_selection_ranking(cycle):
    _, ready, started, _ = cycle
    result = build_evolution([], started)
    assert result["changes"]["baseline_revision"] is None
    assert result["changes"]["available"] is False
    assert all(count == 0 for count in result["changes"]["summary"].values())
    assert result["strategy"]["decision"] == ready["decisions"][-1]
    assert result["strategy"]["selection_policy"]["available"] is False
    assert all(c["selection"]["status"] == "ranking_unavailable" for c in result["strategy"]["candidates"])


def test_correction_diff_retains_old_claim_and_marks_support_inactive(cycle):
    controller, _, _, answered = cycle
    old_claim = answered["venture"]["claims"][-1]
    corrected = controller.answer(answered["session_id"], AnswerRequest(
        expected_revision=answered["revision"], client_message_id="evolution-correction",
        answer="Correction: the connector was rebuilt for every customer, not reused.",
    ))
    assert corrected["status"] == "active", corrected.get("error")
    result = build_evolution(controller.store.history(corrected["session_id"]), corrected)
    assert result["changes"]["baseline_revision"] == answered["revision"]
    old = next(row for row in result["changes"]["changed_nodes"] if row["id"] == old_claim["claim_id"])
    assert old["before"]["active"] and not old["after"]["active"]
    assert old["after"]["record"]["quote"] == old_claim["quote"]
    assert "active" in old["changed_fields"] and "status" in old["changed_fields"]
    changed_support = [e for e in result["changes"]["changed_edges"] if e["before"]["source"] == old_claim["claim_id"]
                       and e["before"]["relation"] == "supports"]
    assert changed_support and all(not e["after"]["active"] for e in changed_support)
    assert any(e["relation"] == "supersedes" for e in result["changes"]["added_edges"])
    assert not any(n["id"] == old_claim["claim_id"] for n in result["changes"]["removed_nodes"])


def test_focus_of_newly_created_target_uses_empty_earlier_membership(cycle):
    controller, ready, _, current = cycle
    target_id = ready["plan"]["targets"][0]["target_id"]
    result = build_evolution(controller.store.history(current["session_id"]), current,
                             revision=ready["revision"], baseline_revision=0, target_id=target_id)
    assert result["graph"]["focus_target_id"] == target_id
    assert len(result["changes"]["added_nodes"]) == len(result["graph"]["nodes"])
    assert result["changes"]["removed_nodes"] == []


def test_saved_ranking_explains_budget_elimination_and_first_order_difference(cycle):
    _, ready, _, _ = cycle
    state = deepcopy(ready)
    decision = state["decisions"][-1]
    chosen = deepcopy(decision["selected"])
    chosen.update(estimated_seconds=10, mandate_relevance=3)
    lower = {**chosen, "candidate_id": "candidate-lower", "mandate_relevance": 1}
    costly = {**chosen, "candidate_id": "candidate-costly", "estimated_seconds": 90}
    decision.update(candidates=[costly, lower, chosen], selected=chosen, remaining_seconds=30)
    result = build_evolution([], state)
    candidates = {c["candidate_id"]: c for c in result["strategy"]["candidates"]}
    assert candidates[chosen["candidate_id"]]["selection"]["feasible_rank"] == 1
    assert candidates["candidate-lower"]["selection"]["feasible_rank"] == 2
    assert "Higher mandate relevance" in candidates["candidate-lower"]["selection"]["why_not_selected"]
    assert candidates["candidate-costly"]["selection"]["status"] == "estimated_duration_exceeds_budget"
    assert candidates["candidate-costly"]["selection"]["feasible_rank"] is None
    assert result["strategy"]["decision"]["reason"] == decision["reason"]
    assert result["strategy"]["selection_policy"]["basis"] == "deterministic_policy_projection"


def test_unknown_selector_preserves_records_without_guessing_rank(cycle):
    _, ready, _, _ = cycle
    state = deepcopy(ready)
    state["decisions"][-1]["selector"] = "future_policy"
    result = build_evolution([], state)
    assert not result["strategy"]["selection_policy"]["available"]
    assert result["strategy"]["candidates"][0]["selection"]["sort_key"] is None


def test_question_without_matching_saved_decision_has_no_invented_strategy(cycle):
    _, ready, _, _ = cycle
    state = deepcopy(ready)
    state["decisions"] = []
    result = build_evolution([], state)
    assert result["strategy"]["status"] == "unavailable"
    assert result["strategy"]["prepared_question"] == ready["prepared_question"]
    assert result["strategy"]["decision"] is result["strategy"]["selection_policy"] is None
    assert result["strategy"]["candidates"] == []


def test_finished_and_error_snapshots_never_reuse_previous_decision_as_next(cycle):
    controller, _, started, current = cycle
    history = controller.store.history(current["session_id"])
    error = deepcopy(next(s for s in history if s["revision"] == started["revision"] + 1))
    error.update(status="error", error="ProviderError: saved failure", revision=99)
    result = build_evolution(history, error)
    assert result["strategy"]["status"] == "error" and result["strategy"]["decision"] is None
    assert result["strategy"]["error"] == error["error"]
    finished = controller.finish(current["session_id"], current["revision"])
    result = build_evolution(controller.store.history(finished["session_id"]), finished)
    assert result["strategy"]["status"] == "finished" and result["strategy"]["decision"] is None
    assert not result["strategy"]["awaiting_answer"] and not result["strategy"]["next_decision_pending"]
    assert result["strategy"]["stop_reason"] == "explicit_user_request"


def test_same_revision_delta_is_empty_and_output_is_independent(cycle):
    controller, _, _, current = cycle
    history = controller.store.history(current["session_id"])
    before = deepcopy((history, current))
    result = build_evolution(history, current, baseline_revision=current["revision"])
    assert all(count == 0 for count in result["changes"]["summary"].values())
    assert result == build_evolution(history, current, baseline_revision=current["revision"])
    result["strategy"]["selected"]["text"] = "Output mutated"
    result["graph"]["nodes"][0]["record"].clear()
    assert (history, current) == before


def test_removed_records_and_edges_are_full_exact_records(cycle):
    _, ready, _, _ = cycle
    old = deepcopy(ready)
    newer = deepcopy(ready)
    newer["revision"] += 1
    # Simulate removal in an archived graph record; no state mutation is performed.
    old["context_graph"] = {"nodes": [{"node_id": "ephemeral-context", "text": "Saved general guidance",
                                       "basis": "model_inference", "source_chunk_ids": []}],
                            "edges": [{"edge_id": "ephemeral-edge", "source_id": "ephemeral-context",
                                       "target_id": old["plan"]["targets"][0]["target_id"],
                                       "relation": "informs_target", "basis": "model_inference", "source_refs": []}]}
    newer["context_graph"] = {"nodes": [], "edges": []}
    result = build_evolution([old], newer, baseline_revision=old["revision"])
    node = next(n for n in result["changes"]["removed_nodes"] if n["id"] == "ephemeral-context")
    assert node["record"]["text"] == "Saved general guidance"
    assert any(e["id"] == "ephemeral-edge" for e in result["changes"]["removed_edges"])


def test_evolution_api_is_read_only_in_headless_and_mounted_router(cycle):
    controller, ready, _, current = cycle
    before = deepcopy(controller.store.get(current["session_id"]))
    for app, prefix in ((create_app(controller, include_ui=False), "/api"), (FastAPI(), "/team")):
        if prefix == "/team":
            app.include_router(create_router(controller), prefix=prefix)
        with TestClient(app) as client:
            base = f"{prefix}/sessions/{current['session_id']}/evolution"
            response = client.get(base, params={"revision": ready["revision"], "baseline_revision": 0})
            assert response.status_code == 200
            assert response.json()["as_of_revision"] == ready["revision"]
            assert client.get(base, params={"baseline_revision": 999}).status_code == 422
            assert client.get(base, params={"target_id": "missing-target"}).status_code == 422
            assert client.get(f"{prefix}/sessions/missing/evolution").status_code == 404
    assert controller.store.get(current["session_id"]) == before
