"""Independent investigation-control regressions; scripted, no cloud calls."""

from copy import deepcopy

import pytest
from test_investigation import APPLICATION, Reasoner, configure, create

from interviewer.investigation import InvestigationEngine
from interviewer.investigation_models import EvidenceReview
from interviewer.models import AnswerRequest, Candidate, CreateSession, PlanBundle, StatePatch
from interviewer.ports import ProviderError
from interviewer.state import InvalidProposal


@pytest.mark.parametrize("invalid", ["record", "evidence"])
def test_review_cannot_accept_invented_record_or_evidence_references(controller, invalid):
    class ForgedReview(Reasoner):
        def review(self, state, proposal):
            self.calls.append("review")
            preview = proposal.get("preview") or state
            condition = preview["venture"]["conditions"][0]["condition_id"]
            claim = preview["venture"]["claims"][0]["claim_id"]
            return EvidenceReview(
                verdict="accept", summary="Claims to have reviewed supplied evidence",
                supports=[{
                    "record_id": "invented-condition" if invalid == "record" else condition,
                    "evidence_ids": ["invented-passage" if invalid == "evidence" else claim],
                    "explanation": "This must not become a valid evidence-linked review.",
                }],
            )

    state = create(configure(controller, ForgedReview()))
    assert state["status"] == "error"
    assert state["venture"]["claims"] == []
    assert state["prepared_question"] is None


def test_failed_research_attempts_consume_durable_research_budget(controller):
    class FailedSearch:
        calls = 0
        last_call = {"operation": "research", "provider": "fake_search"}

        def research(self, state, request):
            self.calls += 1
            raise ProviderError("Simulated uncertain paid search failure")

    reasoner = Reasoner()
    c = configure(controller, reasoner)
    s = c.create(CreateSession(application=APPLICATION, clock_mode="untimed"), defer_prepare=True)
    engine = InvestigationEngine(c, reasoner, FailedSearch())
    engine.begin(s, "initialize")
    s["investigation"]["limits"]["research"] = 1
    s["investigation"]["action"] = {
        "action": "research", "query": "Generic industrial onboarding", "rationale": "Need context",
        "expected_information": "Public context", "target_ids": [], "condition_ids": [],
    }
    engine.save(s, "investigate_research")
    with pytest.raises(ProviderError):
        engine.research(s)
    assert c.get(s["session_id"])["investigation"]["budget"]["research"] == 1
    engine.research(s)
    assert engine.researcher.calls == 1
    assert s["recovery_stage"] == "investigate_propose"
    assert s["investigation"]["proposal_kind"] == "strategy"


def test_saved_search_is_reused_after_result_normalization_failure(controller, monkeypatch):
    from interviewer import web_research

    class Search:
        calls = 0
        last_call = {"operation": "research", "provider": "fake_search"}

        def research(self, state, request):
            self.calls += 1
            return {
                "research_id": "research_saved_fixture", "session_id": state["session_id"],
                "query": request["query"], "grounding_status": "ungrounded",
                "sources": [], "findings": [], "summary": "No supported context found.",
            }

    reasoner, search = Reasoner(), Search()
    c = configure(controller, reasoner)
    s = c.create(CreateSession(application=APPLICATION, clock_mode="untimed"), defer_prepare=True)
    engine = InvestigationEngine(c, reasoner, search)
    engine.begin(s, "initialize")
    s["investigation"]["action"] = {
        "action": "research", "query": "Generic industrial onboarding", "rationale": "Need context",
        "expected_information": "Public context", "target_ids": [], "condition_ids": [],
    }
    engine.save(s, "investigate_research")
    engine.research(s)
    pending = c.get(s["session_id"])
    assert pending["recovery_stage"] == "investigate_research_accept"
    assert pending["investigation"]["pending_research"]["research_id"] == "research_saved_fixture"
    original = web_research.research_passages

    def fail_normalization(*args):
        raise ValueError("Simulated normalization interruption")

    monkeypatch.setattr(web_research, "research_passages", fail_normalization)
    with pytest.raises(ValueError, match="normalization interruption"):
        engine.accept_research(s)
    monkeypatch.setattr(web_research, "research_passages", original)
    recovered = c.get(s["session_id"])
    InvestigationEngine(c, reasoner, search).accept_research(recovered)
    assert search.calls == 1
    assert len(recovered["investigation"]["research"]) == 1
    assert recovered["investigation"]["budget"]["research"] == 1
    assert len(recovered["lookups"]) == 1
    assert recovered["model_calls"][0]["proposal_status"] == "accepted"


