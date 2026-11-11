"""One explicit step of a synthetic live Gemini interview, with durable local evidence.

New runs reserve an ID before preparation. Existing sessions are read-only unless
--start, --retry, --finish, or --answer-file is supplied. Answers are exact file
contents and require a caller-owned idempotency ID. No founder answer is generated,
no runtime budget is reset, and importing this module makes no model request.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from interviewer.bootstrap import build_controller
from interviewer.models import AnswerRequest, CreateSession

DEFAULT_CASE = {
    "application": (
        "Synthetic demo venture: We build quotation software for small CNC machine shops. "
        "Our prototype imports RFQ spreadsheet rows and matches past parts for human review. "
        "We do not read CAD or automatically set final prices. Two shops have piloted it, "
        "but neither has received a price offer and we have no paid contracts. Deployment "
        "calendar fell from six weeks with two staff to two weeks with six staff. We have "
        "no measured staff hours and have not separated reuse, staffing, and scope effects."
    ),
    "profile_id": "yc_public_guidance", "sector": "industrial software",
    "stage": "prototype with pilots", "clock_mode": "untimed",
}
CALL_FIELDS = {
    "stage", "operation", "provider", "model", "mode", "phase", "status", "proposal_status",
    "error_type", "duration_seconds", "latency_seconds", "response_id", "finish_reason",
    "reasoning_effort", "max_output_tokens", "effective_max_output_tokens", "adapter_version",
    "engine", "prompt_family", "model_role", "prompt_source", "response_schema_version",
    "investigation_context_version", "common_prompt", "reviewer_model_override",
    "request_content_characters", "research_adapter_version", "output_budget_source",
    "structural_rules_version",
    "provider_error_type", "provider_error_category", "provider_error_code", "provider_error_status",
    "provider_request_id", "provider_error_reason", "provider_retry_after_seconds",
    "provider_retry_delay_seconds", "error_diagnostics_version", "configured_timeout_seconds",
    "configured_max_retries", "configured_max_sdk_attempts", "transport_configuration_source",
    "context_unshared_characters", "context_record_count", "context_record_encoding",
    "reviewer_reasoning_effort_override",
    "review_batch_index", "review_batch_count", "review_batch_obligation_count",
    "review_total_obligation_count", "review_proposal_digest",
}
SECRET_KEY = re.compile(r"(?:api_key|secret|password|authorization|credentials?|private_key|access_token|refresh_token)", re.I)
OMIT_KEYS = {"headers", "request_headers", "response_headers", "raw_response", "database_url", "cookie"}


def now():
    return datetime.now(timezone.utc).isoformat()


def read_exact_text(path):
    with Path(path).open("r", encoding="utf-8", newline="") as stream:
        return stream.read()


def safe_call(call):
    """Export known diagnostics, never raw SDK request/response or credential data."""
    result = {key: value for key, value in call.items()
              if key in CALL_FIELDS and isinstance(value, (str, int, float, bool, type(None)))}
    result["usage"] = {key: value for key, value in (call.get("usage") or {}).items()
                       if (key.endswith("_count") or key.endswith("_tokens"))
                       and isinstance(value, (int, float)) and not isinstance(value, bool)}
    return result


def sanitized(value):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key in OMIT_KEYS or SECRET_KEY.search(key):
                result[key] = "[redacted]"
            elif key == "model_calls":
                result[key] = [safe_call(call) for call in item]
            elif key == "error" and item:
                result[key] = {"recorded": True, "detail": "See saved session; raw error text omitted from evidence export."}
            else:
                result[key] = sanitized(item)
        return result
    if isinstance(value, list):
        return [sanitized(item) for item in value]
    return value


def _json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()


def write_new(path: Path, value):
    """Publish one complete JSON file atomically, without replacing any path."""
    if path.is_symlink() or path.exists():
        raise FileExistsError(f"Evidence path already exists: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if any(parent.is_symlink() for parent in (path.parent, *path.parent.parents)):
        raise ValueError("Evidence directories must not contain symlinks")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".checkpoint-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(_json_bytes(value))
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path)  # Atomic and fails if another writer created path.
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def milestone(state):
    calls = state.get("model_calls", [])
    inv = state.get("investigation") or {}
    return {
        "session_id": state["session_id"], "revision": state["revision"], "status": state["status"],
        "recovery_stage": state.get("recovery_stage"), "turn_count": state.get("turn_count", 0),
        "model_call_count": len(calls),
        "rejected_proposals": sum(call.get("proposal_status") == "rejected" for call in calls),
        "failed_calls": sum(call.get("status") == "failed" for call in calls),
        "latest_call": safe_call(calls[-1]) if calls else None,
        "investigation_phase": inv.get("phase"), "investigation_cycle": inv.get("cycle"),
        "latest_event_kind": (inv.get("events") or [{}])[-1].get("kind"),
        "pending_question": deepcopy(state.get("pending_question")),
        "prepared_question": deepcopy(state.get("prepared_question")),
        "error_recorded": bool(state.get("error")),
    }


class Archive:
    def __init__(self, directory, session_id=None, emit=None):
        self.directory = Path(directory).absolute()
        if any(parent.is_symlink() for parent in (self.directory, *self.directory.parents)):
            raise ValueError("Evidence directories must not contain symlinks")
        self.directory.mkdir(parents=True, exist_ok=True)
        self.emit = emit or (lambda item: None)
        self.session_id = session_id
        self.added_revisions = []
        identity = self.directory / "session.json"
        if identity.is_symlink():
            raise ValueError("Session identity must not be a symlink")
        if identity.exists():
            saved_id = json.loads(identity.read_text())["session_id"]
            if not session_id or saved_id != session_id:
                raise ValueError("Existing evidence directory requires its exact --session-id")

    @contextmanager
    def locked(self):
        import fcntl

        lock = self.directory / ".walkthrough.lock"
        if lock.is_symlink():
            raise ValueError("Evidence lock must not be a symlink")
        with lock.open("a") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                identity = self.directory / "session.json"
                if identity.is_symlink():
                    raise ValueError("Session identity must not be a symlink")
                if identity.exists() and json.loads(identity.read_text())["session_id"] != self.session_id:
                    raise ValueError("Existing evidence directory requires its exact --session-id")
                yield
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def checkpoint(self, state):
        if self.session_id and state["session_id"] != self.session_id:
            raise ValueError("Cannot mix sessions in one evidence directory")
        self.session_id = state["session_id"]
        identity = self.directory / "session.json"
        if identity.is_symlink():
            raise ValueError("Session identity must not be a symlink")
        if identity.exists() and json.loads(identity.read_text())["session_id"] != self.session_id:
            raise ValueError("Cannot mix sessions in one evidence directory")
        if not identity.exists():
            write_new(identity, {"schema_version": "1.0.0", "session_id": self.session_id,
                                 "created_at": now(), "mode": state.get("mode"),
                                 "purpose": "Incremental synthetic interview evidence; local only."})
            self.emit({"event": "session_reserved", "session_id": self.session_id})
        path = self.directory / "snapshots" / f"revision-{state['revision']:06d}.json"
        if path.parent.is_symlink():
            raise ValueError("Checkpoint directory must not be a symlink")
        safe = sanitized(state)
        if path.is_symlink():
            raise ValueError("Checkpoint must not be a symlink")
        if path.exists():
            if json.loads(path.read_text())["session"] != safe:
                raise ValueError("An immutable checkpoint differs from the saved session revision")
            return
        mark = milestone(safe)
        write_new(path, {"schema_version": "1.0.0", "captured_at": now(),
                         "session": safe, "milestone": mark})
        self.added_revisions.append(state["revision"])
        self.emit({"event": "checkpoint", **mark})


class CheckpointStore:
    """Observe successful persistence; the underlying store remains authoritative."""
    def __init__(self, store, archive):
        self.store, self.archive = store, archive

    def __getattr__(self, name):
        return getattr(self.store, name)

    def create(self, state):
        self.store.create(state)
        self.archive.checkpoint(self.store.get(state["session_id"]))

    def save(self, state, expected_revision):
        self.store.save(state, expected_revision=expected_revision)
        self.archive.checkpoint(self.store.get(state["session_id"]))


def run_step(controller, output_dir, *, session_id=None, action="inspect", create_request=None,
             answer=None, client_message_id=None, expected_revision=None, emit=None):
    """Execute exactly one caller-selected operation; errors are saved, never retried."""
    if controller.mode != "live" or controller.config.runtime.get("provider") != "google_vertex":
        raise ValueError("This walkthrough requires a live Google Vertex controller")
    if action not in {"inspect", "prepare", "start", "answer", "retry", "finish"}:
        raise ValueError("Unknown walkthrough action")
    if session_id is None and action != "prepare":
        raise ValueError("A new session requires the prepare action")
    if action == "answer":
        if answer is None or not client_message_id:
            raise ValueError("An exact answer and explicit client_message_id are required")
        AnswerRequest(expected_revision=0, answer=answer, client_message_id=client_message_id)
    elif answer is not None or client_message_id is not None:
        raise ValueError("Answer text and message ID are only valid for the answer action")
    archive = Archive(output_dir, session_id, emit)
    original_store = controller.store
    with archive.locked():
        step_id = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{uuid4().hex[:8]}"
        step_dir = archive.directory / "steps" / step_id
        write_new(step_dir / "request.json", {
            "action": action, "session_id": session_id, "expected_revision": expected_revision,
            "client_message_id": client_message_id,
            "answer_sha256": hashlib.sha256(answer.encode()).hexdigest() if answer is not None else None,
            "created_at": now(),
        })
        state, failure = None, None
        controller.store = CheckpointStore(original_store, archive)
        try:
            if session_id is None:
                state = controller.create(create_request or CreateSession(**DEFAULT_CASE), defer_prepare=True)
                session_id = state["session_id"]
                # The store wrapper already saved revision 0 and session.json.
                state = controller.retry(session_id, state["revision"])
            else:
                state = original_store.get(session_id)
                if state is None:
                    raise KeyError("Session not found")
                if state.get("mode") != "live" or state["runtime_snapshot"].get("provider") != "google_vertex":
                    raise ValueError("The saved session is not a live Google Vertex interview")
                for saved in original_store.history(session_id):
                    archive.checkpoint(saved)
                revision = state["revision"] if expected_revision is None else expected_revision
                if action in {"retry", "start", "finish"}:
                    state = getattr(controller, action)(session_id, revision)
                elif action == "answer":
                    state = controller.answer(session_id, AnswerRequest(
                        expected_revision=revision, client_message_id=client_message_id, answer=answer,
                    ))
                elif action == "prepare":
                    raise ValueError("Existing sessions require explicit --retry to resume preparation")
        except Exception as exc:
            failure = {"operation": action, "error_type": type(exc).__name__,
                       "message": "Step failed; raw exception omitted. No automatic retry was attempted."}
        finally:
            controller.store = original_store
        session_id = session_id or archive.session_id
        if session_id:
            saved = original_store.get(session_id)
            if saved is not None:
                state = saved
                for snapshot in original_store.history(session_id):
                    archive.checkpoint(snapshot)
        views, view_errors = {}, {}
        read_checks = {}
        if state:
            before = deepcopy(original_store.get(session_id))
            history_before = deepcopy(original_store.history(session_id))
            for name, reader in (
                ("graph", lambda: controller.graph(session_id, revision=state["revision"])),
                ("evolution", lambda: controller.evolution(session_id, revision=state["revision"])),
                ("evaluations", lambda: controller.evaluations(session_id)),
            ):
                try:
                    view = reader()
                    write_new(step_dir / f"{name}.json", sanitized(view))
                    views[name] = str((step_dir / f"{name}.json").relative_to(archive.directory))
                except Exception as exc:
                    view_errors[name] = {"error_type": type(exc).__name__}
            after = original_store.get(session_id)
            read_checks = {
                "state_unchanged": before == after,
                "history_unchanged": history_before == original_store.history(session_id),
                "model_calls_unchanged": before.get("model_calls") == after.get("model_calls"),
            }
        result = {
            "schema_version": "1.0.0", "step_id": step_id, "action": action,
            "session_id": session_id, "milestone": milestone(sanitized(state)) if state else None,
            "failure": failure, "views": views, "view_errors": view_errors,
            "read_checks": read_checks, "checkpoint_revisions_added": archive.added_revisions,
            "passed": bool(state) and failure is None and not state.get("error")
            and not view_errors and all(read_checks.values()),
            "qualification": "Execution/checkpoint evidence only; semantic correctness and answer alignment require manual review. No repair or founder-answer loop is added by this harness.",
        }
        write_new(step_dir / "result.json", result)
        if emit:
            emit({"event": "step_complete", **result})
        return result


def main(argv=None, *, controller_factory=build_controller):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--session-id")
    parser.add_argument("--expected-revision", type=int)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--start", action="store_true")
    actions.add_argument("--retry", action="store_true")
    actions.add_argument("--finish", action="store_true")
    actions.add_argument("--answer-file", type=Path)
    parser.add_argument("--client-message-id")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--case-file", type=Path, help="JSON matching CreateSession, for synthetic fixture preparation")
    inputs.add_argument("--application-file", type=Path, help="Exact synthetic application text")
    args = parser.parse_args(argv)
    if bool(args.answer_file) != bool(args.client_message_id):
        parser.error("--answer-file and --client-message-id are required together")
    if not args.session_id and (args.start or args.retry or args.finish or args.answer_file):
        parser.error("Existing-session actions require --session-id")
    if args.session_id and (args.case_file or args.application_file):
        parser.error("Preparation inputs cannot modify an existing session")
    action = "answer" if args.answer_file else "start" if args.start else "retry" if args.retry else "finish" if args.finish else "inspect" if args.session_id else "prepare"
    request = None
    if not args.session_id:
        payload = json.loads(args.case_file.read_text()) if args.case_file else deepcopy(DEFAULT_CASE)
        if args.application_file:
            payload["application"] = read_exact_text(args.application_file)
        request = CreateSession.model_validate(payload)
    answer = read_exact_text(args.answer_file) if args.answer_file else None
    # Validate local arguments/output binding before loading embeddings or providers.
    Archive(args.output_dir, args.session_id)
    if answer is not None:
        AnswerRequest(expected_revision=0, answer=answer, client_message_id=args.client_message_id)
    controller = controller_factory(mode="live")
    result = run_step(controller, args.output_dir, session_id=args.session_id, action=action,
                      create_request=request, answer=answer, client_message_id=args.client_message_id,
                      expected_revision=args.expected_revision,
                      emit=lambda item: print(json.dumps(item, ensure_ascii=False), flush=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
