"""Credential-free audit of the required initial-context refinement transition."""

from copy import deepcopy

import pytest
from test_investigation import APPLICATION, Reasoner, configure

from interviewer.configuration import Configuration, Runtime
from interviewer.demo_provider import DemoProvider
from interviewer.investigation import should_direct_initial_refinement
from interviewer.investigation_models import StrategyDecision
from interviewer.models import CreateSession
from interviewer.ports import ProviderError

PUBLIC_TEXT = "Public onboarding context can inform questions; it does not establish venture capability."


def context_state():
    return {
        "started_at": None,
        "runtime_snapshot": {
            "investigation_require_initial_context": True,
            "investigation_direct_initial_refinement": True,
        },
        "investigation": {
            "cycle": 0, "context_pending": True, "context_lookup_start": 0,
            "budget": {"research": 1, "retrieval": 1, "guidance": 1, "refinements": 0, "calls": 7},
            "limits": {"refinements": 2, "calls": 24},
        },
        "lookups": [{"route": "retrieve_domain", "chunks": [{
            "chunk_id": "public_fixture", "text": PUBLIC_TEXT, "scope": "shared_knowledge",
            "source_id": "public_fixture_source", "source_type": "domain_guidance", "session_id": None,
        }]}],
    }


def test_direct_refinement_predicate_is_pure_and_requires_a_new_public_context():
    state = context_state()
    before = deepcopy(state)
    assert should_direct_initial_refinement(state)
    assert state == before
    state["investigation"]["context_lookup_start"] = 1
    assert not should_direct_initial_refinement(state)


@pytest.mark.parametrize("change", [
    "missing_pin", "disabled_pin", "optional_context", "started", "later_cycle",
    "research_missing", "retrieval_missing", "public_corpus_missing", "no_pending_context",
    "empty_lookups", "empty_passages", "private_only", "refinements_exhausted",
    "calls_exhausted", "already_routed",
])
def test_direct_refinement_does_not_bypass_legacy_scope_or_budgets(change):
    state = context_state()
    inv = state["investigation"]
    if change == "missing_pin":
        state["runtime_snapshot"].pop("investigation_direct_initial_refinement")
    elif change == "disabled_pin":
        state["runtime_snapshot"]["investigation_direct_initial_refinement"] = False
    elif change == "optional_context":
        state["runtime_snapshot"]["investigation_require_initial_context"] = False
    elif change == "started":
        state["started_at"] = "2026-10-23T12:00:00Z"
    elif change == "later_cycle":
        inv["cycle"] = 1
    elif change == "research_missing":
        inv["budget"]["research"] = 0
    elif change == "retrieval_missing":
        inv["budget"]["retrieval"] = 0
    elif change == "public_corpus_missing":
        inv["budget"]["guidance"] = 0
    elif change == "no_pending_context":
        inv["context_pending"] = False
    elif change == "empty_lookups":
        state["lookups"] = []
    elif change == "empty_passages":
        state["lookups"][0]["chunks"] = []
    elif change == "private_only":
        state["lookups"][0]["route"] = "retrieve_venture"
        state["lookups"][0]["chunks"][0]["scope"] = "venture_private"
    elif change == "refinements_exhausted":
        inv["budget"]["refinements"] = inv["limits"]["refinements"]
    elif change == "calls_exhausted":
        inv["budget"]["calls"] = inv["limits"]["calls"]
    elif change == "already_routed":
        inv["direct_initial_refinement_routed"] = True
    before = deepcopy(state)
    assert not should_direct_initial_refinement(state)
    assert state == before


def test_one_remaining_call_can_route_without_promising_review_completion():
    state = context_state()
    state["investigation"]["budget"]["calls"] = 23
    assert should_direct_initial_refinement(state)


