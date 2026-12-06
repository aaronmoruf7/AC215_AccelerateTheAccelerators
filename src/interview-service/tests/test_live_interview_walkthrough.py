"""Incremental evidence harness tests; controllers are local fakes, never paid APIs."""

import importlib.util
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from interviewer.storage import StorageConflict, create_store


@pytest.fixture
def walkthrough():
    spec = importlib.util.spec_from_file_location(
        "walkthrough_test", Path(__file__).parents[1] / "scripts/live_interview_walkthrough.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeController:
    def __init__(self):
        self.store = create_store("sqlite:///:memory:")
        self.mode = "live"
        self.config = SimpleNamespace(runtime={"provider": "google_vertex"})
        self.actions = []
        self.on_retry = None
        self.fail_answer = False

    def create(self, request, *, defer_prepare=False):
        assert defer_prepare is True
        self.actions.append("create_deferred")
        state = {
            "session_id": "session_synthetic_fixture", "revision": 0, "status": "preparing",
            "mode": "live", "runtime_snapshot": {"provider": "google_vertex", "api_key": "SECRET_RUNTIME"},
            "application": request.application, "model_calls": [], "transcript": [],
            "processed_messages": {}, "turn_count": 0, "recovery_stage": "initialize", "error": None,
            "pending_question": None, "prepared_question": None, "evaluations": {},
            "investigation": {"limits": {"calls": 7}, "cycle": 0, "events": []},
        }
        self.store.create(state)
        return state

    def _save(self, state):
        previous = state["revision"]
        state["revision"] += 1
        self.store.save(state, expected_revision=previous)
        return state

    def _state(self, sid, revision):
        state = self.store.get(sid)
        if state["revision"] != revision:
            raise StorageConflict("Stale fixture revision")
        return state

    def retry(self, sid, revision):
        if self.on_retry:
            self.on_retry(sid)
        self.actions.append("retry")
        state = self._state(sid, revision)
        state["model_calls"].append({
            "operation": "review", "status": "succeeded", "proposal_status": "accepted",
            "model": "fake-gemini", "response_id": "fake-response", "duration_seconds": 0.1,
            "api_key": "SECRET_CALL", "raw_response": "SECRET_RAW", "headers": {"authorization": "SECRET_AUTH"},
            "usage": {"prompt_token_count": 3, "raw_debug": "SECRET_USAGE"},
        })
        self._save(state)
        state["status"] = "active" if state["turn_count"] else "ready"
        state["error"], state["recovery_stage"] = None, None
        state["evaluations"]["pre_interview"] = {"phase": "pre_interview"}
        state["prepared_question"] = {"text": "What did the pilot buyer actually say?"}
        return self._save(state)

    def start(self, sid, revision):
        self.actions.append("start")
        state = self._state(sid, revision)
        assert state["status"] == "ready"
        state["status"] = "active"
        state["pending_question"] = {"question_id": "question_fixture", "text": "What did the buyer say?"}
        return self._save(state)

    def answer(self, sid, request):
        self.actions.append("answer")
        state = self.store.get(sid)
        if request.client_message_id in state["processed_messages"]:
            if state["processed_messages"][request.client_message_id] != request.answer:
                raise StorageConflict("Idempotency mismatch")
            return state
        self._state(sid, request.expected_revision)
        if state["status"] != "active":
            raise StorageConflict("Answer requires explicit Start")
        state["transcript"].append({"role": "founder", "text": request.answer,
                                    "client_message_id": request.client_message_id})
        state["processed_messages"][request.client_message_id] = request.answer
        state["turn_count"] += 1
        state["status"] = "processing"
        self._save(state)
        state["model_calls"].append({"operation": "update", "status": "succeeded",
                                     "proposal_status": "rejected" if self.fail_answer else "accepted"})
        state["status"] = "error" if self.fail_answer else "active"
        state["error"] = "SECRET_ERROR_BODY" if self.fail_answer else None
        state["recovery_stage"] = "investigate_repair" if self.fail_answer else None
        return self._save(state)

    def finish(self, sid, revision):
        self.actions.append("finish")
        state = self._state(sid, revision)
        state["status"] = "finished"
        state["pending_question"] = None
        state["evaluations"]["post_interview"] = {"phase": "post_interview"}
        return self._save(state)

    def graph(self, sid, revision):
        return {"session_id": sid, "as_of_revision": revision, "nodes": [], "edges": []}

    def evolution(self, sid, revision):
        return {"session_id": sid, "as_of_revision": revision,
                "strategy": {"status": self.store.get(sid)["status"]}}

    def evaluations(self, sid):
        return self.store.get(sid)["evaluations"]


def prepare(walkthrough, controller, directory):
    return walkthrough.run_step(controller, directory, action="prepare")


def test_safe_call_retains_bounded_transport_diagnostics_not_raw_errors(walkthrough):
    metadata = {
        "provider_error_type": "ReadTimeout", "provider_error_code": 504,
        "provider_error_category": "timeout_or_service_unavailable",
        "configured_timeout_seconds": 180, "configured_max_sdk_attempts": 1,
        "provider_retry_delay_seconds": 3.0, "error_diagnostics_version": "google_safe_errors_v2",
        "raw_response": "SECRET_RESPONSE", "headers": {"authorization": "SECRET_AUTH"},
        "error_body": "SECRET_MESSAGE", "actual_attempts": 999,
    }
    exported = walkthrough.safe_call(metadata)
    assert exported["provider_error_type"] == "ReadTimeout"
    assert exported["configured_max_sdk_attempts"] == 1
    assert exported["provider_retry_delay_seconds"] == 3.0
    assert "SECRET" not in json.dumps(exported)
    assert "actual_attempts" not in exported


def test_initial_id_and_every_successful_save_exist_before_later_calls(walkthrough, tmp_path):
    controller = FakeController()
    original_store = controller.store

    def before_retry(sid):
        assert json.loads((tmp_path / "session.json").read_text())["session_id"] == sid
        assert json.loads((tmp_path / "snapshots/revision-000000.json").read_text())["session"]["revision"] == 0

    controller.on_retry = before_retry
    result = prepare(walkthrough, controller, tmp_path)
    assert result["passed"] and result["checkpoint_revisions_added"] == [0, 1, 2]
    assert controller.actions == ["create_deferred", "retry"]
    assert controller.store is original_store
    assert all(result["read_checks"].values())
    assert set(result["views"]) == {"graph", "evolution", "evaluations"}
    text = "".join(path.read_text() for path in tmp_path.rglob("*.json"))
    assert "SECRET_" not in text
    assert "prompt_token_count" in text and "proposal_status" in text


def test_attach_backfills_history_and_inspection_does_not_resume(walkthrough, tmp_path):
    controller = FakeController()
    first = prepare(walkthrough, controller, tmp_path / "original")
    before = deepcopy(controller.store.history(first["session_id"]))
    result = walkthrough.run_step(controller, tmp_path / "attached", session_id=first["session_id"])
    assert result["passed"] and result["checkpoint_revisions_added"] == [0, 1, 2]
    assert controller.actions == ["create_deferred", "retry"]
    assert controller.store.history(first["session_id"]) == before
    existing = {path: path.read_bytes() for path in (tmp_path / "attached/snapshots").glob("*.json")}
    second = walkthrough.run_step(controller, tmp_path / "attached", session_id=first["session_id"])
    assert not second["checkpoint_revisions_added"]
    assert all(path.read_bytes() == content for path, content in existing.items())


def test_answers_preserve_exact_text_and_caller_id_without_implicit_start(walkthrough, tmp_path):
    controller = FakeController()
    sid = prepare(walkthrough, controller, tmp_path)["session_id"]
    text = "  Synthetic exact answer.\nNeither shop received a price offer.  \n"
    rejected = walkthrough.run_step(controller, tmp_path, session_id=sid, action="answer",
                                    answer=text, client_message_id="answer-0001")
    assert not rejected["passed"] and "start" not in controller.actions
    walkthrough.run_step(controller, tmp_path, session_id=sid, action="start")
    accepted = walkthrough.run_step(controller, tmp_path, session_id=sid, action="answer",
                                    answer=text, client_message_id="answer-0001")
    assert accepted["passed"]
    state = controller.store.get(sid)
    assert state["transcript"][-1]["text"] == text
    assert state["transcript"][-1]["client_message_id"] == "answer-0001"
    history_count = len(controller.store.history(sid))
    repeated = walkthrough.run_step(controller, tmp_path, session_id=sid, action="answer",
                                    answer=text, client_message_id="answer-0001")
    assert repeated["passed"] and len(controller.store.history(sid)) == history_count
    walkthrough.run_step(controller, tmp_path, session_id=sid, action="answer",
                         answer="A separate second synthetic response.", client_message_id="answer-0002")
    assert len(controller.store.get(sid)["transcript"]) == 2


def test_rejected_update_is_retained_and_only_explicit_retry_resumes(walkthrough, tmp_path):
    controller = FakeController()
    sid = prepare(walkthrough, controller, tmp_path)["session_id"]
    walkthrough.run_step(controller, tmp_path, session_id=sid, action="start")
    controller.fail_answer = True
    failed = walkthrough.run_step(controller, tmp_path, session_id=sid, action="answer",
                                 answer="An exact synthetic correction.", client_message_id="correction-001")
    assert not failed["passed"] and failed["milestone"]["error_recorded"]
    error_revision = failed["milestone"]["revision"]
    error_snapshot = tmp_path / f"snapshots/revision-{error_revision:06d}.json"
    old_bytes = error_snapshot.read_bytes()
    before_actions = list(controller.actions)
    walkthrough.run_step(controller, tmp_path, session_id=sid)
    assert controller.actions == before_actions
    recovered = walkthrough.run_step(controller, tmp_path, session_id=sid, action="retry")
    assert recovered["passed"] and recovered["milestone"]["rejected_proposals"] == 1
    assert error_snapshot.read_bytes() == old_bytes
    assert controller.store.get(sid)["investigation"]["limits"] == {"calls": 7}


def test_finish_and_views_do_not_add_model_calls(walkthrough, tmp_path):
    controller = FakeController()
    sid = prepare(walkthrough, controller, tmp_path)["session_id"]
    before = len(controller.store.get(sid)["model_calls"])
    result = walkthrough.run_step(controller, tmp_path, session_id=sid, action="finish")
    assert result["passed"] and result["milestone"]["status"] == "finished"
    assert len(controller.store.get(sid)["model_calls"]) == before
    assert json.loads((tmp_path / result["views"]["evaluations"]).read_text())["post_interview"]


def test_failed_database_save_has_no_success_checkpoint(walkthrough, tmp_path, monkeypatch):
    controller = FakeController()
    sid = prepare(walkthrough, controller, tmp_path)["session_id"]
    monkeypatch.setattr(controller.store, "save", lambda *args, **kwargs: (_ for _ in ()).throw(StorageConflict("SECRET_DB")))
    result = walkthrough.run_step(controller, tmp_path, session_id=sid, action="start")
    assert not result["passed"] and result["failure"]["error_type"] == "StorageConflict"
    assert not (tmp_path / "snapshots/revision-000003.json").exists()
    assert "SECRET_DB" not in json.dumps(result)


def test_binding_and_immutable_revision_are_checked_before_new_paid_work(walkthrough, tmp_path):
    controller = FakeController()
    sid = prepare(walkthrough, controller, tmp_path)["session_id"]
    before = list(controller.actions)
    with pytest.raises(ValueError, match="exact --session-id"):
        prepare(walkthrough, controller, tmp_path)
    with pytest.raises(ValueError, match="exact --session-id"):
        walkthrough.run_step(controller, tmp_path, session_id="different-session", action="retry")
    changed = controller.store.get(sid)
    changed["status"] = "corrupted"
    with pytest.raises(ValueError, match="immutable checkpoint"):
        walkthrough.Archive(tmp_path, sid).checkpoint(changed)
    assert controller.actions == before


def test_cli_requires_answer_id_before_constructing_controller(walkthrough, tmp_path):
    def forbidden(**kwargs):
        raise AssertionError("No controller should be constructed")

    answer = tmp_path / "answer.txt"
    answer.write_text("Exact synthetic response.")
    with pytest.raises(SystemExit):
        walkthrough.main(["--output-dir", str(tmp_path / "output"), "--session-id", "session_fixture",
                          "--answer-file", str(answer)], controller_factory=forbidden)


def test_cli_prepares_exact_case_file_without_mutating_runtime(walkthrough, tmp_path):
    controller = FakeController()
    case = tmp_path / "case.json"
    application = "  Exact synthetic venture application with preserved whitespace.\n"
    case.write_text(json.dumps({"application": application, "clock_mode": "untimed"}))
    assert walkthrough.main(["--output-dir", str(tmp_path / "output"), "--case-file", str(case)],
                            controller_factory=lambda **kwargs: controller) == 0
    assert controller.store.get("session_synthetic_fixture")["application"] == application
    assert controller.store.get("session_synthetic_fixture")["runtime_snapshot"]["api_key"] == "SECRET_RUNTIME"


def test_rejects_symlink_output_and_demo_controller(walkthrough, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "linked"
    link.symlink_to(target, target_is_directory=True)
    with pytest.raises(ValueError, match="symlink"):
        walkthrough.Archive(link)
    controller = FakeController()
    controller.mode = "demo"
    with pytest.raises(ValueError, match="live Google"):
        prepare(walkthrough, controller, target)


def test_cli_keeps_crlf_and_unicode_in_answer_file(walkthrough, tmp_path):
    controller = FakeController()
    directory = tmp_path / "output"
    sid = prepare(walkthrough, controller, directory)["session_id"]
    walkthrough.run_step(controller, directory, session_id=sid, action="start")
    answer = tmp_path / "answer.txt"
    exact = "  Synthetic response: café.\r\nNo offer yet.\r\n"
    answer.write_bytes(exact.encode("utf-8"))
    assert walkthrough.main([
        "--output-dir", str(directory), "--session-id", sid, "--answer-file", str(answer),
        "--client-message-id", "crlf-answer-001",
    ], controller_factory=lambda **kwargs: controller) == 0
    assert controller.store.get(sid)["transcript"][-1]["text"] == exact


def test_real_controller_graph_and_evolution_ports_with_scripted_provider(walkthrough, controller, tmp_path):
    from interviewer.demo_provider import DemoProvider

    # Only the controller and read projections are real. The adapter is explicitly
    # scripted, making this a harness integration test, not live model evidence.
    controller.mode = "live"
    controller.config.runtime.update(provider="google_vertex", orchestration="legacy")
    controller.provider_factory = lambda *args: DemoProvider()
    output = tmp_path / "real-ports"
    prepared = prepare(walkthrough, controller, output)
    assert prepared["passed"] and prepared["milestone"]["status"] == "ready"
    sid = prepared["session_id"]
    assert walkthrough.run_step(controller, output, session_id=sid, action="start")["passed"]
    finished = walkthrough.run_step(controller, output, session_id=sid, action="finish")
    assert finished["passed"] and all(finished["read_checks"].values())
    assert json.loads((output / finished["views"]["evaluations"]).read_text())["post_interview"]
