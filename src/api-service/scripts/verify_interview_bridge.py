#!/usr/bin/env python3
"""Explicit synthetic HTTP lifecycle check; no interview-runtime imports.

Mutation: --execute --api-url URL --application-file synthetic.json --output-dir NEW
After restart: --api-url URL --verify-saved OLD/verification.json --output-dir NEW
Set AC215_API_ID_TOKEN only when the API requires an IAM caller token. Tokens,
headers and raw transport errors are never written. No request is retried.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

UNKNOWN_ANSWER = (
    "I do not have additional evidence for this question. "
    "We need to check our records.\n"
)
QUESTIONS = {
    "what_you_make": "What is your company going to make? Describe your product and what it does or will do.",
    "why_this_idea": "Why did you pick this idea to work on? Do you have domain expertise in this area? How do you know people need what you're making?",
    "how_you_make_money": "How do or will you make money? How much could you make?",
    "competitors": "Who are your competitors? What do you understand about your business that they don't?",
    "how_far_along": "How far along are you? Are people using your product?",
    "why_this_accelerator": "What convinced you to apply to this accelerator?",
}


class VerificationError(ValueError):
    """A fixed diagnostic code, never arbitrary server or SDK text."""


def require(condition, code):
    if not condition:
        raise VerificationError(code)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def canonical_application(application):
    answers = application.get("answers", {})
    require(isinstance(answers, dict) and set(answers) == set(QUESTIONS),
            "six_written_answers_required")
    require(all(isinstance(answers[key], str) and answers[key] for key in QUESTIONS),
            "written_answers_must_be_nonempty_strings")
    return "\n\n".join(f"{key}\n{question}\nAnswer:\n{answers[key]}"
                       for key, question in QUESTIONS.items())


def safe_id(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,200}", value),
            "invalid_record_identifier")
    return value


def saved_state(session):
    # Timing is a GET-time projection, not a persisted revision. Everything else
    # must survive both read-only requests and service/container restarts exactly.
    return {key: value for key, value in session.items() if key != "timing"}


def validate_session(value, application_id, application_text, session_id=None):
    require(value.get("application_id") == application_id, "foreign_application_response")
    safe_id(value.get("id"))
    require(value.get("reservation_status") == "reserved", "reservation_not_completed")
    session = value.get("session")
    require(isinstance(session, dict), "session_missing")
    sid = safe_id(value.get("session_id"))
    require(session.get("session_id") == sid and (session_id is None or sid == session_id),
            "foreign_session_response")
    require(session.get("application") == application_text, "application_forwarding_mismatch")
    revision = session.get("revision")
    require(isinstance(revision, int) and not isinstance(revision, bool) and revision >= 0,
            "invalid_session_revision")
    return session


class Recorder:
    def __init__(self, client, api_url, output_dir, token=""):
        parsed = urlsplit(api_url)
        require(parsed.scheme in {"http", "https"} and parsed.hostname
                and not parsed.username and not parsed.password
                and not parsed.query and not parsed.fragment, "unsafe_api_url")
        require(not token or parsed.scheme == "https"
                or parsed.hostname in {"localhost", "127.0.0.1", "::1"},
                "iam_token_requires_https_or_loopback")
        require(not any(p.is_symlink() for p in (output_dir, *output_dir.parents)),
                "output_symlink_forbidden")
        require(not output_dir.exists(), "output_directory_exists")
        output_dir.mkdir(parents=True)
        self.client, self.url, self.out, self.token = client, api_url.rstrip("/"), output_dir, token
        self.sequence = 0

    def write(self, name, value):
        text = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
        if self.token:
            text = text.replace(self.token, "[REDACTED_IAM_TOKEN]")
        with (self.out / name).open("x", encoding="utf-8") as handle:
            handle.write(text)

    def request(self, label, method, path, *, payload=None, statuses=(200,), validate=None):
        self.sequence += 1
        record = {"step": label, "method": method, "path": path}
        began = time.monotonic()
        try:
            response = self.client.request(
                method, self.url + path, json=payload,
                headers={"Authorization": f"Bearer {self.token}"} if self.token else {},
                timeout=httpx.Timeout(connect=10, read=360, write=30, pool=10),
                follow_redirects=False,
            )
            record["http_status"] = response.status_code
            require(response.status_code in statuses, "unexpected_http_status")
            # Conflict bodies can contain arbitrary server diagnostics. Record
            # status only; this verifier deliberately tests these negative calls.
            if response.status_code == 409:
                return None
            require(len(response.content) <= 12_000_000, "response_too_large")
            try:
                body = response.json()
            except ValueError:
                raise VerificationError("non_json_response") from None
            require(isinstance(body, dict), "non_object_response")
            if validate:
                validate(body)
            record["body"] = body
            return body
        except httpx.RequestError:
            record["failure"] = "http_transport_failure_no_automatic_retry"
            raise VerificationError(record["failure"]) from None
        except VerificationError as exc:
            record["failure"] = str(exc)
            raise
        finally:
            record["duration_seconds"] = round(time.monotonic() - began, 3)
            self.write(f"{self.sequence:02d}-{label}.json", record)


def check_calls(session):
    calls = session.get("model_calls", [])
    require(bool(calls) and all(c.get("status") == "succeeded"
                and c.get("proposal_status") == "accepted" for c in calls),
            "failed_or_unaccepted_proposal")
    if session.get("mode") == "demo":
        require(all(c.get("mode") == "demo" for c in calls), "non_demo_call_recorded")


def run_lifecycle(recorder, application, *, expected_mode="demo", execute=False):
    require(execute, "explicit_execute_required")
    require(expected_mode in {"demo", "live"}, "invalid_expected_mode")
    text = canonical_application(application)
    checks = {}
    result = {"schema_version": 1, "kind": "synthetic_http_bridge",
              "api_url": recorder.url, "expected_mode": expected_mode, "checks": checks,
              "limitations": ["Scripted demo completion is not Gemini judgment validation.",
                              "The fixed unknown answer adds no new venture facts and is not an answer-quality test.",
                              "HTTP snapshots observe returned state; they do not inspect hidden server writes."]}
    recorder.write("input.json", {"synthetic_only": True, "application": application,
                                   "answer": UNKNOWN_ANSWER})
    try:
        health = recorder.request("health", "GET", "/health")
        require(health.get("status") == "ok" and health.get("model_loaded") is True,
                "ranking_model_not_loaded")
        checks["ranking_model_loaded"] = True
        created = recorder.request("application", "POST", "/applications", payload=application,
                                   statuses=(201,), validate=lambda body: require(
                                       body.get("venture_name") == application.get("venture_name"),
                                       "foreign_application_response"))
        aid = safe_id(created.get("id"))
        result["application_id"] = aid
        recorder.write("identity.json", {"application_id": aid})

        def application_matches(body):
            require(body.get("id") == aid and body.get("answers") == application["answers"]
                    and body.get("venture_name") == application.get("venture_name"),
                    "saved_application_mismatch")

        app_saved = recorder.request("application-read", "GET", f"/applications/{quote(aid)}",
                                     validate=application_matches)
        reservation = recorder.request("reserve", "POST", "/interviews",
                                       payload={"application_id": aid}, statuses=(201,),
                                       validate=lambda b: validate_session(b, aid, text))
        iid, sid = safe_id(reservation["id"]), safe_id(reservation["session_id"])
        result.update(interview_id=iid, session_id=sid)
        recorder.write("interview-identity.json", {"application_id": aid, "interview_id": iid,
                                                   "session_id": sid})
        base = f"/interviews/{quote(iid)}"

        def matches(body):
            require(body.get("id") == iid, "foreign_interview_response")
            return validate_session(body, aid, text, sid)

        def session_of(body, statuses):
            session = matches(body)
            require(session.get("mode") == expected_mode, "unexpected_interview_mode_no_prepare")
            require(session.get("status") in statuses and not session.get("error"),
                    "lifecycle_not_accepted")
            return session

        current = session_of(reservation, {"preparing"})
        require(current["revision"] == 0 and not current.get("model_calls")
                and not current.get("lookups"), "reservation_performed_inference")
        checks["canonical_application_exact"] = True
        checks["reservation_without_inference"] = True
        pure = recorder.request("reserved-read", "GET", base, validate=matches)
        require(saved_state(pure["session"]) == saved_state(current), "reservation_get_changed_state")
        recorder.request("unfinished-report", "GET", base + "/report", statuses=(409,))
        same = recorder.request("reserve-repeat", "POST", "/interviews",
                                payload={"application_id": aid}, validate=lambda b: require(
                                    b.get("id") == iid and b.get("session_id") == sid,
                                    "reservation_identity_changed"))
        require(same.get("reservation_status") == "reserved", "reservation_repeat_failed")
        checks["reservation_idempotent"] = True

        def action(label, name, body, statuses):
            nonlocal current
            before = current["revision"]
            value = recorder.request(label, "POST", base + "/" + name,
                                     payload=body, validate=matches)
            current = session_of(value, statuses)
            require(current["revision"] > before, "mutation_revision_did_not_advance")
            check_calls(current)
            return current

        action("prepare", "prepare", {"expected_revision": current["revision"]}, {"ready"})
        require(current.get("venture", {}).get("claims")
                and current.get("plan", {}).get("targets"), "prepared_graph_empty")
        pre = current.get("evaluations", {}).get("pre_interview")
        require(bool(pre), "pre_evaluation_missing")
        checks["prepared_graph_and_pre_evaluation"] = True
        action("start", "start", {"expected_revision": current["revision"]}, {"active"})
        question = current.get("pending_question")
        require(isinstance(question, dict) and question.get("text") and question.get("question_id"),
                "pending_question_missing")
        result["actual_opening_question"] = question
        answer_payload = {"expected_revision": current["revision"],
                          "client_message_id": "http-bridge-" + uuid.uuid4().hex,
                          "answer": UNKNOWN_ANSWER, "skip": False}
        recorder.write("answer-request.json", {"actual_question": question, **answer_payload})
        action("answer", "answers", answer_payload, {"active", "finished"})
        founders = [e for e in current.get("transcript", []) if e.get("role") == "founder"]
        require(len(founders) == 1 and founders[0].get("text") == UNKNOWN_ANSWER
                and founders[0].get("question_id") == question["question_id"],
                "exact_answer_or_question_link_missing")
        require(founders[0].get("turn_id") and any(
            row.get("turn_id") == founders[0]["turn_id"]
            and row.get("question_id") == question["question_id"]
            for row in current.get("assessments", [])), "saved_answer_unassessed")
        checks["exact_unknown_answer_saved"] = True
        checks["saved_answer_assessed"] = True
        answered = saved_state(current)
        repeat = recorder.request("answer-repeat", "POST", base + "/answers",
                                  payload=answer_payload, validate=matches)
        require(saved_state(repeat["session"]) == answered, "duplicate_answer_changed_state")
        recorder.request("stale-answer", "POST", base + "/answers", statuses=(409,),
                         payload={**answer_payload, "client_message_id": "stale-" + uuid.uuid4().hex})
        after_reads = recorder.request("answered-read", "GET", base, validate=matches)
        require(saved_state(after_reads["session"]) == answered, "read_or_conflict_changed_state")
        checks["answer_idempotent_and_stale_revision_rejected"] = True
        if current["status"] != "finished":
            action("finish", "finish", {"expected_revision": current["revision"]}, {"finished"})
        require(current.get("evaluations", {}).get("pre_interview") == pre,
                "pre_evaluation_changed")

        def report_matches(body):
            require(body.get("id") == iid and body.get("application_id") == aid
                    and body.get("session_id") == sid, "foreign_report_response")

        report = recorder.request("report", "GET", base + "/report", validate=report_matches)
        require(report.get("status") == "finished" and report.get("revision") == current["revision"]
                and report.get("report") == current.get("report")
                and report.get("evaluations") == current.get("evaluations")
                and report.get("evaluations", {}).get("post_interview")
                and report["evaluations"]["post_interview"].get("unassessed_answer_ids") == [],
                "completed_report_or_evaluations_missing")
        final = recorder.request("finished-read", "GET", base, validate=matches)
        require(saved_state(final["session"]) == saved_state(current), "report_read_changed_state")
        again = recorder.request("report-repeat", "GET", base + "/report", validate=report_matches)
        require(again == report, "report_changed_on_read")
        checks["finished_report_pre_post_and_pure_reads"] = True
        result.update(final_revision=current["revision"], final_status=current["status"],
                      canonical_application_sha256=digest(text), application_sha256=digest(app_saved),
                      final_state_sha256=digest(saved_state(current)), report_sha256=digest(report),
                      model_call_count=len(current.get("model_calls", [])),
                      passed=all(checks.values()))
    except (VerificationError, KeyError, TypeError) as exc:
        result.update(passed=False, failure=str(exc) if isinstance(exc, VerificationError)
                      else "invalid_response_contract")
    recorder.write("verification.json", result)
    return result


def verify_saved(recorder, saved):
    require(saved.get("passed") is True and saved.get("kind") == "synthetic_http_bridge",
            "completed_baseline_required")
    aid, iid, sid = (safe_id(saved.get(key)) for key in ("application_id", "interview_id", "session_id"))
    result = {"schema_version": 1, "kind": "read_only_restart_verification",
              "application_id": aid, "interview_id": iid, "session_id": sid, "checks": {}}
    try:
        def app_identity(body):
            require(body.get("id") == aid, "foreign_application_response")

        def link_identity(body):
            require(body.get("id") == iid and body.get("application_id") == aid
                    and body.get("session_id") == sid, "foreign_interview_response")
            session = body.get("session", {})
            require(session.get("session_id") == sid
                    and digest(session.get("application")) == saved["canonical_application_sha256"],
                    "foreign_session_response")

        def report_identity(body):
            require(body.get("id") == iid and body.get("application_id") == aid
                    and body.get("session_id") == sid, "foreign_report_response")

        app = recorder.request("application-read", "GET", f"/applications/{quote(aid)}",
                               validate=app_identity)
        link = recorder.request("interview-read", "GET", f"/interviews/{quote(iid)}",
                                validate=link_identity)
        report = recorder.request("report-read", "GET", f"/interviews/{quote(iid)}/report",
                                  validate=report_identity)
        result["checks"] = {
            "application_unchanged": digest(app) == saved["application_sha256"],
            "saved_state_unchanged": digest(saved_state(link["session"])) == saved["final_state_sha256"],
            "report_unchanged": digest(report) == saved["report_sha256"],
            "revision_unchanged": link["session"]["revision"] == saved["final_revision"],
            "model_calls_unchanged": len(link["session"].get("model_calls", [])) == saved["model_call_count"],
        }
        result["passed"] = all(result["checks"].values())
    except (VerificationError, KeyError, TypeError) as exc:
        result.update(passed=False, failure=str(exc) if isinstance(exc, VerificationError)
                      else "invalid_response_contract")
    recorder.write("verification.json", result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--application-file", type=Path)
    parser.add_argument("--expected-mode", choices=("demo", "live"), default="demo")
    parser.add_argument("--execute", action="store_true",
                        help="Create synthetic records and run explicit lifecycle steps")
    parser.add_argument("--verify-saved", type=Path, help="GET only, against prior verification.json")
    args = parser.parse_args(argv)
    if args.verify_saved:
        if args.execute or args.application_file:
            parser.error("--verify-saved is read-only; omit --execute and --application-file")
    elif not args.execute or not args.application_file:
        parser.error("Mutation requires --execute and a synthetic --application-file")
    try:
        source = json.loads((args.verify_saved or args.application_file).read_text())
        require(isinstance(source, dict), "input_must_be_json_object")
        with httpx.Client(trust_env=False, follow_redirects=False) as client:
            recorder = Recorder(client, args.api_url, args.output_dir,
                                os.environ.get("AC215_API_ID_TOKEN", ""))
            result = (verify_saved(recorder, source) if args.verify_saved else
                      run_lifecycle(recorder, source, expected_mode=args.expected_mode,
                                    execute=args.execute))
        print(json.dumps({key: result[key] for key in
                          ("passed", "application_id", "interview_id", "session_id", "failure")
                          if key in result}))
        return 0 if result.get("passed") else 1
    except (OSError, ValueError):
        print("Verifier input/output validation failed; no raw diagnostic emitted.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
