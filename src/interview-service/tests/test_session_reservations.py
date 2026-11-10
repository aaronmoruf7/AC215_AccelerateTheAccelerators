"""Gateway retries reserve once; preparation/recovery remain explicit mutations."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier, Event

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from interviewer.api import create_app, create_router
from interviewer.controller import InterviewController
from interviewer.models import ReserveSession
from interviewer.providers import DemoProvider
from interviewer.storage import SQLiteStore, StorageConflict

PAYLOAD = {
    "idempotency_key": "application:01234567-89ab-cdef-0123-456789abcdef",
    "application": "We build industrial quotation software for machine shops.\nExact words preserved.  ",
    "team_context": "Founders report two engineering backgrounds.\n",
    "profile_id": "generic_accelerator_demo",
    "clock_mode": "untimed",
}


def forbidden(*args, **kwargs):
    pytest.fail("This operation must not invoke a model or retrieval")


def test_reservation_is_durable_exact_and_never_prepares(controller, monkeypatch):
    controller.provider_factory = forbidden
    monkeypatch.setattr(controller.retrieval, "ingest_private", forbidden)
    monkeypatch.setattr(controller.retrieval, "search", forbidden)
    with TestClient(create_app(controller, include_ui=False)) as client:
        first = client.post("/api/session-reservations", json=PAYLOAD)
        assert first.status_code == 201
        state = first.json()
        replay = client.post("/api/session-reservations", json=PAYLOAD)
        assert replay.status_code == 200 and replay.json() == state
        assert state["revision"] == 0 and state["status"] == "preparing"
        assert state["application"] == PAYLOAD["application"]
        assert state["team_context"] == PAYLOAD["team_context"]
        assert state["model_calls"] == [] and state["lookups"] == []
        assert len(controller.store.history(state["session_id"])) == 1
        assert client.get(f"/api/sessions/{state['session_id']}").status_code == 200
        assert client.get(f"/api/sessions/{state['session_id']}/report").status_code == 409


@pytest.mark.parametrize("change", [
    {"application": PAYLOAD["application"].rstrip()},
    {"team_context": "A different attributed team statement."},
    {"profile_id": "yc_public_guidance"},
    {"clock_mode": "elapsed_target"},
    {"sector": "hardware"},
])
def test_reused_key_with_changed_payload_is_conflict(controller, change):
    with TestClient(create_app(controller, include_ui=False)) as client:
        original = client.post("/api/session-reservations", json=PAYLOAD).json()
        changed = client.post("/api/session-reservations", json={**PAYLOAD, **change})
        assert changed.status_code == 409
        assert controller.store.get(original["session_id"]) == original
        assert len(controller.store.history(original["session_id"])) == 1


def test_replay_keeps_original_runtime_after_process_restart(controller):
    state, created = controller.reserve(ReserveSession(**PAYLOAD))
    assert created
    second = InterviewController(
        SQLiteStore(f"sqlite:///{controller.store.path}"), controller.retrieval,
        deepcopy(controller.config), forbidden, mode="live", clock=controller.clock,
    )
    second.config.runtime["reasoning_effort"] = "high"
    replay, created = second.reserve(ReserveSession(**PAYLOAD))
    assert not created and replay == state
    assert replay["mode"] == "demo"  # First reservation pins the execution mode too.


def test_concurrent_insert_uses_storage_uniqueness_across_connections(controller, monkeypatch):
    second = InterviewController(
        SQLiteStore(f"sqlite:///{controller.store.path}"), controller.retrieval,
        controller.config, forbidden, clock=controller.clock,
    )
    controller.provider_factory = forbidden
    barrier = Barrier(2)
    for store in (controller.store, second.store):
        original = store.create

        def race(state, create=original):
            barrier.wait(timeout=5)
            create(state)

        monkeypatch.setattr(store, "create", race)
    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(ctl.reserve, ReserveSession(**PAYLOAD))
                   for ctl in (controller, second)]
        results = [future.result(timeout=10) for future in futures]
    assert sorted(created for _, created in results) == [False, True]
    assert results[0][0] == results[1][0]
    assert len(controller.store.history(results[0][0]["session_id"])) == 1


def test_prepare_replays_and_reads_while_pending_without_duplicate_calls(controller):
    entered, release, second_started = Event(), Event(), Event()
    calls = []

    class Blocking(DemoProvider):
        def initialize(self, state):
            calls.append("initialize")
            entered.set()
            assert release.wait(timeout=10)
            return super().initialize(state)

        def plan(self, state, passages):
            calls.append("plan")
            return super().plan(state, passages)

    controller.provider_factory = lambda mode, runtime: Blocking(runtime)
    state, _ = controller.reserve(ReserveSession(**PAYLOAD))
    session_id = state["session_id"]

    def second_prepare():
        second_started.set()
        return controller.prepare(session_id, 0)

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(controller.prepare, session_id, 0)
        try:
            assert entered.wait(timeout=5)
            replay, created = controller.reserve(ReserveSession(**PAYLOAD))
            assert not created and replay["session_id"] == session_id
            assert replay["revision"] == 1 and replay["preparation_request"]
            assert controller.get(session_id)["status"] == "preparing"
            second = workers.submit(second_prepare)
            assert second_started.wait(timeout=5)
            assert not second.done()
        finally:
            release.set()
        ready = first.result(timeout=10)
        replay = second.result(timeout=10)
    assert ready["status"] == replay["status"] == "ready"
    assert ready["revision"] == replay["revision"]
    assert calls == ["initialize", "plan"]
    # The original revision is safe to replay after successful preparation.
    assert controller.prepare(session_id, 0)["revision"] == ready["revision"]
    assert calls == ["initialize", "plan"]


def test_prepare_error_does_not_retry_until_explicit_request(controller):
    calls = []

    class Broken(DemoProvider):
        def initialize(self, state):
            calls.append("failed")
            raise RuntimeError("synthetic transport failure")

    controller.provider_factory = lambda mode, runtime: Broken(runtime)
    with TestClient(create_app(controller, include_ui=False)) as client:
        state = client.post("/api/session-reservations", json=PAYLOAD).json()
        base = f"/api/sessions/{state['session_id']}"
        failed = client.post(base + "/prepare", json={"expected_revision": 0}).json()
        assert failed["status"] == "error"
        assert failed["model_calls"][0]["status"] == "failed"
        assert client.post("/api/session-reservations", json=PAYLOAD).json() == failed
        assert client.post(base + "/prepare", json={
            "expected_revision": failed["revision"],
        }).status_code == 409
        assert calls == ["failed"]
        controller.provider_factory = lambda mode, runtime: DemoProvider(runtime)
        ready = client.post(base + "/retry", json={
            "expected_revision": failed["revision"],
        }).json()
        assert ready["status"] == "ready"
        assert ready["session_id"] == state["session_id"]
        assert ready["model_calls"][0] == failed["model_calls"][0]
        assert ready["snapshot_hashes"] == state["snapshot_hashes"]


def test_crash_intent_requires_explicit_recovery(controller, monkeypatch):
    state, _ = controller.reserve(ReserveSession(**PAYLOAD))
    resume = controller._resume

    def crash(_state):
        raise SystemExit("synthetic worker exit after intent checkpoint")

    monkeypatch.setattr(controller, "_resume", crash)
    with pytest.raises(SystemExit):
        controller.prepare(state["session_id"], 0)
    saved = controller.store.get(state["session_id"])
    assert saved["revision"] == 1 and saved["preparation_request"]
    assert saved["model_calls"] == []
    with pytest.raises(StorageConflict, match="already begun"):
        controller.prepare(state["session_id"], saved["revision"])
    monkeypatch.setattr(controller, "_resume", resume)
    ready = controller.retry(state["session_id"], saved["revision"])
    assert ready["status"] == "ready"


def test_reserved_preparation_keeps_investigation_review_and_cycle_budget(controller):
    from test_investigation import Reasoner, configure

    reasoner = Reasoner()
    configure(controller, reasoner)
    state, created = controller.reserve(ReserveSession(**PAYLOAD))
    assert created and reasoner.calls == []
    assert state["investigation"]["budget"].get("calls", 0) == 0
    ready = controller.prepare(state["session_id"], 0)
    assert ready["status"] == "ready", ready["error"]
    assert reasoner.calls == ["initialize", "review", "strategy", "review"]
    assert ready["investigation"]["cycle"] == 0
    assert ready["investigation"]["budget"]["calls"] == 4
    assert ready["snapshot_hashes"] == state["snapshot_hashes"]
    assert controller.prepare(state["session_id"], 0)["revision"] == ready["revision"]
    assert len(reasoner.calls) == 4


def test_report_is_saved_read_only_and_router_prefix_is_preserved(controller):
    app = FastAPI()
    app.include_router(create_router(controller), prefix="/team/interviews")
    with TestClient(app) as client:
        state = client.post("/team/interviews/session-reservations", json=PAYLOAD).json()
        base = f"/team/interviews/sessions/{state['session_id']}"
        assert client.post(base + "/prepare", json={"expected_revision": 999}).status_code == 409
        ready = client.post(base + "/prepare", json={"expected_revision": 0}).json()
        assert ready["status"] == "ready"
        done = client.post(base + "/finish", json={"expected_revision": ready["revision"]}).json()
        before = deepcopy(controller.store.history(state["session_id"]))
        controller.provider_factory = forbidden
        report = client.get(base + "/report")
        assert report.status_code == 200
        result = report.json()
        assert set(result) == {"session_id", "revision", "status", "report", "evaluations"}
        assert result["revision"] == done["revision"] and result["status"] == "finished"
        assert result["report"] == done["report"]
        assert result["evaluations"]["post_interview"]
        assert controller.store.history(state["session_id"]) == before
        assert client.get("/team/interviews/sessions/missing/report").status_code == 404