def test_question_feasibility_is_rechecked_after_review_latency(controller):
    reasoner = Reasoner()
    c = configure(controller, reasoner)
    s = create(c)
    s = c.start(s["session_id"], s["revision"])
    candidate = {key: deepcopy(s["pending_question"][key]) for key in Candidate.model_fields}
    candidate.update(estimated_seconds=20, repeat_justification="Auditing the same pending strategy")
    s["clock_mode"] = "elapsed_target"
    s["time_target_seconds"] = 30
    s["investigation"]["action"] = {
        "action": "ask", "rationale": "Selected before a slow review", "candidate": candidate,
        "target_ids": [candidate["inquiry_target_id"]], "condition_ids": candidate["condition_ids"],
        "alternatives": [],
    }
    engine = InvestigationEngine(c, reasoner)
    turns_before = s["turn_count"]
    c.clock.advance(25)  # Review finishes while positive, but inadequate, time remains.
    try:
        engine.execute(s)
    except InvalidProposal:
        pass
    assert s["turn_count"] == turns_before


def test_target_transition_revision_is_actual_acceptance_revision(controller):
    c = configure(controller, Reasoner())
    s = create(c)
    s = c.start(s["session_id"], s["revision"])
    s = c.answer(s["session_id"], AnswerRequest(
        expected_revision=s["revision"], client_message_id="audit-negative-answer-1",
        answer="Every installation remains bespoke and no components have transferred to another customer.",
    ))
    assert s["status"] == "active", s["error"]
    assert s["transitions"], "Fixture must actually change a target disposition"
    history = c.store.history(s["session_id"])
    for transition in s["transitions"]:
        first_saved = next(snapshot for snapshot in history if transition in snapshot["transitions"])
        assert transition["revision"] == first_saved["revision"]


def test_allowed_retrieval_actions_respect_existing_profile_scopes(controller):
    reasoner = Reasoner()
    c = configure(controller, reasoner)
    state = c.create(CreateSession(
        application=APPLICATION, profile_id="generic_accelerator_demo", clock_mode="untimed",
    ), defer_prepare=True)
    engine = InvestigationEngine(c, reasoner)
    engine.begin(state, "initialize")
    allowed = engine.allowed(state)
    assert "retrieve_program" not in allowed
    assert {"retrieve_domain", "retrieve_venture"} <= set(allowed)


def test_multiple_retrieval_actions_share_saved_per_turn_guidance_budget(controller):
    reasoner = Reasoner()
    c = configure(controller, reasoner)
    state = c.create(CreateSession(application=APPLICATION, clock_mode="untimed"), defer_prepare=True)
    engine = InvestigationEngine(c, reasoner)
    engine.begin(state, "initialize")
    assert state["policy_snapshot"]["max_guidance_queries_per_turn"] == 1
    assert state["investigation"]["limits"]["retrieval"] == 2
    state["investigation"]["action"] = {
        "action": "retrieve_domain", "query": "Industrial repeatable onboarding", "rationale": "Need context",
        "expected_information": "Public context", "target_ids": [], "condition_ids": [],
    }
    engine.execute(state)
    allowed = engine.allowed(state)
    assert "retrieve_domain" not in allowed
    assert "retrieve_program" not in allowed
    assert "retrieve_venture" in allowed


def test_initial_context_contract_requires_public_baseline_but_later_cycles_do_not(controller):
    reasoner = Reasoner()
    c = configure(controller, reasoner)
    c.config.runtime['investigation_require_initial_context'] = True
    s = c.create(CreateSession(application=APPLICATION, clock_mode='untimed'), defer_prepare=True)
    engine = InvestigationEngine(c, reasoner)
    engine.begin(s, 'initialize')
    assert set(engine.allowed(s)) <= {'research', 'retrieve_program', 'retrieve_domain'}
    s['investigation']['budget']['research'] = 1
    assert set(engine.allowed(s)) <= {'retrieve_program', 'retrieve_domain'}
    s['investigation']['budget']['retrieval'] = 1
    s['investigation']['context_pending'] = True
    assert 'refine' in engine.allowed(s)
    assert 'ask' not in engine.allowed(s)
    s['investigation']['context_pending'] = False
    assert 'ask' in engine.allowed(s)
    s['started_at'] = c.clock().isoformat()
    s['investigation']['budget']['research'] = s['investigation']['budget']['retrieval'] = 0
    assert 'ask' in engine.allowed(s)


def test_refinement_consumes_only_new_context_and_advances_checkpoint(controller):
    reasoner = Reasoner()
    c = configure(controller, reasoner)
    s = create(c)
    s['lookups'] = [{'chunks': [{'chunk_id': f'old-{n}', 'text': 'Old context'}]} for n in range(70)]
    s['investigation']['context_lookup_start'] = len(s['lookups'])
    s['lookups'].append({'chunks': [{'chunk_id': 'new-context', 'text': 'New context'}]})
    seen = []
    def refine(state, passages):
        seen.extend(p['chunk_id'] for p in passages)
        return PlanBundle(patch=StatePatch(change_reason='New context reviewed'))
    reasoner.refine = refine
    engine = InvestigationEngine(c, reasoner)
    engine.next_proposal(s, 'refine')
    engine.propose(s)
    assert seen == ['new-context']
    engine.validate(s)
    engine.review(s)
    engine.validate_review(s)
    engine.accept(s)
    assert s['investigation']['context_lookup_start'] == 71
    assert len(s['lookups']) == 71  # Historical evidence remains available.
