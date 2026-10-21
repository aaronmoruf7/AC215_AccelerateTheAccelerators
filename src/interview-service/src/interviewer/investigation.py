"""Bounded, durable investigation orchestration; adapters own model and search I/O.

Every paid result is checkpointed before interpretation/acceptance. Proposed graph
state remains quarantined until structural validation AND evidence review pass.
The engine checks feasibility, never ranks or substitutes a substantive strategy.
"""
from __future__ import annotations

from copy import deepcopy

from .configuration import digest
from .consequential_review import build_review_obligations, validate_review_checks
from .models import PlanBundle, UpdateBundle
from .requirement_evidence import (
    build_requirement_evidence_request,
    compare_requirement_assessment,
    reuse_requirement_assessment,
    validate_requirement_assessment,
)
from .state import InvalidProposal, apply_bundle, new_id, validate_candidate
from .structural_diagnostics import StructuralPreflightError, diagnose_graph_structure

GRAPH_FIELDS = (
    "venture", "plan", "criterion_map", "assessments", "assessment",
    "context_graph", "investigation_graph", "transitions",
)
LOOKUP_ACTIONS = {"retrieve_program", "retrieve_domain", "retrieve_venture"}


def initial_investigation(runtime):
    return {
        "version": "investigation_v1", "cycle": 0, "phase": "not_started",
        "review_contract": runtime.get("investigation_review_contract", "legacy"),
        "requirement_assessment": runtime.get("investigation_requirement_assessment", False),
        "events": [], "research": [], "pending": None, "review_feedback": None,
        "limits": {"calls": runtime.get("investigation_max_calls", 24),
                   "research": runtime.get("investigation_max_research", 2),
                   "retrieval": runtime.get("investigation_max_retrieval", 2),
                   "refinements": runtime.get("investigation_max_refinements", 2),
                   "repairs": runtime.get("investigation_max_repairs", 2)},
        "budget": {}, "allowed_actions": [], "context_pending": False,
    }


