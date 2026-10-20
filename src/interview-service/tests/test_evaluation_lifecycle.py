"""Evaluation snapshots preserve evidence boundaries across the session lifecycle."""

from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from interviewer.api import create_app
from interviewer.evaluation_history import read_evaluations
from interviewer.models import AnswerRequest, CreateSession, PlanBundle
from interviewer.provider_context import request_context
from interviewer.providers import DemoProvider

APPLICATION = "We build industrial quotation software for machine shops using reusable connectors."
ANSWER = "We reused the same connector on three comparable projects. Logged work fell from 80 hours to 20 hours."


def prepare(controller):
    state = controller.create(CreateSession(application=APPLICATION))
    assert state["status"] == "ready", state.get("error")
    return state


def respond(controller, state):
    return controller.answer(state["session_id"], AnswerRequest(
        expected_revision=state["revision"], client_message_id="evaluation-answer-1", answer=ANSWER,
    ))


def without_evaluations(state):
    copy = deepcopy(state)
    copy.pop("evaluations", None)
    if copy.get("report"):
        copy["report"].pop("evaluations", None)
    return copy


def test_pre_snapshot_is_saved_before_start_and_frozen_through_finish(controller):
    ready = prepare(controller)
    before = deepcopy(ready["evaluations"]["pre_interview"])
    assert before["phase"] == "pre_interview"
    assert before["source_revision"] == ready["revision"]
    assert before["questions"]
    assert ready["evaluations"]["post_interview"] is None
    assert ready["started_at"] is None
    assert all(c["source_type"] != "interview" for q in before["questions"] for c in q["evidence"])
    state = controller.start(ready["session_id"], ready["revision"])
    state = respond(controller, state)
    assert state["status"] == "active", state.get("error")
    assert state["evaluations"]["pre_interview"] == before
    assert state["evaluations"]["post_interview"] is None
    state = controller.finish(state["session_id"], state["revision"])
    after = state["evaluations"]["post_interview"]
    assert after["source_revision"] == state["revision"]
    assert state["evaluations"]["pre_interview"] == before
    assert state["report"]["evaluations"] == state["evaluations"]
    assert any(c["quote"] == ANSWER for q in after["questions"] for c in q["evidence"])
    assert any(c["change"] == "changed" for c in state["evaluations"]["comparison"]["changes"])
    assert controller.finish(state["session_id"], 0)["evaluations"] == state["evaluations"]
    # View artifacts cannot feed their own conclusions into subsequent model tasks.
    _, payload = request_context(state, "update")
    assert "evaluations" not in payload
    assert "report" not in payload


def test_evaluation_reads_leave_clock_revision_and_provider_calls_untouched(controller):
    state = prepare(controller)
    sid = state["session_id"]
    saved = controller.store.get(sid)
    history = controller.store.history(sid)
    controller.clock.advance(50)
    with TestClient(create_app(controller, include_ui=False)) as client:
        for _ in range(2):
            response = client.get(f"/api/sessions/{sid}/evaluations")
            assert response.status_code == 200
            assert response.json() == state["evaluations"]
        assert client.get("/api/sessions/missing/evaluations").status_code == 404
    assert controller.store.get(sid) == saved
    assert controller.store.history(sid) == history
    assert saved["started_at"] is None


def test_automatic_budget_finish_generates_post_without_extra_model_call(controller):
    ready = prepare(controller)
    state = controller.start(ready["session_id"], ready["revision"])
    controller.clock.advance(state["time_target_seconds"] + 1)
    state = respond(controller, state)
    assert state["status"] == "finished"
    assert state["stop_reason"] == "elapsed_target"
    assert state["evaluations"]["post_interview"]
    assert len(state["model_calls"]) == 3  # Initialize, plan, assess pending answer.


def test_finish_before_start_keeps_materials_and_interview_basis_distinct(controller):
    ready = prepare(controller)
    state = controller.finish(ready["session_id"], ready["revision"])
    evaluations = state["evaluations"]
    assert evaluations["pre_interview"]["phase"] == "pre_interview"
    assert evaluations["post_interview"]["phase"] == "post_interview"
    assert evaluations["pre_interview"]["questions"] == evaluations["post_interview"]["questions"]
    assert not state["assessments"]
    assert "no interview" in str(evaluations["post_interview"]).lower()