class InitialContextReasoner(Reasoner):
    def __init__(self, research_first, fail_refine=False):
        super().__init__()
        self.research_first = research_first
        self.fail_refine = fail_refine
        self.review_kinds = []

    def strategy(self, state):
        self.calls.append("strategy")
        budget = state["investigation"]["budget"]
        first, second = ("research", "retrieve_domain") if self.research_first else ("retrieve_domain", "research")
        for action in (first, second):
            done = budget["research"] if action == "research" else budget["guidance"]
            if not done:
                return StrategyDecision(
                    action=action, rationale="Scripted required public baseline",
                    query="Industrial deployment repeatability", expected_information="Public context for follow-up questions",
                )
        if state["investigation"]["context_pending"]:
            return StrategyDecision(action="refine", rationale="Scripted review of context applicability")
        candidate = DemoProvider.plan(self, state, []).candidates[0]
        return StrategyDecision(
            action=candidate.action, rationale="Scripted model-selected next question",
            target_ids=[candidate.inquiry_target_id], candidate=candidate,
        )

    def refine(self, state, passages):
        if self.fail_refine:
            self.fail_refine = False
            self.calls.append("refine")
            raise ProviderError("Synthetic refinement timeout after saved required transition")
        return super().refine(state, passages)

    def review(self, state, proposal):
        self.review_kinds.append(proposal["kind"])
        return super().review(state, proposal)


class PublicResearch:
    def __init__(self, fail=False):
        self.calls = 0
        self.fail = fail
        self.last_call = {"operation": "research", "provider": "offline_fixture"}

    def research(self, state, request):
        self.calls += 1
        if self.fail:
            raise ProviderError("Synthetic research outage; no grounded result was obtained")
        return {
            "research_id": "research_public_fixture", "session_id": state["session_id"],
            "query": request["query"], "retrieved_at": "2026-10-23T12:00:00Z",
            "summary": PUBLIC_TEXT, "response_parts": [{"part_index": 0, "text": PUBLIC_TEXT}],
            "sources": [{"source_id": "web_public_fixture", "url": "https://example.org/context",
                         "title": "Synthetic public context", "grounding_chunk_index": 0}],
            "findings": [{"text": PUBLIC_TEXT, "source_ids": ["web_public_fixture"],
                          "segment": {"part_index": 0, "start_index": 0, "end_index": len(PUBLIC_TEXT), "text": PUBLIC_TEXT},
                          "grounding_chunk_indices": [0]}],
            "search_queries": [request["query"]], "search_entry_point_html": "",
            "grounding_status": "grounded", "limitations": [],
        }


def run_preparation(controller, monkeypatch, *, direct, research_first, fail_refine=False, fail_research=False):
    reasoner = InitialContextReasoner(research_first, fail_refine)
    c = configure(controller, reasoner)
    c.config.runtime.update(
        investigation_require_initial_context=True,
        investigation_direct_initial_refinement=direct,
        investigation_review_batch_size=0,
        investigation_max_calls=40,
        investigation_max_research=1 if fail_research else 2,
    )
    research = PublicResearch(fail_research)
    c.researcher_factory = lambda runtime: research
    queries = []

    def retrieve(state):
        queries.append(deepcopy(state["knowledge_needs"]))
        chunks = deepcopy(context_state()["lookups"][0]["chunks"])
        state["lookups"].append({"route": "retrieve_domain", "query": "Synthetic public lookup",
                                 "revision": state["revision"] + 1, "chunks": chunks})
        return chunks

    monkeypatch.setattr(c, "_retrieve", retrieve)
    state = c.create(CreateSession(application=APPLICATION, clock_mode="untimed"))
    return c, state, reasoner, research, queries


@pytest.mark.parametrize("research_first", [True, False])
def test_both_context_orders_save_two_calls_but_keep_refinement_review(controller, monkeypatch, research_first):
    c, legacy, old_provider, old_research, old_queries = run_preparation(
        controller, monkeypatch, direct=False, research_first=research_first,
    )
    assert legacy["status"] == "ready", legacy["error"]
    c, direct, provider, research, queries = run_preparation(
        controller, monkeypatch, direct=True, research_first=research_first,
    )
    assert direct["status"] == "ready", direct["error"]
    assert len(legacy["model_calls"]) - len(direct["model_calls"]) == 2
    assert old_provider.calls.count("strategy") - provider.calls.count("strategy") == 1
    assert old_provider.calls.count("review") - provider.calls.count("review") == 1
    assert provider.calls.count("refine") == old_provider.calls.count("refine") == 1
    assert provider.review_kinds.count("refine") == old_provider.review_kinds.count("refine") == 1
    assert research.calls == old_research.calls == len(queries) == len(old_queries) == 1
    inv = direct["investigation"]
    assert inv["budget"]["refinements"] == 1
    assert inv["budget"]["calls"] == len(direct["model_calls"])
    transitions = [event for event in inv["events"] if event["kind"] == "required_transition"]
    assert len(transitions) == 1
    assert transitions[0]["data"]["source"] == "controller"
    assert transitions[0]["data"]["action"] == "refine"
    assert inv["direct_initial_refinement_routed"] is True
    history = c.store.history(direct["session_id"])
    routed = next(snapshot for snapshot in history
                  if any(event["kind"] == "required_transition" for event in snapshot["investigation"]["events"]))
    assert routed["investigation"]["proposal_kind"] == "refine"
    assert routed["investigation"]["budget"]["refinements"] == 1
    assert routed["investigation"]["allowed_actions"] == ["refine"]
    assert routed["prepared_question"] is None
    assert not any(PUBLIC_TEXT in claim["statement"] for claim in direct["venture"]["claims"])
    assert direct["decisions"][-1]["selector"] == "gemini_strategy_v1"
    assert not any(event["kind"] == "required_transition" for event in legacy["investigation"]["events"])


