"""Credential-free verifier checks; actual CLI runs use ordinary HTTPX sockets."""

import importlib.util
import json
from copy import deepcopy
from pathlib import Path

import httpx
import pytest
from interview_gateway import application_text

PATH = Path(__file__).resolve().parents[1] / "scripts/verify_interview_bridge.py"
SPEC = importlib.util.spec_from_file_location("http_bridge_verifier", PATH)
verifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verifier)


class SyntheticHTTP:
    def __init__(self, application, mode="demo", preparation_error=False, unassessed=False):
        self.application = deepcopy(application)
        self.mode, self.preparation_error = mode, preparation_error
        self.unassessed = unassessed
        self.requests = []
        self.message = None
        self.link = None
        self.saved_application = {"id": "application-1", **self.application, "score": 42}

    def __call__(self, request):
        path, method = request.url.path, request.method
        body = json.loads(request.content) if request.content else None
        self.requests.append((method, path, body))
        if path == "/health":
            return httpx.Response(200, json={"status": "ok", "model_loaded": True})
        if path == "/applications":
            return httpx.Response(201, json={"id": "application-1",
                                            "venture_name": self.application["venture_name"]})
        if path == "/applications/application-1":
            return httpx.Response(200, json=self.saved_application)
        if path == "/interviews":
            if self.link:
                return httpx.Response(200, json={**self.link, "session": None})
            self.link = {"id": "interview-1", "application_id": "application-1",
                         "session_id": "session-1", "reservation_status": "reserved",
                         "session": {"session_id": "session-1", "revision": 0,
                                     "mode": self.mode, "status": "preparing",
                                     "application": verifier.canonical_application(self.application),
                                     "model_calls": [], "lookups": [], "transcript": [],
                                     "error": None}}
            return httpx.Response(201, json=self.link)
        session = self.link["session"]
        if path.endswith("/report"):
            if session["status"] != "finished":
                return httpx.Response(409, json={"detail": "not finished"})
            return httpx.Response(200, json={
                "id": self.link["id"], "session_id": self.link["session_id"],
                "application_id": self.link["application_id"], "revision": session["revision"],
                "status": "finished", "report": session["report"],
                "evaluations": session["evaluations"],
            })
        if method == "GET":
            return httpx.Response(200, json=self.link)
        if path.endswith("/answers") and body["client_message_id"] == self.message:
            return httpx.Response(200, json=self.link)
        if body["expected_revision"] != session["revision"]:
            return httpx.Response(409, json={"detail": "conflict"})
        session["revision"] += 1
        if path.endswith("/prepare"):
            session["model_calls"].append({"mode": self.mode, "status": "succeeded",
                                            "proposal_status": "accepted"})
            session.update(status="error" if self.preparation_error else "ready",
                           error={"code": "synthetic_failure"} if self.preparation_error else None,
                           venture={"claims": [{"id": "claim-1"}]},
                           plan={"targets": [{"id": "target-1"}]},
                           evaluations={"pre_interview": {"basis": "materials"},
                                        "post_interview": None})
        elif path.endswith("/start"):
            session.update(status="active", pending_question={
                "question_id": "question-1", "text": "What evidence can you provide?"})
        elif path.endswith("/answers"):
            self.message = body["client_message_id"]
            session["transcript"].append({"role": "founder", "text": body["answer"], "turn_id": "answer-1",
                                          "question_id": session["pending_question"]["question_id"]})
            session["assessments"] = [] if self.unassessed else [{
                "turn_id": "answer-1", "question_id": session["pending_question"]["question_id"]}]
        elif path.endswith("/finish"):
            session.update(status="finished", report={"summary": "Synthetic report"})
            session["evaluations"]["post_interview"] = {"basis": "assessed answer",
                                                         "unassessed_answer_ids": []}
        return httpx.Response(200, json=self.link)


def run(tmp_path, application, **kwargs):
    server = SyntheticHTTP(application, **kwargs)
    with httpx.Client(transport=httpx.MockTransport(server)) as client:
        recorder = verifier.Recorder(client, "http://127.0.0.1:9000", tmp_path / "run")
        result = verifier.run_lifecycle(recorder, application, execute=True)
    return result, server


def test_exact_forwarding_contract_matches_runtime(application):
    application["answers"]["what_you_make"] = "  Quoted café\n<script>text only</script>  "
    assert verifier.canonical_application(application) == application_text(application["answers"])


@pytest.fixture
def real_bridge(client, tmp_path):
    pytest.importorskip("interviewer", reason="Optional two-service contract test")
    from test_interview_end_to_end import bridge

    yield from bridge.__wrapped__(client, tmp_path)


def test_verifier_against_actual_two_service_contract(client, real_bridge, application, tmp_path):
    def send(request):
        response = client.request(request.method, request.url.path, content=request.content,
                                  headers={"content-type": "application/json"})
        return httpx.Response(response.status_code, content=response.content)

    with httpx.Client(transport=httpx.MockTransport(send)) as http:
        recorder = verifier.Recorder(http, "http://127.0.0.1:9000", tmp_path / "actual-contract")
        result = verifier.run_lifecycle(recorder, application, execute=True)
        assert result["passed"], result
        recorder = verifier.Recorder(http, "http://127.0.0.1:9000", tmp_path / "actual-read")
        assert verifier.verify_saved(recorder, result)["passed"]


