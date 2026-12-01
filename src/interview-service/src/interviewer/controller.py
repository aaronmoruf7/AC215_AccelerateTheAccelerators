"""One orchestration loop, with replaceable model, retrieval and persistence ports."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from time import perf_counter

from .configuration import Configuration, digest
from .evaluation import build_evaluation, compare_evaluations
from .evaluation_history import empty_evaluations, read_evaluations
from .models import AnswerRequest, CreateSession, ReserveSession
from .ports import ProviderFactory, ReasoningProvider, RetrievalPort
from .state import InvalidProposal, apply_bundle, new_id, select_candidate
from .storage import Storage, StorageConflict


def utc_now():
    return datetime.now(timezone.utc)


def parsed_time(value):
    return datetime.fromisoformat(value)


class InterviewController:
    def __init__(
        self,
        store: Storage,
        retrieval: RetrievalPort,
        config: Configuration,
        provider_factory: ProviderFactory,
        mode="demo",
        clock=utc_now,
        researcher_factory=None,
    ):
        self.store, self.retrieval, self.config = store, retrieval, config
        self.provider_factory, self.mode, self.clock = provider_factory, mode, clock
        self.researcher_factory = researcher_factory

    def get(self, session_id):
        state = self.store.get(session_id)
        if state is None:
            raise KeyError("Session not found")
        state["timing"] = self.timing(state)
        return state

    def explain(self, session_id, kind="question", record_id=None):
        """Read archived evidence without inference, state writes, or clock changes."""
        from .explanations import build_explanation

        current = self.store.get(session_id)
        if current is None:
            raise KeyError("Session not found")
        return build_explanation(self.store.history(session_id), current, kind, record_id)

    def evaluations(self, session_id):
        """Read frozen pre/post assessments without advancing state or invoking a model."""
        current = self.store.get(session_id)
        if current is None:
            raise KeyError("Session not found")
        saved = current.get("evaluations") or {}
        complete = saved.get("pre_interview") and (
            current["status"] != "finished" or saved.get("post_interview")
        )
        history = [] if complete else self.store.history(session_id)
        return read_evaluations(history, current)

    def reviewer(self, session_id):
        """Read the reviewer projection from one saved revision; no inference or writes."""
        from .reviewer_view import build_reviewer_view

        current = self.store.get(session_id)
        if current is None:
            raise KeyError("Session not found")
        return build_reviewer_view(self.store.history(session_id), current)

    def get_report(self, session_id):
        """Read a completed report and evaluations at one saved revision; no inference."""
        current = self.store.get(session_id)
        if current is None:
            raise KeyError("Session not found")
        if current["status"] != "finished" or current.get("report") is None:
            raise StorageConflict("Finish the interview before reading its saved report")
        saved = current.get("evaluations") or {}
        history = [] if saved.get("pre_interview") and saved.get("post_interview") else self.store.history(session_id)
        return {
            "session_id": session_id,
            "revision": current["revision"],
            "status": current["status"],
            "report": deepcopy(current["report"]),
            "evaluations": read_evaluations(history, current),
        }

    def graph(self, session_id, revision=None, target_id=None):
        """Project one saved graph, without model calls, new retrieval, or state changes."""
        from .graph_view import build_graph

        current = self.store.get(session_id)
        if current is None:
            raise KeyError("Session not found")
        return build_graph(self.store.history(session_id), current, revision, target_id)

    def evolution(self, session_id, revision=None, baseline_revision=None, target_id=None):
        """Compare exact saved graph boundaries without advancing the interview."""
        from .evolution import build_evolution

        current = self.store.get(session_id)
        if current is None:
            raise KeyError("Session not found")
        return build_evolution(self.store.history(session_id), current, revision, baseline_revision, target_id)

    def timing(self, state):
        end = parsed_time(state["finished_at"]) if state["finished_at"] else self.clock()
        elapsed = (
            max(0, (end - parsed_time(state["started_at"])).total_seconds())
            if state["started_at"]
            else 0
        )
        timed = state["clock_mode"] == "elapsed_target"
        return {
            "elapsed_seconds": elapsed,
            "remaining_seconds": max(0, state["time_target_seconds"] - elapsed) if timed else None,
            "overrun_seconds": max(0, elapsed - state["time_target_seconds"]) if timed else 0,
            "model_latency_seconds": round(
                sum(c["duration_seconds"] for c in state["model_calls"]), 3
            ),
            "preparation_model_latency_seconds": round(
                sum(
                    c["duration_seconds"]
                    for c in state["model_calls"]
                    if c.get("phase") == "preparation"
                ),
                3,
            ),
            "interview_model_latency_seconds": round(
                sum(
                    c["duration_seconds"]
                    for c in state["model_calls"]
                    if c.get("phase") == "interview"
                ),
                3,
            ),
            "clock_mode": state["clock_mode"],
            "server_time": self.clock().isoformat(),
        }

    def _save(self, state):
        before = state["revision"]
        state["revision"] += 1
        state["updated_at"] = self.clock().isoformat()
        state["plan"]["state_revision"] = state["revision"]
        self.store.save(state, expected_revision=before)
        return state

    def _check_revision(self, state, expected):
        if state["revision"] != expected:
            raise StorageConflict(
                f"Stale revision: expected {expected}; current is {state['revision']}. Refresh the session."
            )

    def create(self, request: CreateSession, *, defer_prepare: bool = False):
        """Reserve durable state before optional synchronous model preparation.

        Browser clients can defer preparation, persist the server-generated ID,
        then resume through retry. Losing a slow model response cannot then lose
        the only client reference to the saved interview. Existing callers retain
        the synchronous behavior by default.
        """
        state = self._initial_state(request, new_id("session"))
        self.store.create(state)
        if defer_prepare:
            return state
        with self.store.session_lock(state["session_id"]):
            return self._resume(state)

    def reserve(self, request: ReserveSession) -> tuple[dict, bool]:
        """Atomically reserve once; retries never enter a model/retrieval stage.

        The store's unique session ID arbitrates concurrent inserts. Avoid the
        long-running session lock so a reservation replay can read during prepare.
        """
        from .reservations import check_reservation, reservation_identity

        session_id, metadata, payload = reservation_identity(request)
        existing = self.store.get(session_id)
        if existing is not None:
            check_reservation(existing, metadata)
            return existing, False
        state = self._initial_state(payload, session_id)
        state["reservation"] = metadata
        try:
            self.store.create(state)
        except StorageConflict:
            existing = self.store.get(session_id)
            if existing is None:
                raise
            check_reservation(existing, metadata)
            return existing, False
        return state, True

    def prepare(self, session_id, expected_revision):
        """Start preparation once. Recovery after an error/crash is explicit retry."""
        with self.store.session_lock(session_id):
            state = self.get(session_id)
            if state["status"] == "ready":
                return state
            self._check_revision(state, expected_revision)
            if (state["started_at"] or state["status"] != "preparing"
                    or state.get("preparation_request") or state["model_calls"]
                    or state["revision"] != 0 or state["recovery_stage"] != "initialize"):
                raise StorageConflict(
                    "Preparation has already begun or this session is no longer preparable. "
                    "Read the saved state; use explicit Retry only for recovery."
                )
            # Persist intent before any remote call. A process crash cannot turn
            # another prepare request into an invisible repeat of that attempt.
            state["preparation_request"] = {"started_at": self.clock().isoformat()}
            self._save(state)
            return self._resume(state)

    def _initial_state(self, request: CreateSession, session_id: str):
        snapshots = self.config.snapshots(request.profile_id)
        timestamp = self.clock().isoformat()
        fmt = snapshots["profile_snapshot"]["interview_format"]
        state = {
            "session_id": session_id,
            "revision": 0,
            "schema_version": "1.1.0",
            "status": "preparing",
            "mode": self.mode,
            **request.model_dump(),
            **snapshots,
            "time_target_seconds": fmt["time_target_seconds"],
            "max_turns": fmt["max_turns"],
            "turn_count": 0,
            "created_at": timestamp,
            "updated_at": timestamp,
            "started_at": None,
            "finished_at": None,
            "pending_question": None,
            "prepared_question": None,
            "transcript": [],
            "model_calls": [],
            "venture": {
                "business": [],
                "classifications": [],
                "claims": [],
                "conditions": [],
                "hypotheses": [],
                "opportunity_paths": [],
            },
            "plan": {
                "plan_id": new_id("plan"),
                "revision": 0,
                "state_revision": 0,
                "profile_id": request.profile_id,
                "profile_version": snapshots["profile_snapshot"]["version"],
                "objective": "Characterize material uncertainties and conditional opportunities for human review.",
                "targets": [],
                "contract_history": [],
                "change_reason": "Initialization",
            },
            "criterion_map": [],
            "assessments": [],
            "assessment_revisions": {},
            "assessment": None,
            "context_graph": {"nodes": [], "edges": []},
            "investigation_graph": {"nodes": [], "edges": []},
            "lookups": [],
            "decisions": [],
            "transitions": [],
            "report": None,
            "evaluations": empty_evaluations(),
            "error": None,
            "validation_feedback": None,
            "stop_reason": None,
            "recovery_stage": "initialize",
            "knowledge_needs": [],
            "processing_answer": None,
            "processed_messages": {},
            "retrieval_snapshot": deepcopy(getattr(self.retrieval, "info", {})),
        }
        if self.mode == "live" and snapshots["runtime_snapshot"].get("orchestration") == "investigation_v1":
            from .investigation import initial_investigation

            state["investigation"] = initial_investigation(snapshots["runtime_snapshot"])
        return state

    def start(self, session_id, expected_revision):
        with self.store.session_lock(session_id):
            state = self.get(session_id)
            if state["started_at"] or state["status"] == "finished":
                return state
            self._check_revision(state, expected_revision)
            if state["status"] != "ready":
                raise StorageConflict("Prepare the session successfully before Start")
            state["started_at"] = self.clock().isoformat()
            state["status"] = "active"
            self._release_question(state, state["prepared_question"])
            state["prepared_question"] = None
            return self._save(state)

    def answer(self, session_id, request: AnswerRequest):
        with self.store.session_lock(session_id):
            state = self.get(session_id)
            content_hash = digest({"answer": request.answer, "skip": request.skip})
            existing = state["processed_messages"].get(request.client_message_id)
            if existing:
                if existing["content_hash"] != content_hash:
                    raise StorageConflict("This message ID was already used for different content")
                return state
            self._check_revision(state, request.expected_revision)
            if state["status"] != "active" or not state["pending_question"]:
                raise StorageConflict("There is no active pending question to answer")
            if not request.skip and not request.answer.strip():
                raise ValueError("Enter an answer or explicitly skip")
            question = state["pending_question"]
            event = {
                "turn_id": new_id("answer"),
                "role": "founder",
                "text": request.answer
                if not request.skip
                else "I cannot provide this information during this interview.",
                "question_id": question["question_id"],
                "client_message_id": request.client_message_id,
                "skip": request.skip,
                "created_at": self.clock().isoformat(),
            }
            # Persist the immutable answer BEFORE any retrieval/model operation.
            state["transcript"].append(event)
            state["processing_answer"] = event
            state["processed_messages"][request.client_message_id] = {
                "turn_id": event["turn_id"],
                "content_hash": content_hash,
            }
            state["status"] = "processing"
            state["recovery_stage"] = "update"
            self._save(state)
            return self._resume(state)

    def retry(self, session_id, expected_revision):
        with self.store.session_lock(session_id):
            state = self.get(session_id)
            self._check_revision(state, expected_revision)
            if state["status"] not in {"error", "processing", "preparing"}:
                return state
            state["error"] = None
            state["status"] = "processing" if state["started_at"] else "preparing"
            return self._resume(state)

    def finish(self, session_id, expected_revision):
        with self.store.session_lock(session_id):
            state = self.get(session_id)
            if state["status"] == "finished":
                return state
            self._check_revision(state, expected_revision)
            return self._finish(state, "explicit_user_request")

    def _call(self, state, stage, provider: ReasoningProvider, *args):
        state["timing"] = self.timing(state)
        started = perf_counter()
        try:
            output = getattr(provider, stage)(deepcopy(state), *args)
        except Exception as exc:
            metadata = deepcopy(getattr(provider, "last_call", {}))
            if metadata.get("operation") != stage:
                metadata = {}  # Do not attribute an earlier call's usage to this failure.
            state["model_calls"].append(
                {
                    **metadata,
                    "stage": stage,
                    "duration_seconds": round(perf_counter() - started, 4),
                    "mode": state["mode"],
                    "phase": "interview" if state["started_at"] else "preparation",
                    "status": "failed",
                    "error_type": type(exc).__name__,
                }
            )
            raise
        metadata = deepcopy(getattr(provider, "last_call", {}))
        state["model_calls"].append(
            {
                **metadata,
                "stage": stage,
                "duration_seconds": round(perf_counter() - started, 4),
                "mode": state["mode"],
                "phase": "interview" if state["started_at"] else "preparation",
                "status": "succeeded",
                "proposal_status": "pending_validation",
            }
        )
        return output

    @staticmethod
    def _proposal_accepted(state):
        """A completed provider response and an accepted state patch are distinct."""
        if state["model_calls"]:
            state["model_calls"][-1]["proposal_status"] = "accepted"
        state["validation_feedback"] = None

    def _resume(self, state):
        try:
            provider = self.provider_factory(state["mode"], state["runtime_snapshot"])
            if state.get("investigation", {}).get("version") == "investigation_v1":
                from .investigation import InvestigationEngine

                researcher = self.researcher_factory(state["runtime_snapshot"]) if self.researcher_factory else None
                return InvestigationEngine(self, provider, researcher).resume(state)
            stage = state["recovery_stage"]
            if stage == "initialize":
                self.retrieval.ingest_private(
                    state["session_id"],
                    state["application"],
                    "application",
                    "Applicant application",
                )
                if state["team_context"]:
                    self.retrieval.ingest_private(
                        state["session_id"],
                        state["team_context"],
                        "team_context",
                        "Applicant team context",
                    )
                bundle = self._call(state, "initialize", provider)
                state, accepted = apply_bundle(state, bundle)
                self._proposal_accepted(state)
                state["knowledge_needs"] = accepted["knowledge_needs"]
                state["recovery_stage"] = "plan"
                self._save(state)
            elif stage == "update":
                event = state["processing_answer"]
                self.retrieval.ingest_private(
                    state["session_id"], event["text"], event["turn_id"], "Founder interview answer"
                )
                bundle = self._call(state, "update", provider, deepcopy(event))
                if bundle.assessment is None:
                    raise InvalidProposal("Answer update must include an assessment")
                if (
                    bundle.assessment.question_id != event["question_id"]
                    or bundle.assessment.turn_id != event["turn_id"]
                ):
                    raise InvalidProposal(
                        "Assessment must refer to this pending answer and question"
                    )
                state, accepted = apply_bundle(state, bundle)
                self._proposal_accepted(state)
                state.setdefault("assessment_revisions", {})[event["turn_id"]] = state["revision"] + 1
                state["knowledge_needs"] = accepted["knowledge_needs"]
                state["recovery_stage"] = "plan"
                self._save(state)
            if state["started_at"]:
                stop = self._budget_stop(state)
                if stop:
                    self._record_no_lookup(
                        state, "Answer accepted and assessed; budget prevents another question"
                    )
                    return self._finish(state, stop)
            passages = self._retrieve(state)
            bundle = self._call(state, "plan", provider, passages)
            proposed, accepted = apply_bundle(state, bundle, planner=True)
            remaining = (
                self.timing(proposed)["remaining_seconds"] if proposed["started_at"] else None
            )
            selected = select_candidate(accepted["candidates"], proposed, remaining)
            self._proposal_accepted(proposed)
            proposed["decisions"].append(
                {
                    "decision_id": new_id("decision"),
                    "revision": proposed["revision"] + 1,
                    "plan_revision": proposed["plan"]["revision"],
                    "selector": "deterministic_ordinal_v1",
                    "candidates": accepted["candidates"],
                    "candidate_set_hash": digest(accepted["candidates"]),
                    "selected": selected,
                    "remaining_seconds": remaining,
                    "profile_hash": proposed["snapshot_hashes"]["profile_snapshot"],
                    "reason": selected["rationale"]
                    if selected
                    else "No feasible candidate within remaining budget",
                    "created_at": self.clock().isoformat(),
                }
            )
            state = proposed
            stop = self._budget_stop(state) if state["started_at"] else None
            if stop:
                return self._finish(state, stop)
            if not selected or selected["action"] == "finish":
                # A successful preparation can conclude without an opening. It
                # still has a complete materials-only boundary to preserve.
                if not state["started_at"]:
                    self._capture_pre_evaluation(state)
                all_closed = state["plan"]["targets"] and all(
                    t["disposition"] == "closed_for_now" for t in state["plan"]["targets"]
                )
                return self._finish(
                    state,
                    "sufficiently_characterized"
                    if selected and all_closed
                    else "no_feasible_material_action",
                )
            if state["started_at"]:
                state["status"] = "active"
                self._release_question(state, selected)
            else:
                state["status"] = "ready"
                state["prepared_question"] = selected
                self._capture_pre_evaluation(state)
            state["processing_answer"] = None
            state["recovery_stage"] = None
            state["error"] = None
            return self._save(state)
        except StorageConflict:
            raise
        except Exception as exc:
            if isinstance(exc, InvalidProposal):
                message = str(exc)
                if message.startswith("Unresolved local reference:"):
                    message = "A new local reference is unresolved; declare it in this proposal or use an existing saved ID."
                state["validation_feedback"] = {
                    "stage": state.get("recovery_stage"),
                    "code": "invalid_proposal",
                    "message": message[:400],
                }
                if state["model_calls"] and state["model_calls"][-1].get("proposal_status") == "pending_validation":
                    state["model_calls"][-1]["proposal_status"] = "rejected"
            # No raw provider payload/key/stack trace is sent to the browser.
            detail = getattr(exc, "public_message", None) or (
                str(exc)
                if isinstance(exc, (InvalidProposal, ValueError))
                else "Check server configuration, connection and credentials; retry resumes the saved stage."
            )
            state["status"] = "error"
            state["error"] = f"{type(exc).__name__}: {detail[:400]}"
            return self._save(state)

    def _record_no_lookup(self, state, reason):
        state["lookups"].append(
            {
                "route": "no_lookup",
                "reason": reason,
                "chunks": [],
                "revision": state["revision"],
                "query": "",
            }
        )

    def _retrieve(self, state):
        needs = state["knowledge_needs"]
        if not needs:
            self._record_no_lookup(
                state, "No explicit knowledge need; use direct state and founder evidence"
            )
            return []
        results, guidance, private = [], 0, 0
        policy, profile = state["policy_snapshot"], state["profile_snapshot"]
        for need in needs:
            targets = {t["target_id"] for t in state["plan"]["targets"]}
            conditions = {c["condition_id"] for c in state["venture"]["conditions"]}
            if (
                not set(need["target_ids"]) <= targets
                or not set(need["condition_ids"]) <= conditions
            ):
                raise InvalidProposal("Knowledge need references a missing target or condition")
            route = need["route"]
            record = {**need, "revision": state["revision"], "chunks": [], "filters": {}}
            scope = {
                "retrieve_program": "program_guidance",
                "retrieve_domain": "shared_knowledge",
                "retrieve_venture": "venture_private",
            }.get(route)
            if scope:
                if scope not in profile["allowed_retrieval_scopes"]:
                    raise InvalidProposal("Profile does not authorize this retrieval scope")
                is_private = scope == "venture_private"
                exhausted = (
                    private >= policy.get("max_venture_queries_per_turn", 1)
                    if is_private
                    else guidance >= policy.get("max_guidance_queries_per_turn", 1)
                )
                if exhausted:
                    record["route"] = "no_lookup"
                    record["reason"] = (
                        "Per-turn lookup budget reached; gap retained. " + need["reason"]
                    )
                else:
                    if not is_private:
                        saved = state.get("retrieval_snapshot") or {}
                        current = getattr(self.retrieval, "info", {}) or {}
                        release_keys = ("corpus_release_id", "corpus_release_digest")
                        if any(saved.get(key) != current.get(key) for key in release_keys):
                            raise ValueError(
                                "Public retrieval corpus release differs from this session's saved release. "
                                "Restore the original release (or original unversioned index) before retrying, "
                                "or prepare a new session."
                            )
                        record.update({key: current[key] for key in release_keys if current.get(key) is not None})
                    filters = {
                        "scope": scope,
                        "profile_id": profile["profile_id"],
                        "allowed_source_ids": profile["allowed_source_ids"]
                        if scope == "program_guidance"
                        else None,
                        "session_id": state["session_id"] if is_private else None,
                        "sectors": list(
                            dict.fromkeys(
                                [x.strip().lower() for x in state["sector"].split(",") if x.strip()]
                                + [c["label"].lower() for c in state["venture"]["classifications"]]
                            )
                        )
                        or None,
                        "top_k": policy.get("retrieval_top_k", 3),
                    }
                    record["filters"] = filters
                    record["chunks"] = self.retrieval.search(need["query"], **filters)
                    record["gap"] = (
                        None
                        if record["chunks"]
                        else "No matching indexed context; domain expertise remains a gap"
                    )
                    private += int(is_private)
                    guidance += int(not is_private)
            elif route == "reuse_context":
                seen = set()
                for lookup in reversed(state["lookups"]):
                    for chunk in lookup.get("chunks", []):
                        if chunk["chunk_id"] not in seen:
                            record["chunks"].append(chunk)
                            seen.add(chunk["chunk_id"])
                    if len(seen) >= policy.get("retrieval_top_k", 3):
                        break
                record["chunks"] = record["chunks"][: policy.get("retrieval_top_k", 3)]
            state["lookups"].append(record)
            results.extend(record["chunks"])
        return list({c["chunk_id"]: c for c in results}.values())

    def _budget_stop(self, state):
        if state["clock_mode"] == "elapsed_target" and self.timing(state)["remaining_seconds"] <= 0:
            return "elapsed_target"
        if state["turn_count"] >= state["max_turns"]:
            return "turn_limit"
        return None

    def _release_question(self, state, candidate):
        question = {
            **candidate,
            "question_id": new_id("question"),
            "decision_id": state["decisions"][-1]["decision_id"],
            "released_at": self.clock().isoformat(),
        }
        state["pending_question"] = question
        state["transcript"].append(
            {
                "turn_id": question["question_id"],
                "question_id": question["question_id"],
                "decision_id": question["decision_id"],
                "candidate_id": question["candidate_id"],
                "role": "interviewer",
                "text": question["text"],
                "created_at": question["released_at"],
            }
        )
        state["turn_count"] += 1

    def _capture_pre_evaluation(self, state):
        evaluations = state.setdefault("evaluations", empty_evaluations())
        if evaluations.get("pre_interview") is None:
            evaluations["pre_interview"] = build_evaluation(
                state, "pre_interview", source_revision=state["revision"] + 1
            )

    def _finish(self, state, reason):
        # Legacy sessions retain their actual pre-start evidence boundary. Never
        # derive a missing baseline from a state that already contains answers.
        evaluations = state.setdefault("evaluations", empty_evaluations())
        if evaluations.get("pre_interview") is None:
            evaluations["pre_interview"] = read_evaluations(
                self.store.history(state["session_id"]), state
            )["pre_interview"]
        state["status"] = "finished"
        state["finished_at"] = self.clock().isoformat()
        state["stop_reason"] = reason
        state["pending_question"] = None
        state["prepared_question"] = None
        state["recovery_stage"] = None
        state["error"] = None
        evaluations["post_interview"] = build_evaluation(
            state, "post_interview", source_revision=state["revision"] + 1
        )
        if evaluations["pre_interview"]:
            evaluations["comparison"] = compare_evaluations(
                evaluations["pre_interview"], evaluations["post_interview"]
            )
        state["report"] = build_report(state, self.timing(state))
        return self._save(state)


def project_criteria(state: dict, profile: dict | None = None):
    """Projection never mutates canonical evidence. Alternate profiles use canonical keys."""
    profile = profile or state["profile_snapshot"]
    same_profile = profile["profile_id"] == state["profile_snapshot"]["profile_id"]
    supplied = {c["criterion_id"]: c for c in state["criterion_map"]} if same_profile else {}
    result = []
    for criterion in profile["criteria"]:
        cid = criterion["criterion_id"]
        conditions = [
            c
            for c in state["venture"]["conditions"]
            if c["canonical_key"] in criterion["core_conditions"]
        ]
        condition_ids = {c["condition_id"] for c in conditions}
        targets = [
            t
            for t in state["plan"]["targets"]
            if (
                cid in t["criterion_ids"]
                if same_profile
                else bool(set(t["condition_ids"]) & condition_ids)
            )
        ]
        if cid in supplied:
            result.append(
                {
                    **supplied[cid],
                    "definition": criterion["definition"],
                    "source_refs": criterion["source_refs"],
                    "mapping_origin": criterion["mapping_origin"],
                }
            )
            continue
        coverage = (
            "unexplored"
            if not targets or all(t["coverage"] == "unexplored" for t in targets)
            else "addressed"
            if all(t["coverage"] in {"addressed", "not_applicable"} for t in targets)
            else "partial"
        )
        result.append(
            {
                "criterion_id": cid,
                "definition": criterion["definition"],
                "target_ids": [t["target_id"] for t in targets],
                "condition_ids": list(condition_ids),
                "claim_ids": sorted({i for c in conditions for i in c["claim_ids"]}),
                "favorable_indications": [
                    c["interpretation"] for c in conditions if c["status"] == "supported"
                ],
                "concerns": [
                    c["interpretation"]
                    for c in conditions
                    if c["status"] in {"challenged", "mixed"}
                ],
                "unknowns": [c["proposition"] for c in conditions if c["status"] == "unknown"]
                or (["Not investigated in this interview"] if not targets else []),
                "coverage": coverage,
                "interpretation": "Projection of attributed evidence; no admission judgment.",
                "source_refs": criterion["source_refs"],
                "mapping_origin": criterion["mapping_origin"],
            }
        )
    return result


def build_report(state, timing):
    targets = state["plan"]["targets"]
    claims = state["venture"]["claims"]
    return {
        "title": "Evidence-linked interview review",
        "evaluations": deepcopy(state.get("evaluations", empty_evaluations())),
        "mode": state["mode"],
        "source_basis": state["profile_snapshot"]["source_basis"],
        "summary": {
            "application": state["application"],
            "business": state["venture"]["business"],
            "claim_ids": [
                c["claim_id"] for c in claims if c["source_type"] in {"application", "team_context"}
            ],
        },
        "criteria": project_criteria(state),
        "opportunity_synthesis": state["venture"]["opportunity_paths"],
        "eligibility_observations": [],
        "target_outcomes": targets,
        "next_evidence_requests": list(
            dict.fromkeys(
                gap
                for t in targets
                for gap in (
                    t["remaining_gaps"] + t["resolution_contract"]["external_verification_needs"]
                )
            )
        ),
        "claims": claims,
        "stop_reason": state["stop_reason"],
        "timing": timing,
        "unassessed_answer_ids": [
            t["turn_id"]
            for t in state["transcript"]
            if t["role"] == "founder"
            and t["turn_id"] not in {a["turn_id"] for a in state["assessments"]}
        ],
        "limits": [
            "Founder reports are attributed, not independently verified.",
            "Unexplored dimensions are not unfavorable evidence.",
            "Public guidance mapping is team-authored, not an official admissions rubric.",
            "Text elapsed time includes reading, typing, retrieval and model latency.",
            "Demo mode uses deterministic heuristics; live judgment quality needs separate human evaluation."
            if state["mode"] == "demo"
            else "Structured outputs and reference checks do not establish semantic correctness.",
        ],
        "snapshot_hashes": state["snapshot_hashes"],
        "profile_version": state["profile_snapshot"]["version"],
        "plan_revision": state["plan"]["revision"],
        "selector": "deterministic_ordinal_v1",
        "decisions_experiment": "off",
        "report_method": "deterministic_projection_of_validated_state",
        "model_calls": state["model_calls"],
    }
