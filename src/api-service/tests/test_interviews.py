"""Gateway wiring with synthetic HTTP responses; no model or network requests."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier, Lock

import api
import httpx
import pytest
import store
from interview_gateway import InterviewGateway, application_text
from sqlalchemy import func, select
from sqlalchemy.orm import Session


class Upstream:
    def __init__(self):
        self.requests = []
        self.sessions = {}
        self.keys = {}
        self.lock = Lock()
        self.barrier = None
        self.fail = None
        self.lose_reservation_response = False
        self.before_reserve = None
        self.reserve_override = None

    def __call__(self, request):
        body = json.loads(request.content) if request.content else None
        self.requests.append((request.method, request.url.path, deepcopy(body)))
        if self.fail:
            if isinstance(self.fail, int):
                return httpx.Response(self.fail, json={"detail": "SECRET upstream body / credentials / applicant text"})
            raise self.fail("SECRET transport detail", request=request)
        path = request.url.path
        if path == "/api/session-reservations":
            assert request.method == "POST"
            if self.before_reserve:
                self.before_reserve(body)
            if self.barrier:
                self.barrier.wait(timeout=5)
            key = body["idempotency_key"]
            with self.lock:
                created = key not in self.keys
                sid = self.keys.setdefault(key, "session_reserved_" + hashlib.sha256(key.encode()).hexdigest())
                self.sessions.setdefault(sid, {"session_id": sid, "revision": 0, "status": "preparing",
                    **{key: body[key] for key in ("application", "profile_id", "team_context", "sector", "stage", "clock_mode")},
                    "pending_question": None, "max_turns": 12, "time_target_seconds": 1200})
                saved = deepcopy(self.sessions[sid])
            if self.lose_reservation_response:
                self.lose_reservation_response = False
                raise httpx.ReadTimeout("SECRET response lost after successful reservation", request=request)
            if self.reserve_override:
                saved.update(self.reserve_override)
            return httpx.Response(201 if created else 200, json=saved)
        parts = path.split("/")
        sid = parts[3]
        saved = self.sessions[sid]
        if request.method == "GET" and len(parts) == 4:
            return httpx.Response(200, json=saved)
        if request.method == "GET" and parts[-1] == "reviewer":
            return httpx.Response(200, json={
                "schema_version": "1.0.0", "session_id": sid,
                "revision": saved["revision"], "status": saved["status"],
                "summary": {"learned": [], "concerns": [], "unresolved": []},
            })
        if request.method == "GET" and parts[-1] == "report":
            if saved["status"] != "finished":
                return httpx.Response(409, json={"detail": "SECRET unfinished report"})
            return httpx.Response(200, json={**saved, "report": {"summary": {"application": saved["application"]}},
                                              "evaluations": {"pre_interview": None, "post_interview": {"limits": ["Synthetic fixture"]}}})
        assert request.method == "POST"
        action = parts[-1]
        if body["expected_revision"] != saved["revision"]:
            return httpx.Response(409, json={"detail": "SECRET stale revision"})
        saved["revision"] += 1
        saved["status"] = {"prepare": "ready", "start": "active", "answers": "active", "retry": "active", "finish": "finished"}[action]
        return httpx.Response(200, json=saved)


@pytest.fixture
def upstream(client):
    fake = Upstream()
    with httpx.Client(transport=httpx.MockTransport(fake)) as http:
        api.state["interview_gateway"] = InterviewGateway("http://interviewer.test", http)
        yield fake


def submitted(client, application):
    return client.post("/applications", json=application).json()["id"]


def opened(client, application):
    aid = submitted(client, application)
    response = client.post("/interviews", json={"application_id": aid})
    assert response.status_code == 201
    return aid, response.json()


def test_unknown_application_and_interview_do_not_call_upstream(client, upstream):
    assert client.post("/interviews", json={"application_id": "unknown"}).status_code == 404
    assert client.get("/interviews/unknown").status_code == 404
    assert upstream.requests == []


def test_exact_answers_and_allowlisted_context_without_ranking_result(client, application, upstream):
    application["answers"]["what_you_make"] = '  A "quoted" product.\nSecond line <tag> & Unicode café.  '
    aid = submitted(client, application)

    def committed_before_http(body):
        with Session(api.state["engine"]) as db:
            row = db.scalar(select(store.InterviewLink).where(store.InterviewLink.application_id == aid))
            assert row is not None and row.session_id is None
            assert row.reservation_payload == body

    upstream.before_reserve = committed_before_http
    response = client.post("/interviews", json={"application_id": aid})
    assert response.status_code == 201
    record = response.json()
    assert record["reservation_status"] == "reserved"
    assert record["session"]["status"] == "preparing"
    assert record["session"]["pending_question"] is None
    body = upstream.requests[0][2]
    assert body["idempotency_key"] == f"application:{aid}"
    assert body["profile_id"] == "generic_accelerator_demo"
    assert body["clock_mode"] == "elapsed_target"
    assert body["application"] == application_text(application["answers"])
    for key, text in application["answers"].items():
        assert key in body["application"] and text in body["application"]
    assert set(body) == {"idempotency_key", "profile_id", "application", "team_context", "sector", "stage", "clock_mode"}
    assert body["sector"] == "Energy" and body["stage"] == ""
    assert "founder-reported" in body["team_context"]
    assert "fins_ft_employees_m1 (Full-time employees, prior calendar year): 4" in body["team_context"]
    assert "fins_revenues_m1" not in body["team_context"]
    assert "found_name2_education" not in body["team_context"]
    assert "score" not in body and "features" not in body and "venture_name" not in body
    assert len(upstream.requests) == 1
    assert client.get(f"/applications/{aid}").json()["answers"] == application["answers"]


def test_ui_links_are_optional_and_do_not_reuse_private_service_address(client, application, upstream):
    _, record = opened(client, application)
    assert record["ui_links"] is None
    gateway = api.state["interview_gateway"]
    gateway.ui_base_url = "http://localhost:8002/"
    before = len(upstream.requests)
    restored = client.get(f"/interviews/{record['id']}").json()
    assert restored["ui_links"] == {
        "interview": f"http://localhost:8002/?session={record['session_id']}&view=interview",
        "reviewer": f"http://localhost:8002/?session={record['session_id']}&view=reviewer",
    }
    assert len(upstream.requests) == before + 1
    assert upstream.requests[-1][0] == "GET"
    assert "interviewer.test" not in json.dumps(restored["ui_links"])


def test_reviewer_facade_only_reads_reserved_state(client, application, upstream):
    _, record = opened(client, application)
    before = deepcopy(upstream.sessions)
    response = client.get(f"/interviews/{record['id']}/reviewer")
    assert response.status_code == 200
    assert response.json()["application_id"] == record["application_id"]
    assert response.json()["reviewer"]["schema_version"] == "1.0.0"
    assert upstream.requests[-1] == ("GET", f"/api/sessions/{record['session_id']}/reviewer", None)
    assert upstream.sessions == before


def test_old_saved_reservation_keeps_blank_context_after_adapter_change(client, application, upstream):
    aid = submitted(client, application)
    legacy = {"profile_id": "generic_accelerator_demo",
              "application": application_text(application["answers"]),
              "sector": "", "stage": "", "team_context": "",
              "clock_mode": "elapsed_target", "idempotency_key": f"application:{aid}"}
    link, _ = store.reserve_interview_link(api.state["engine"], aid, "generic_accelerator_demo", legacy)
    response = client.post("/interviews", json={"application_id": aid})
    assert response.status_code == 200 and response.json()["id"] == link.id
    assert upstream.requests[-1][2] == legacy


def test_creation_is_stable_and_profile_changes_are_rejected(client, application, upstream):
    aid, record = opened(client, application)
    again = client.post("/interviews", json={"application_id": aid})
    assert again.status_code == 200
    assert again.json()["id"] == record["id"]
    assert again.json()["session_id"] == record["session_id"]
    assert len(upstream.requests) == 1
    assert client.post("/interviews", json={"application_id": aid, "profile_id": "yc_public_guidance"}).status_code == 409
    assert client.post("/interviews", json={"application_id": aid, "profile_id": "different_unknown_profile"}).status_code == 409
    assert len(upstream.requests) == 1
    assert client.post("/interviews", json={"application_id": aid, "application": "replace submitted text"}).status_code == 422


def test_unknown_profile_cannot_poison_an_application_link(client, application, upstream):
    aid = submitted(client, application)
    response = client.post("/interviews", json={"application_id": aid, "profile_id": "generic_typo"})
    assert response.status_code == 422
    assert upstream.requests == []
    with Session(api.state["engine"]) as db:
        assert db.scalar(select(func.count()).select_from(store.InterviewLink)) == 0
    assert client.post("/interviews", json={"application_id": aid}).status_code == 201


def test_pending_link_replays_original_payload_even_after_application_data_changes(client, application, upstream):
    upstream.lose_reservation_response = True
    aid, pending = opened(client, application)
    original = deepcopy(upstream.requests[0][2])
    with Session(api.state["engine"]) as db:
        row = db.get(store.Application, aid)
        row.answers = {**row.answers, "what_you_make": "Later database text is not a new interview proposal."}
        db.commit()
    response = client.post("/interviews", json={"application_id": aid})
    assert response.status_code == 200 and response.json()["id"] == pending["id"]
    assert upstream.requests[-1][2] == original
    assert response.json()["session"]["application"] == original["application"]


def test_late_reservation_failure_and_conflicting_identity_do_not_replace_success(client, application, upstream):
    _, record = opened(client, application)
    eng = api.state["engine"]
    after_failure = store.record_reservation_error(eng, record["id"], {"code": "late_timeout", "message": "late failure"})
    assert after_failure.session_id == record["session_id"]
    assert after_failure.reservation_error is None
    with pytest.raises(store.InterviewLinkConflict):
        store.bind_interview_session(eng, record["id"], "session_conflicting")
    assert store.interview_link(eng, record["id"]).session_id == record["session_id"]


@pytest.mark.parametrize("field", ["application", "profile_id", "team_context", "sector", "stage", "clock_mode"])
def test_valid_shaped_reservation_for_different_inputs_is_never_bound(client, application, upstream, field):
    upstream.reserve_override = {field: "different-private-input"}
    aid, pending = opened(client, application)
    assert pending["reservation_status"] == "pending"
    assert pending["session_id"] is None and pending["session"] is None
    assert pending["reservation_error"]["code"] == "interview_reservation_mismatch"
    assert "different-private-input" not in json.dumps(pending)
    assert store.interview_link(api.state["engine"], pending["id"]).session_id is None
    upstream.reserve_override = None
    restored = client.post("/interviews", json={"application_id": aid})
    assert restored.status_code == 200 and restored.json()["id"] == pending["id"]
    assert restored.json()["reservation_status"] == "reserved"
    assert len(upstream.sessions) == 1


def test_lost_reservation_response_and_process_restart_keep_one_mapping(client, application, upstream):
    upstream.lose_reservation_response = True
    aid, pending = opened(client, application)
    assert pending["reservation_status"] == "pending"
    assert pending["session_id"] is None
    assert pending["reservation_error"]["code"] == "interview_timeout"
    assert "SECRET" not in json.dumps(pending)
    assert len(upstream.sessions) == 1
    count = len(upstream.requests)
    assert client.get(f"/interviews/{pending['id']}").json()["reservation_status"] == "pending"
    assert len(upstream.requests) == count, "GET must never retry reservation"
    assert client.post(f"/interviews/{pending['id']}/prepare", json={"expected_revision": 0}).status_code == 409
    assert len(upstream.requests) == count
    # New engine and HTTP client represent restart, not in-memory reuse.
    api.state["engine"] = store.engine_for(str(api.state["engine"].url))
    with httpx.Client(transport=httpx.MockTransport(upstream)) as restarted:
        api.state["interview_gateway"] = InterviewGateway("http://interviewer.test", restarted)
        response = client.post("/interviews", json={"application_id": aid})
    restored = response.json()
    assert response.status_code == 200
    assert restored["id"] == pending["id"]
    assert restored["reservation_status"] == "reserved" and restored["reservation_error"] is None
    assert len(upstream.sessions) == 1
    assert upstream.requests[0][2] == upstream.requests[-1][2]


def test_concurrent_creations_converge_on_one_durable_application_link(client, application, upstream):
    aid = submitted(client, application)
    upstream.barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(client.post, "/interviews", json={"application_id": aid}) for _ in range(2)]
        responses = [future.result(timeout=10) for future in futures]
    assert sorted(response.status_code for response in responses) == [200, 201]
    assert len({response.json()["id"] for response in responses}) == 1
    assert len({response.json()["session_id"] for response in responses}) == 1
    assert len(upstream.sessions) == 1
    with Session(api.state["engine"]) as db:
        assert db.scalar(select(func.count()).select_from(store.InterviewLink)) == 1


@pytest.mark.parametrize("failure,code", [(httpx.ConnectError, "interview_unavailable"), (500, "interview_upstream_error")])
def test_upstream_failure_keeps_stable_local_identity_without_leaking_error_bodies(client, application, upstream, failure, code):
    upstream.fail = failure
    aid, pending = opened(client, application)
    assert pending["reservation_status"] == "pending"
    assert pending["reservation_error"]["code"] == code
    assert "SECRET" not in json.dumps(pending)
    assert len(upstream.requests) == 1
    upstream.fail = None
    response = client.post("/interviews", json={"application_id": aid})
    assert response.json()["id"] == pending["id"]
    assert response.json()["reservation_status"] == "reserved"


def test_explicit_lifecycle_forwards_revision_and_answer_identity_unchanged(client, application, upstream):
    _, record = opened(client, application)
    base = f"/interviews/{record['id']}"
    assert client.get(base).json()["session"]["revision"] == 0
    for revision, action in enumerate(["prepare", "start", "answers", "retry", "finish"]):
        body = {"expected_revision": revision}
        if action == "answers":
            body.update(client_message_id="unique-message-001", answer='Exact "answer"\nwith whitespace.  ', skip=False)
        response = client.post(base + "/" + action, json=body)
        assert response.status_code == 200
        assert response.json()["session"]["revision"] == revision + 1
        assert upstream.requests[-1] == ("POST", f"/api/sessions/{record['session_id']}/{action}", body)
    before = len(upstream.requests)
    assert client.post(base + "/answers", json={"answer": "missing revision and message ID"}).status_code == 422
    assert len(upstream.requests) == before


def test_mutation_timeout_is_visible_and_never_automatically_repeated(client, application, upstream):
    _, record = opened(client, application)
    upstream.fail = httpx.ReadTimeout
    response = client.post(f"/interviews/{record['id']}/prepare", json={"expected_revision": 0})
    assert response.status_code == 504
    assert response.json()["detail"]["interview_id"] == record["id"]
    assert response.json()["detail"]["code"] == "interview_timeout"
    assert "SECRET" not in response.text
    assert len(upstream.requests) == 2


def test_report_requires_finish_and_gets_never_trigger_inference(client, application, upstream):
    _, record = opened(client, application)
    base = f"/interviews/{record['id']}"
    assert client.get(base + "/report").status_code == 409
    assert upstream.requests[-1][0] == "GET"
    assert len(upstream.requests) == 2
    upstream.sessions[record["session_id"]]["status"] = "finished"
    result = client.get(base + "/report")
    assert result.status_code == 200
    assert result.json()["id"] == record["id"]
    assert result.json()["report"]["summary"]["application"] == application_text(application["answers"])
    assert result.json()["evaluations"]["post_interview"]
    assert [method for method, _, _ in upstream.requests] == ["POST", "GET", "GET"]


def test_stale_revision_conflict_is_safe_and_does_not_retry(client, application, upstream):
    _, record = opened(client, application)
    response = client.post(f"/interviews/{record['id']}/start", json={"expected_revision": 99})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "interview_conflict"
    assert "SECRET" not in response.text
    assert len(upstream.requests) == 2


def test_oversized_answers_are_not_truncated_and_original_application_stays_saved(client, application, upstream):
    application["answers"]["what_you_make"] = "x" * 30000
    aid = submitted(client, application)
    response = client.post("/interviews", json={"application_id": aid})
    assert response.status_code == 422
    assert "30,000" in response.text
    assert upstream.requests == []
    assert client.get(f"/applications/{aid}").json()["answers"] == application["answers"]