class InvestigationEngine:
    def __init__(self, controller, provider, researcher=None):
        self.c, self.provider, self.researcher = controller, provider, researcher

    def event(self, s, kind, data):
        s["investigation"]["events"].append({
            "event_id": new_id("event"), "kind": kind,
            "cycle": s["investigation"]["cycle"], "revision": s["revision"] + 1,
            "timestamp": self.c.clock().isoformat(), "data": deepcopy(data),
        })

    def save(self, s, stage):
        s["recovery_stage"] = stage
        s["investigation"]["phase"] = stage.removeprefix("investigate_")
        return self.c._save(s)

    def call(self, s, operation, provider=None, *args):
        inv = s["investigation"]
        if inv["budget"]["calls"] >= inv["limits"]["calls"]:
            self.event(s, "budget", {"reason": "Per-cycle model-call budget reached; accepted graph preserved."})
            raise InvalidProposal("Investigation model-call budget reached. Finish with known gaps or start a new session.")
        # Save intent before I/O. After a process death an uncertain call may be
        # repeated, but successful checkpointed results are never re-requested.
        inv["budget"]["calls"] += 1
        self.c._save(s)
        return self.c._call(s, operation, provider or self.provider, *args)

    def begin(self, s, kind):
        inv = s["investigation"]
        inv["cycle"] = sum(t["role"] == "founder" for t in s["transcript"])
        inv["budget"] = {"calls": 0, "research": 0, "retrieval": 0, "refinements": 0,
                         "guidance": 0, "private": 0}
        inv["pending"] = None
        inv["review_feedback"] = None
        inv["context_pending"] = False
        inv["context_lookup_start"] = len(s["lookups"])
        inv["proposal_kind"] = kind
        inv["repairs"] = 0
        inv["review_repairs"] = 0
        if kind == "initialize":
            self.c.retrieval.ingest_private(s["session_id"], s["application"], "application", "Applicant application")
            if s["team_context"]:
                self.c.retrieval.ingest_private(s["session_id"], s["team_context"], "team_context", "Applicant team context")
        else:
            answer = s["processing_answer"]
            self.c.retrieval.ingest_private(s["session_id"], answer["text"], answer["turn_id"], "Founder interview answer")
        self.save(s, "investigate_propose")

    def allowed(self, s):
        inv = s["investigation"]
        allowed = ["ask", "request_material", "finish"]
        if inv["budget"]["refinements"] < inv["limits"]["refinements"]:
            allowed += ["refine"]
            if inv["budget"]["research"] < inv["limits"]["research"] and s["policy_snapshot"].get("allow_autonomous_web_research"):
                allowed += ["research"]
            if inv["budget"]["retrieval"] < inv["limits"]["retrieval"]:
                scopes = s["profile_snapshot"]["allowed_retrieval_scopes"]
                allowed += [action for action, scope in (
                    ("retrieve_program", "program_guidance"),
                    ("retrieve_domain", "shared_knowledge"),
                    ("retrieve_venture", "venture_private"),
                ) if scope in scopes and inv["budget"].get(
                    "private" if action == "retrieve_venture" else "guidance", 0
                ) < s["policy_snapshot"].get(
                    "max_venture_queries_per_turn" if action == "retrieve_venture" else "max_guidance_queries_per_turn", 1
                )]
        # Research is not merely decorative: contextualize accepted findings in
        # a reviewed graph revision before releasing a question based on them.
        if inv["context_pending"]:
            allowed = [a for a in allowed if a not in {"ask", "request_material", "finish"}]
        # The product's preparation contract requires a public-context baseline.
        # The model still selects the gap, query and order. Existing snapshots
        # without this opt-in field keep their original discretionary behavior.
        if not s["started_at"] and s["runtime_snapshot"].get("investigation_require_initial_context", False):
            required = []
            if inv["budget"]["research"] == 0 and "research" in allowed:
                required.append("research")
            if inv["budget"]["retrieval"] == 0:
                required += [a for a in allowed if a in LOOKUP_ACTIONS and a != "retrieve_venture"]
            if required:
                allowed = required
        inv["allowed_actions"] = allowed
        return allowed

    def propose(self, s):
        inv = s["investigation"]
        kind = inv["proposal_kind"]
        if kind == "strategy":
            self.allowed(s)
            value = self.call(s, "strategy")
        elif kind == "update":
            value = self.call(s, "update", None, deepcopy(s["processing_answer"]))
        elif kind == "refine":
            # Only new, unreviewed context belongs to this refinement. The
            # provider separately includes older passages cited by the graph.
            start = inv.get("context_lookup_start", 0)
            passages = [p for x in s["lookups"][start:] for p in x.get("chunks", [])]
            passages = list({p["chunk_id"]: p for p in passages}.values())
            value = self.call(s, "refine", None, passages)
        else:
            value = self.call(s, "initialize")
        inv["pending"] = {"kind": kind, "bundle": value.model_dump(),
                          "call_index": len(s["model_calls"]) - 1, "preview": None}
        self.event(s, "proposal", {"kind": kind, "status": "awaiting_validation"})
        self.save(s, "investigate_validate")

    def validate(self, s):
        pending = s["investigation"]["pending"]
        kind, data = pending["kind"], pending["bundle"]
        if kind == "strategy":
            from .investigation_models import StrategyDecision

            decision = StrategyDecision.model_validate(data).model_dump()
            if decision["action"] not in self.allowed(s):
                raise InvalidProposal("Chosen action is outside current allowed_actions/budgets; select an allowed action.")
            if not set(decision["target_ids"]) <= {t["target_id"] for t in s["plan"]["targets"]}:
                raise InvalidProposal("Strategy references an unknown inquiry target")
            if not set(decision["condition_ids"]) <= {c["condition_id"] for c in s["venture"]["conditions"]}:
                raise InvalidProposal("Strategy references an unknown condition")
            if decision["action"] in LOOKUP_ACTIONS | {"research"}:
                if not decision["query"].strip() or len(decision["query"]) > 400:
                    raise InvalidProposal("Research/retrieval requires a focused query of 1–400 characters")
                if not decision["expected_information"].strip():
                    raise InvalidProposal("Research/retrieval requires an explicit information gap")
            if decision.get("candidate"):
                c = validate_candidate(decision["candidate"], s)
                c["candidate_id"] = new_id("candidate")
                remaining = self.c.timing(s)["remaining_seconds"] if s["started_at"] else None
                if remaining is not None and c["estimated_seconds"] > remaining:
                    raise InvalidProposal("Selected question exceeds remaining time; choose a shorter question or finish")
                decision["candidate"] = c
            pending["accepted"] = decision
            pending["preview"] = None
        else:
            schema = PlanBundle if kind == "refine" else UpdateBundle
            bundle = schema.model_validate(data)
            structural_issues = diagnose_graph_structure(s, bundle)
            if structural_issues:
                raise StructuralPreflightError(structural_issues)
            if kind == "refine" and bundle.candidates:
                raise InvalidProposal("Refine updates the graph; strategy selects the question separately")
            if kind == "update":
                event = s["processing_answer"]
                if bundle.assessment is None or bundle.assessment.question_id != event["question_id"] or bundle.assessment.turn_id != event["turn_id"]:
                    raise InvalidProposal("Answer update must assess the exact saved answer and question")
            proposed, accepted = apply_bundle(s, bundle, planner=kind == "refine")
            pending["accepted"] = accepted
            pending["preview"] = {k: deepcopy(proposed[k]) for k in GRAPH_FIELDS}
        if s["runtime_snapshot"].get("investigation_review_contract") == "consequential_v1":
            pending["review_obligations"] = build_review_obligations(s, {
                "kind": kind, "bundle": pending["accepted"], "preview": pending["preview"],
            })
        if (s["runtime_snapshot"].get("investigation_requirement_assessment", False)
                and any(o["kind"] == "requirement" and o.get("after") is not None
                        for o in pending.get("review_obligations", []))):
            pending["requirement_evidence_request"] = build_requirement_evidence_request(s, {
                "kind": kind, "bundle": pending["accepted"], "preview": pending["preview"],
                "review_obligations": pending["review_obligations"],
            })
            pending["assessment_repairs"] = 0
            self.save(s, "investigate_assess_requirements")
        else:
            self.save(s, "investigate_review")

    def assess_requirements(self, s):
        pending = s["investigation"]["pending"]
        for event in reversed(s["investigation"]["events"]):
            data = event.get("data") or {}
            if (event["kind"] != "requirement_assessment"
                    or event["cycle"] != s["investigation"]["cycle"]
                    or data.get("status") != "validated"):
                continue
            request = pending["requirement_evidence_request"]
            if data.get("request") == request:
                reused = deepcopy(data["assessment"])
            else:
                reused = reuse_requirement_assessment(data.get("request", {}), data.get("assessment", {}), request)
            if reused is not None and not validate_requirement_assessment(request, reused):
                pending["requirement_assessment"] = reused
                pending["assessment_reused_from"] = event["event_id"]
                pending.pop("assessment_call_index", None)
                self.save(s, "investigate_assessment_validate")
                return
        proposal = {"kind": pending["kind"], "bundle": pending["accepted"],
                    "preview": pending["preview"], "review_obligations": pending["review_obligations"]}
        value = self.call(s, "assess_requirements", None, proposal).model_dump()
        pending.pop("assessment_reused_from", None)
        pending["requirement_assessment"] = value
        pending["assessment_call_index"] = len(s["model_calls"]) - 1
        self.save(s, "investigate_assessment_validate")

    def validate_assessment(self, s):
        inv, pending = s["investigation"], s["investigation"]["pending"]
        issues = validate_requirement_assessment(pending["requirement_evidence_request"],
                                                 pending["requirement_assessment"])
        self.event(s, "requirement_assessment", {
            "proposal_kind": pending["kind"], "assessment": pending["requirement_assessment"],
            "request": pending["requirement_evidence_request"], "validation_issues": issues,
            "reused_from_event_id": pending.get("assessment_reused_from"),
            "status": "invalid" if issues else "validated",
        })
        if "assessment_call_index" in pending:
            s["model_calls"][pending["assessment_call_index"]]["proposal_status"] = "rejected" if issues else "accepted"
        if issues:
            pending["assessment_feedback"] = issues
            if pending["assessment_repairs"] >= inv["limits"]["repairs"]:
                self.save(s, "investigate_blocked")
                raise InvalidProposal("Requirement assessment completeness/citation repair budget exhausted; accepted state preserved")
            pending["assessment_repairs"] += 1
            self.save(s, "investigate_assess_requirements")
            return
        pending.pop("assessment_feedback", None)
        self.save(s, "investigate_review")

    def repair(self, s, feedback):
        inv = s["investigation"]
        pending = inv["pending"]
        if pending:
            s["model_calls"][pending["call_index"]]["proposal_status"] = "rejected"
        inv["review_feedback"] = deepcopy(feedback)
        if inv["repairs"] >= inv["limits"]["repairs"]:
            self.save(s, "investigate_blocked")
            raise InvalidProposal("Evidence/structure review still requires changes after bounded repairs. Accepted graph is preserved; inspect the review or finish with gaps.")
        inv["repairs"] += 1
        self.save(s, "investigate_propose")

    def review(self, s):
        pending = s["investigation"]["pending"]
        review_input = {"kind": pending["kind"], "bundle": pending["accepted"], "preview": pending["preview"]}
        if "review_obligations" in pending:
            review_input["review_obligations"] = deepcopy(pending["review_obligations"])
        if "requirement_assessment" in pending:
            review_input["requirement_assessment"] = deepcopy(pending["requirement_assessment"])
        value = self.call(s, "review", None, review_input).model_dump()
        pending["review"] = value
        pending["review_call_index"] = len(s["model_calls"]) - 1
        self.save(s, "investigate_review_validate")

    def validate_review(self, s):
        """A reviewer cannot invent a citation to make its verdict look grounded."""
        inv, pending = s["investigation"], s["investigation"]["pending"]
        value = deepcopy(pending["review"])
        record_ids = {"strategy", pending["kind"]}
        def collect(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    if key.endswith("_id") and isinstance(item, str):
                        record_ids.add(item)
                    collect(item)
            elif isinstance(value, list):
                for item in value:
                    collect(item)
        collect({k: s[k] for k in GRAPH_FIELDS})
        collect(s["profile_snapshot"])
        collect(pending["accepted"])
        collect(pending["preview"])
        record_ids.update(o["record_id"] for o in pending.get("review_obligations", []))
        evidence_ids = {c["claim_id"] for c in (pending["preview"] or s)["venture"]["claims"]}
        evidence_ids.update(p["chunk_id"] for lookup in s["lookups"] for p in lookup.get("chunks", [])
                            if p.get("session_id") in {None, s["session_id"]})
        bad = [support for support in value["supports"] if support["record_id"] not in record_ids
               or not set(support["evidence_ids"]) <= evidence_ids]
        check_errors = []
        if s["runtime_snapshot"].get("investigation_review_contract") == "consequential_v1":
            check_errors = validate_review_checks(pending.get("review_obligations", []), value, evidence_ids)
        if "requirement_assessment" in pending:
            check_errors.extend(compare_requirement_assessment(pending.get("review_obligations", []),
                                                              pending["requirement_assessment"]))
        contract_errors = [x for x in check_errors if x.get("kind", "contract") == "contract"]
        judgment_errors = [x for x in check_errors if x.get("kind") == "judgment"]
        # A known substantive objection must not be lost just because another
        # check is incomplete. Repair the proposal, preserving both diagnostics.
        if (bad or contract_errors) and not judgment_errors:
            s["model_calls"][pending["review_call_index"]]["proposal_status"] = "rejected"
            feedback = {"verdict": "revise", "summary": "Consequential review incomplete" if contract_errors else "Reviewer citation validation failed",
                        "issues": [{"record_id": x["record_id"], "issue": "Review references unknown records or evidence IDs",
                                    "required_change": "Use actual reviewed record IDs and only supplied claim_id or chunk_id evidence IDs; use strategy for action-wide reviews."} for x in bad]}
            feedback["issues"].extend({k: x.get(k) for k in ("record_id", "issue", "required_change")} for x in contract_errors)
            self.event(s, "review", {"proposal_kind": pending["kind"], "reviewer": "consequential_validator" if contract_errors else "citation_validator", **feedback})
            inv["review_feedback"] = feedback
            if inv.get("review_repairs", 0) >= inv["limits"]["repairs"]:
                self.save(s, "investigate_blocked")
                raise InvalidProposal("Review completeness/citation repair budget exhausted; accepted state preserved")
            inv["review_repairs"] = inv.get("review_repairs", 0) + 1
            self.save(s, "investigate_review")
            return
        # A check that finds inadequate evidence must reject the proposal even
        # when the model's aggregate verdict says accept. Never retry the review
        # merely to obtain a favorable opinion. Preserve its raw response.
        if judgment_errors:
            pending["raw_review"] = deepcopy(value)
            value["verdict"] = "revise"
            value["summary"] = "Consequential checks require proposal changes. " + value["summary"]
            value["issues"] = [*value.get("issues", []), *[
                {k: x.get(k) for k in ("record_id", "issue", "required_change")} for x in [*judgment_errors, *contract_errors]
            ]]
            if bad:
                value["issues"].append({"record_id": None,
                                        "issue": "Review also contained invalid support references.",
                                        "required_change": "Preserve valid substantive objections; re-review the revised proposal with valid references."})
            pending["review"] = deepcopy(value)
        s["model_calls"][pending["review_call_index"]]["proposal_status"] = "accepted"
        self.event(s, "review", {"proposal_kind": pending["kind"], **value,
                                "requirement_assessment": deepcopy(pending.get("requirement_assessment")),
                                "obligations": deepcopy(pending.get("review_obligations", []))})
        self.save(s, "investigate_accept" if value["verdict"] == "accept" else "investigate_repair")

    def next_proposal(self, s, kind):
        inv = s["investigation"]
        inv["proposal_kind"], inv["pending"], inv["review_feedback"], inv["repairs"] = kind, None, None, 0
        inv["review_repairs"] = 0
        self.save(s, "investigate_propose")

    def accept(self, s):
        inv, pending = s["investigation"], s["investigation"]["pending"]
        kind, accepted = pending["kind"], pending["accepted"]
        s["model_calls"][pending["call_index"]]["proposal_status"] = "accepted"
        if kind == "strategy":
            inv["action"] = deepcopy(accepted)
            self.event(s, "strategy", accepted)
            self.save(s, "investigate_execute")
        else:
            previous_transition_count = len(s["transitions"])
            for key, value in pending["preview"].items():
                s[key] = deepcopy(value)
            # Validation happens before review. Transition provenance must name
            # the later accepted boundary, not an earlier quarantined preview.
            for transition in s["transitions"][previous_transition_count:]:
                transition["revision"] = s["revision"] + 1
            if kind == "update":
                s.setdefault("assessment_revisions", {})[s["processing_answer"]["turn_id"]] = s["revision"] + 1
            if kind != "refine":
                s["knowledge_needs"] = accepted["knowledge_needs"]
            else:
                inv["context_pending"] = False
                inv["context_lookup_start"] = len(s["lookups"])
            self.event(s, "accepted", {"kind": kind, "change_reason": accepted["patch"]["change_reason"]})
            self.next_proposal(s, "strategy")

    def execute(self, s):
        inv, action = s["investigation"], s["investigation"]["action"]
        kind = action["action"]
        if kind == "research":
            self.save(s, "investigate_research")
        elif kind in LOOKUP_ACTIONS:
            s["knowledge_needs"] = [{"route": kind, "query": action["query"], "target_ids": action["target_ids"],
                                     "condition_ids": action["condition_ids"], "expected_use": action["expected_information"], "reason": action["rationale"]}]
            passages = self.c._retrieve(s)
            inv["budget"]["retrieval"] += 1
            scope_counter = "private" if kind == "retrieve_venture" else "guidance"
            inv["budget"][scope_counter] = inv["budget"].get(scope_counter, 0) + 1
            inv["context_pending"] = bool(passages) or inv["context_pending"]
            self.event(s, "retrieval", {"query": action["query"], "route": kind, "chunk_ids": [p["chunk_id"] for p in passages],
                                        "result": "Context retrieved; relevance still needs model review" if passages else "No matching context"})
            self.next_proposal(s, "strategy")
        elif kind == "refine":
            inv["budget"]["refinements"] += 1
            self.next_proposal(s, "refine")
        else:
            selected = action.get("candidate")
            remaining = self.c.timing(s)["remaining_seconds"] if s["started_at"] else None
            if selected and remaining is not None and selected["estimated_seconds"] > remaining:
                self.event(s, "budget", {"reason": "Review latency left insufficient time for the selected question; it was not released."})
                self.next_proposal(s, "strategy")
                return None
            s["decisions"].append({
                "decision_id": new_id("decision"), "revision": s["revision"] + 1,
                "plan_revision": s["plan"]["revision"], "selector": "gemini_strategy_v1",
                "candidates": [selected] if selected else [], "candidate_set_hash": digest([selected] if selected else []),
                "selected": selected, "remaining_seconds": self.c.timing(s)["remaining_seconds"],
                "profile_hash": s["snapshot_hashes"]["profile_snapshot"], "reason": action["rationale"],
                "alternatives": action["alternatives"], "created_at": self.c.clock().isoformat(),
            })
            inv["pending"] = None
            inv["phase"] = "complete"
            if kind == "finish":
                if not s["started_at"]:
                    self.c._capture_pre_evaluation(s)
                return self.c._finish(s, "model_recommended_finish")
            stop = self.c._budget_stop(s) if s["started_at"] else None
            if stop:
                return self.c._finish(s, stop)
            if s["started_at"]:
                s["status"] = "active"
                self.c._release_question(s, selected)
            else:
                s["status"] = "ready"
                s["prepared_question"] = selected
                self.c._capture_pre_evaluation(s)
            s["processing_answer"], s["error"], s["recovery_stage"] = None, None, None
            return self.c._save(s)
        return None

    def research(self, s):
        from .web_research import GoogleWebResearch

        inv = s["investigation"]
        if inv["budget"]["research"] >= inv["limits"]["research"]:
            self.event(s, "budget", {"reason": "Research attempt budget reached; strategy must use another action."})
            self.next_proposal(s, "strategy")
            return
        inv["budget"]["research"] += 1
        self.c._save(s)
        researcher = self.researcher or GoogleWebResearch(s["runtime_snapshot"])
        result = self.call(s, "research", researcher, deepcopy(inv["action"]))
        inv["pending_research"] = result
        inv["research_call_index"] = len(s["model_calls"]) - 1
        self.save(s, "investigate_research_accept")

    def accept_research(self, s):
        from .web_research import research_passages

        inv = s["investigation"]
        result = deepcopy(inv["pending_research"])
        passages = research_passages(result, s["session_id"])
        result["passages"] = passages
        inv["research"].append(result)
        inv["context_pending"] = bool(passages) or inv["context_pending"]
        s["lookups"].append({"route": "research", "query": result["query"], "reason": inv["action"]["rationale"],
                             "revision": s["revision"] + 1, "chunks": passages,
                             "filters": {"session_id": s["session_id"]},
                             "gap": None if passages else "No grounded web passages; research is not evidence"})
        s["model_calls"][inv["research_call_index"]]["proposal_status"] = "accepted"
        inv["pending_research"] = None
        self.event(s, "research", {"research_id": result["research_id"], "query": result["query"],
                                    "grounding_status": result["grounding_status"], "passage_count": len(passages)})
        self.next_proposal(s, "strategy")

    def resume(self, s):
        if s["recovery_stage"] in {"initialize", "update"}:
            self.begin(s, s["recovery_stage"])
        while True:
            stage = s["recovery_stage"]
            if stage == "investigate_propose":
                if s["investigation"]["proposal_kind"] == "strategy" and s["started_at"]:
                    stop = self.c._budget_stop(s)
                    if stop:
                        s["investigation"]["phase"] = "complete"
                        return self.c._finish(s, stop)
                self.propose(s)
            elif stage == "investigate_validate":
                try:
                    self.validate(s)
                except InvalidProposal as exc:
                    issues = exc.issues if isinstance(exc, StructuralPreflightError) else [{"record_id": None, "issue": str(exc), "required_change": "Repair the proposal while preserving supported meaning."}]
                    feedback = {"verdict": "revise", "summary": "Structural validation failed", "issues": issues}
                    self.event(s, "review", {"proposal_kind": s["investigation"]["proposal_kind"], "reviewer": "structural_validator", **feedback})
                    self.repair(s, feedback)
            elif stage == "investigate_assess_requirements":
                self.assess_requirements(s)
            elif stage == "investigate_assessment_validate":
                self.validate_assessment(s)
            elif stage == "investigate_review":
                self.review(s)
            elif stage == "investigate_review_validate":
                self.validate_review(s)
            elif stage == "investigate_repair":
                self.repair(s, s["investigation"]["pending"]["review"])
            elif stage == "investigate_accept":
                self.accept(s)
            elif stage == "investigate_execute":
                result = self.execute(s)
                if result is not None:
                    return result
            elif stage == "investigate_research":
                self.research(s)
            elif stage == "investigate_research_accept":
                self.accept_research(s)
            elif stage == "investigate_blocked":
                raise InvalidProposal("Review repair budget is exhausted. Inspect saved review feedback; finish with gaps or create a new session.")
            else:
                raise InvalidProposal("Unknown saved investigation stage")