def test_complete_sequence_and_read_only_restart(tmp_path, application):
    result, server = run(tmp_path, application)
    assert result["passed"], result
    assert result["final_revision"] == 4
    assert result["actual_opening_question"]["question_id"] == "question-1"
    before = len(server.requests)
    with httpx.Client(transport=httpx.MockTransport(server)) as client:
        recorder = verifier.Recorder(client, "http://127.0.0.1:9000", tmp_path / "restart")
        check = verifier.verify_saved(recorder, result)
    assert check["passed"]
    assert [method for method, _, _ in server.requests[before:]] == ["GET"] * 3
    assert len(list((tmp_path / "run").glob("*-*.json"))) >= 18


def test_restart_detects_changed_report(tmp_path, application):
    result, server = run(tmp_path, application)
    server.link["session"]["report"]["summary"] = "Different"
    with httpx.Client(transport=httpx.MockTransport(server)) as client:
        recorder = verifier.Recorder(client, "http://127.0.0.1:9000", tmp_path / "restart")
        check = verifier.verify_saved(recorder, result)
    assert not check["passed"]
    assert not check["checks"]["report_unchanged"]


def test_live_mode_stops_before_paid_step(tmp_path, application):
    result, server = run(tmp_path, application, mode="live")
    assert not result["passed"]
    assert result["failure"] == "unexpected_interview_mode_no_prepare"
    assert not any(path.endswith(("/prepare", "/start", "/answers", "/finish"))
                   for _, path, _ in server.requests)
    assert (tmp_path / "run/interview-identity.json").exists()


def test_http_200_error_state_is_failure_and_retained(tmp_path, application):
    result, server = run(tmp_path, application, preparation_error=True)
    assert not result["passed"] and result["failure"] == "lifecycle_not_accepted"
    record = json.loads(next((tmp_path / "run").glob("*-prepare.json")).read_text())
    assert record["http_status"] == 200
    assert record["body"]["session"]["status"] == "error"
    assert not any(path.endswith("/start") for _, path, _ in server.requests)


def test_saved_but_unassessed_answer_cannot_pass(tmp_path, application):
    result, server = run(tmp_path, application, unassessed=True)
    assert not result["passed"] and result["failure"] == "saved_answer_unassessed"
    assert not any(path.endswith("/finish") for _, path, _ in server.requests)


def test_foreign_response_not_saved_and_token_not_logged(tmp_path, application):
    secret = "synthetic-iam-token-should-never-persist"
    calls = []

    def responder(request):
        calls.append(request.headers.get("authorization"))
        return httpx.Response(200, json={"id": "foreign", "text": "foreign private text", "token": secret})

    with httpx.Client(transport=httpx.MockTransport(responder)) as client:
        recorder = verifier.Recorder(client, "https://example.test", tmp_path / "run", secret)
        with pytest.raises(verifier.VerificationError, match="foreign_record"):
            recorder.request("read", "GET", "/only-requested-id", validate=lambda b:
                             verifier.require(b["id"] == "expected", "foreign_record"))
        recorder.write("redaction.json", {"echo": secret})
    assert calls == ["Bearer " + secret]
    output = "".join(p.read_text() for p in (tmp_path / "run").glob("*.json"))
    assert secret not in output and "foreign private text" not in output


def test_transport_failure_never_logs_exception_or_retries(tmp_path, application):
    calls = []

    def timeout(request):
        calls.append(request)
        raise httpx.ReadTimeout("SECRET credentials and body", request=request)

    with httpx.Client(transport=httpx.MockTransport(timeout)) as client:
        recorder = verifier.Recorder(client, "https://example.test", tmp_path / "run")
        result = verifier.run_lifecycle(recorder, application, execute=True)
    assert not result["passed"] and len(calls) == 1
    assert "SECRET" not in "".join(p.read_text() for p in (tmp_path / "run").glob("*.json"))


def test_output_is_exclusive_and_no_accidental_execution(tmp_path, application):
    with httpx.Client(transport=httpx.MockTransport(lambda request: pytest.fail("no HTTP"))) as client:
        recorder = verifier.Recorder(client, "https://example.test", tmp_path / "run")
        with pytest.raises(verifier.VerificationError, match="explicit_execute_required"):
            verifier.run_lifecycle(recorder, application)
        with pytest.raises(verifier.VerificationError, match="output_directory_exists"):
            verifier.Recorder(client, "https://example.test", tmp_path / "run")
    with pytest.raises(SystemExit):
        verifier.main(["--api-url", "https://example.test", "--output-dir", str(tmp_path / "other")])


@pytest.mark.parametrize("url,token", [
    ("https://user:secret@example.test", ""), ("https://example.test?token=secret", ""),
    ("http://example.test", "secret"),
])
def test_unsafe_urls_and_token_transport_refused(tmp_path, url, token):
    with httpx.Client() as client, pytest.raises(verifier.VerificationError):
        verifier.Recorder(client, url, tmp_path / "run", token)
    assert not (tmp_path / "run").exists()
