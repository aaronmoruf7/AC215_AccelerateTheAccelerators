"""Both real HTTP applications, isolated stores, scripted reasoning and hash RAG.

The API dev group includes the sibling component for these integration tests.
They establish the service contract and recovery behavior, not model quality.
"""

from copy import deepcopy
from dataclasses import dataclass, field

import httpx
import pytest
from fastapi.testclient import TestClient

pytest.importorskip("interviewer", reason="Install ../interview-service for cross-service tests")

import api  # noqa: E402
import store  # noqa: E402
from interview_gateway import InterviewGateway, application_text  # noqa: E402
from interviewer.api import create_app  # noqa: E402
from interviewer.bootstrap import build_controller  # noqa: E402


@dataclass
class Bridge:
    controller: object
    upstream: TestClient
    lose_response_for: str | None = None
    requests: list = field(default_factory=list)

    def send(self, request):
        self.requests.append((request.method, request.url.path))
        response = self.upstream.request(
            request.method, request.url.path, content=request.content,
            headers={"content-type": "application/json"},
        )
        if self.lose_response_for == request.url.path:
            self.lose_response_for = None
            raise httpx.ReadTimeout("Simulated response loss AFTER server commit", request=request)
        return httpx.Response(response.status_code, content=response.content,
                              headers={"content-type": "application/json"})


@pytest.fixture
def bridge(client, tmp_path):
    controller = build_controller(
        data_dir=tmp_path / "interviewer",
        database_url=f"sqlite:///{tmp_path / 'interviewer.sqlite'}",
        mode="demo", embedding_backend="hash",
    )
    with TestClient(create_app(controller, include_ui=False)) as upstream:
        bridge = Bridge(controller, upstream)
        with httpx.Client(transport=httpx.MockTransport(bridge.send)) as transport:
            api.state["interview_gateway"].close()
            api.state["interview_gateway"] = InterviewGateway("http://interviewer.test", transport)
            yield bridge


def reserve(client, application):
    application_response = client.post("/applications", json=application)
    assert application_response.status_code == 201, application_response.text
    application_id = application_response.json()["id"]
    body = {"application_id": application_id}
    response = client.post("/interviews", json=body)
    assert response.status_code == 201, response.text
    return response.json(), body


def act(client, link, action, **extra):
    response = client.post(f"/interviews/{link['id']}/{action}", json={
        "expected_revision": link["session"]["revision"], **extra,
    })
    assert response.status_code == 200, response.text
    return response.json()


def test_application_through_completed_report_without_hidden_inference(client, application, bridge):
    # Deliberate whitespace checks that the bridge forwards exact founder text.
    application["answers"]["why_this_idea"] = "  We ran three market stalls.\nNo controlled comparison yet.  "
    link, body = reserve(client, application)
    session = link["session"]
    sid = link["session_id"]
    base = f"/interviews/{link['id']}"
    assert session["application"] == application_text(application["answers"])
    assert session["sector"] == application["info_sector"]
    assert session["stage"] == ""
    assert "founder-reported" in session["team_context"]
    assert application["venture_name"] in session["team_context"]
    for key in ("found_additional_cnt", "fins_ft_employees_m1", "fins_pt_employees_m1"):
        assert any(line.startswith(key) and line.endswith(f": {application[key]}")
                   for line in session["team_context"].splitlines())
    assert "found_name2_education" not in session["team_context"]
    assert session["time_target_seconds"] == 1200 and session["max_turns"] == 12
    assert session["model_calls"] == [] and session["lookups"] == []
    assert "stand-in" not in session["application"] and "score" not in session["application"]
    assert session["mode"] == "demo"
    replay = client.post("/interviews", json=body)
    assert replay.status_code == 200 and replay.json()["id"] == link["id"]
    assert bridge.requests == [("POST", "/api/session-reservations")]

    history = deepcopy(bridge.controller.store.history(sid))
    assert client.get(base).json()["session"]["status"] == "preparing"
    reviewer = client.get(base + "/reviewer")
    assert reviewer.status_code == 200, reviewer.text
    assert reviewer.json()["reviewer"]["activity"]["asked_count"] == 0
    assert client.get(base + "/report").status_code == 409
    assert bridge.controller.store.history(sid) == history

    link = act(client, link, "prepare")
    assert link["session"]["status"] == "ready"
    assert link["session"]["evaluations"]["pre_interview"]
    link = act(client, link, "start")
    question = link["session"]["pending_question"]
    assert question and link["session"]["status"] == "active"
    provisional = client.get(base + "/reviewer").json()["reviewer"]
    assert provisional["evaluation_status"]["display_basis"] == "provisional_current_state"
    assert provisional["activity"]["asked_count"] == 1
    assert provisional["activity"]["answered_count"] == 0
    before_answer = deepcopy(link)
    # Explicit synthetic unknown is valid for any actual pending question; the
    # integration test never invents a favorable response to a different probe.
    answer = "I do not have additional evidence for this question. We need to check our records.\n"
    link = act(client, link, "answers", answer=answer, client_message_id="e2e-founder-answer-001")
    assert link["session"]["status"] in {"active", "finished"}
    founder = [event for event in link["session"]["transcript"] if event["role"] == "founder"]
    assert len(founder) == 1 and founder[0]["text"] == answer
    assert founder[0]["question_id"] == question["question_id"]

    saved = deepcopy(bridge.controller.store.history(sid))
    duplicate = act(client, before_answer, "answers", answer=answer, client_message_id="e2e-founder-answer-001")
    assert duplicate["session"]["revision"] == link["session"]["revision"]
    assert bridge.controller.store.history(sid) == saved
    for extra in [
        {"answer": "Changed text", "client_message_id": "e2e-founder-answer-001"},
        {"answer": answer, "client_message_id": "e2e-founder-answer-002"},
    ]:
        response = client.post(base + "/answers", json={
            "expected_revision": before_answer["session"]["revision"], **extra,
        })
        assert response.status_code == 409
    assert bridge.controller.store.history(sid) == saved

    link = act(client, link, "finish")
    assert link["session"]["status"] == "finished"
    saved = deepcopy(bridge.controller.store.history(sid))

    def forbidden(*args, **kwargs):
        pytest.fail("Reading the interview/report must not invoke inference or retrieval")

    bridge.controller.provider_factory = forbidden
    bridge.controller.retrieval.search = forbidden
    for _ in range(2):
        read = client.get(base)
        report = client.get(base + "/report")
        reviewer = client.get(base + "/reviewer")
        assert read.status_code == report.status_code == reviewer.status_code == 200
        review = reviewer.json()
        assert review["session_id"] == sid
        assert review["revision"] == link["session"]["revision"]
        projection = review["reviewer"]
        assert projection["status"] == "finished"
        assert projection["evaluation_status"]["display_basis"] == "frozen_post_interview"
        assert projection["activity"]["answered_count"] == projection["activity"]["assessed_count"] == 1
        # The answer is attributable, but explicitly says the requested evidence is missing.
        evidence = next(e for e in projection["evidence"] if e["source_id"] == founder[0]["turn_id"])
        assert evidence["eligible_for_summary"] and evidence["quote"] == answer
        target = next(t for t in projection["targets"]
                      if question["question_id"] in t["activity"]["question_ids"])
        assert evidence["claim_id"] in target["evidence_ids"]
        assert target["finding"] == "insufficient_evidence"
        assert any(target["target_id"] in item["target_ids"] for item in projection["summary"]["unresolved"])
        assert report.json()["id"] == link["id"]
        assert report.json()["application_id"] == body["application_id"]
        assert report.json()["report"] == link["session"]["report"]
        assert report.json()["evaluations"]["post_interview"]
    assert bridge.controller.store.history(sid) == saved