def test_finish_after_failed_update_warns_about_unassessed_answer(controller):
    ready = prepare(controller)
    state = controller.start(ready["session_id"], ready["revision"])

    def broken_provider(*args):
        raise RuntimeError("Unavailable")

    controller.provider_factory = broken_provider
    state = respond(controller, state)
    assert state["status"] == "error"
    turn_id = state["transcript"][-1]["turn_id"]
    state = controller.finish(state["session_id"], state["revision"])
    after = state["evaluations"]["post_interview"]
    assert after["unassessed_answer_ids"] == [turn_id]
    assert not any(c["quote"] == ANSWER for q in after["questions"] for c in q["evidence"])


def test_finish_after_failed_preparation_does_not_invent_ready_baseline(controller):
    class BrokenPlanner(DemoProvider):
        def plan(self, *args):
            raise RuntimeError("Planner unavailable")

    controller.provider_factory = lambda *args: BrokenPlanner()
    state = controller.create(CreateSession(application=APPLICATION))
    assert state["status"] == "error"
    assert state["plan"]["targets"]  # Initialization succeeded, preparation did not.
    state = controller.finish(state["session_id"], state["revision"])
    assert state["evaluations"]["pre_interview"] is None
    assert state["evaluations"]["comparison"] is None
    assert state["evaluations"]["post_interview"]


def test_successful_preparation_can_finish_with_both_snapshots_without_opening(controller):
    class NoOpening(DemoProvider):
        def plan(self, *args):
            return PlanBundle()

    controller.provider_factory = lambda *args: NoOpening()
    state = controller.create(CreateSession(application=APPLICATION))
    assert state["status"] == "finished", state.get("error")
    assert state["started_at"] is None
    assert state["evaluations"]["pre_interview"]
    assert state["evaluations"]["post_interview"]
    assert state["evaluations"]["comparison"]


def test_legacy_reconstruction_uses_only_archived_pre_start_state(controller):
    ready = prepare(controller)
    state = controller.start(ready["session_id"], ready["revision"])
    state = respond(controller, state)
    state = controller.finish(state["session_id"], state["revision"])
    history = [without_evaluations(s) for s in controller.store.history(state["session_id"])]
    legacy = without_evaluations(state)
    original = deepcopy(legacy)
    result = read_evaluations(history, legacy)
    assert result["pre_interview"] == ready["evaluations"]["pre_interview"]
    assert result["post_interview"] == state["evaluations"]["post_interview"]
    assert legacy == original
    # Missing history must not cause a retrospective 'before' from interview evidence.
    incomplete = read_evaluations([legacy], legacy)
    assert incomplete["pre_interview"] is None
    assert incomplete["post_interview"]
    assert incomplete["comparison"] is None


def test_evaluation_history_rejects_other_sessions_and_ignores_future_states(controller):
    ready = prepare(controller)
    legacy = without_evaluations(ready)
    other = deepcopy(legacy)
    other["session_id"] = "another-session"
    other["revision"] = 0
    with pytest.raises(ValueError, match="another session"):
        read_evaluations([other], legacy)
    future = deepcopy(legacy)
    future["revision"] += 5
    future["venture"]["claims"] = []
    assert read_evaluations([future], legacy)["pre_interview"] == ready["evaluations"]["pre_interview"]


def test_finishing_legacy_active_session_preserves_archived_baseline(controller, monkeypatch):
    ready = prepare(controller)
    state = controller.start(ready["session_id"], ready["revision"])
    state = respond(controller, state)
    real_get, real_history = controller.store.get, controller.store.history
    monkeypatch.setattr(controller.store, "get", lambda sid: without_evaluations(real_get(sid)))
    monkeypatch.setattr(controller.store, "history", lambda sid: [
        without_evaluations(s) for s in real_history(sid)
    ])
    finished = controller.finish(state["session_id"], state["revision"])
    assert finished["evaluations"]["pre_interview"] == ready["evaluations"]["pre_interview"]
    assert finished["evaluations"]["post_interview"]