def test_saved_required_transition_resumes_refinement_without_repeating_sources_or_reservation(controller, monkeypatch):
    c, failed, provider, research, queries = run_preparation(
        controller, monkeypatch, direct=True, research_first=True, fail_refine=True,
    )
    assert failed["status"] == "error"
    assert failed["recovery_stage"] == "investigate_propose"
    assert failed["investigation"]["proposal_kind"] == "refine"
    assert failed["investigation"]["budget"]["refinements"] == 1
    assert not should_direct_initial_refinement(failed)
    before = deepcopy(c.store.history(failed["session_id"]))
    resumed_provider = InitialContextReasoner(True)
    c.provider_factory = lambda *args: resumed_provider
    ready = c.retry(failed["session_id"], failed["revision"])
    assert ready["status"] == "ready", ready["error"]
    assert resumed_provider.calls[0] == "refine"
    assert resumed_provider.review_kinds[0] == "refine"
    assert research.calls == len(queries) == 1
    assert ready["investigation"]["budget"]["refinements"] == 1
    assert sum(event["kind"] == "required_transition" for event in ready["investigation"]["events"]) == 1
    assert c.store.history(ready["session_id"])[:len(before)] == before


def test_failed_research_attempt_does_not_claim_grounding_but_actual_public_rag_can_be_refined(controller, monkeypatch):
    c, failed, _, research, queries = run_preparation(
        controller, monkeypatch, direct=True, research_first=True, fail_research=True,
    )
    assert failed["status"] == "error"
    assert failed["recovery_stage"] == "investigate_research"
    assert failed["investigation"]["budget"]["research"] == 1
    ready = c.retry(failed["session_id"], failed["revision"])
    assert ready["status"] == "ready", ready["error"]
    assert research.calls == 1  # The exhausted research-attempt allowance is not reset.
    assert len(queries) == 1
    assert ready["investigation"]["research"] == []
    assert not any(lookup["route"] == "research" for lookup in ready["lookups"])
    assert any(lookup["route"] == "retrieve_domain" and lookup["chunks"] for lookup in ready["lookups"])
    transitions = [event for event in ready["investigation"]["events"] if event["kind"] == "required_transition"]
    assert len(transitions) == 1
    assert ready["investigation"]["budget"]["refinements"] == 1
    assert any(event["kind"] == "accepted" and event["data"]["kind"] == "refine"
               for event in ready["investigation"]["events"])
    assert any(call["stage"] == "research" and call["status"] == "failed" for call in ready["model_calls"])


def test_new_google_configuration_opts_in_while_missing_historical_runtime_field_defaults_off(monkeypatch):
    monkeypatch.setenv("INTERVIEWER_LLM_PROVIDER", "google_vertex")
    monkeypatch.setenv("INTERVIEWER_ORCHESTRATION", "investigation_v1")
    config = Configuration()
    assert config.runtime["version"] == "1.1.5"
    assert config.runtime["investigation_direct_initial_refinement"] is True
    pinned = config.snapshots("yc_public_guidance")["runtime_snapshot"]
    historical = deepcopy(config.runtime)
    historical.pop("investigation_direct_initial_refinement")
    assert Runtime.model_validate(historical).investigation_direct_initial_refinement is False
    config.runtime["investigation_direct_initial_refinement"] = False
    assert pinned["investigation_direct_initial_refinement"] is True