def test_reviewer_links_a_milestone_interpretation_to_the_exact_answer(client, application, bridge):
    """A reviewer should get a finding and its source, even in the scripted demo."""
    link, _ = reserve(client, application)
    link = act(client, act(client, link, "prepare"), "start")
    question = link["session"]["pending_question"]
    assert "generic_program_milestone" in question["criterion_ids"]
    answer = ("We will launch three pilot kiosks within 90 days. If fewer than two operators "
              "renew, we will test a different distribution partner.")
    link = act(client, link, "answers", answer=answer, client_message_id="e2e-milestone-001")
    link = act(client, link, "finish")
    projection = client.get(f"/interviews/{link['id']}/reviewer").json()["reviewer"]
    source = next(e for e in projection["evidence"] if e["source_type"] == "interview")
    assert source["eligible_for_summary"] and source["quote"] == answer
    assert any(
        item["kind"] == "recorded_condition_interpretation"
        and item["interpretation"] and item["interpretation"] != answer
        and source["claim_id"] in item["evidence_ids"]
        and question["inquiry_target_id"] in item["target_ids"]
        for item in projection["summary"]["established"]
    )


def test_lost_reservation_response_recovers_same_session_after_database_reconnect(client, application, bridge):
    bridge.lose_response_for = "/api/session-reservations"
    link, body = reserve(client, application)
    assert link["reservation_status"] == "pending" and link["session_id"] is None
    assert link["reservation_error"]["code"] == "interview_timeout"
    pending_requests = list(bridge.requests)
    assert client.get(f"/interviews/{link['id']}").json()["reservation_status"] == "pending"
    assert bridge.requests == pending_requests  # GET cannot implicitly reserve.

    # Reconnect through a new DB engine, as after an application worker restart.
    old_engine = api.state["engine"]
    api.state["engine"] = store.engine_for(str(old_engine.url))
    old_engine.dispose()
    response = client.post("/interviews", json=body)
    assert response.status_code == 200
    recovered = response.json()
    assert recovered["id"] == link["id"] and recovered["reservation_status"] == "reserved"
    assert recovered["session"]["revision"] == 0
    assert len(bridge.controller.store.history(recovered["session_id"])) == 1
    assert recovered["session"]["model_calls"] == []


def test_lost_answer_response_does_not_repeat_update_or_spend_another_turn(client, application, bridge):
    link, _ = reserve(client, application)
    link = act(client, act(client, link, "prepare"), "start")
    sid = link["session_id"]
    path = f"/interviews/{link['id']}/answers"
    body = {"expected_revision": link["session"]["revision"],
            "client_message_id": "e2e-lost-answer-001",
            "answer": "We cannot yet substantiate that claim."}
    bridge.lose_response_for = f"/api/sessions/{sid}/answers"
    failed = client.post(path, json=body)
    assert failed.status_code == 504
    assert failed.json()["detail"]["interview_id"] == link["id"]
    saved = deepcopy(bridge.controller.store.history(sid))
    response = client.post(path, json=body)
    assert response.status_code == 200
    assert bridge.controller.store.history(sid) == saved
    founder = [event for event in response.json()["session"]["transcript"] if event["role"] == "founder"]
    assert len(founder) == 1 and founder[0]["text"] == body["answer"]
