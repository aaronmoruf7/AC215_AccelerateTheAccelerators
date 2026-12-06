"""Offline orchestration checks. Scripted opinions test controls, not LLM quality."""
from copy import deepcopy

import pytest

from interviewer.configuration import Configuration, Runtime
from interviewer.demo_provider import DemoProvider
from interviewer.investigation_models import EvidenceReview, StrategyDecision
from interviewer.models import AnswerRequest, CreateSession, PlanBundle, StatePatch
from interviewer.ports import ProviderError

APPLICATION = "We build industrial quotation software for machine shops. Calendar deployment fell from six weeks with two staff to two weeks with six staff."


def scripted_checks(proposal):
    """Mechanical approvals for orchestration fixtures, never a semantic judge."""
    checks = []
    for obligation in proposal.get('review_obligations', []):
        row = obligation.get('after')
        row = row if isinstance(row, dict) else {}
        declared = set(row.get('linked_claim_ids', []))
        evidence = [c['claim_id'] for c in obligation.get('evidence', [])
                    if c.get('active') and (not declared or c['claim_id'] in declared)]
        coverage = obligation.get('asserted_coverage')
        checks.append({
            'obligation_id': obligation['obligation_id'], 'verdict': 'pass',
            'evidence_ids': evidence,
            'explanation': 'Scripted test control: explicitly examines this obligation.',
            'evidence_sufficiency': {'captured': 'sufficient', 'partial': 'partial',
                                     'unavailable': 'unavailable', 'not_applicable': 'not_applicable'}.get(coverage, 'not_assessed'),
            'remaining_gap': '',
            'correction_resolution': 'retained_with_reason' if obligation.get('requires_dependency_resolution') else 'not_applicable',
        })
    return checks


class Reasoner(DemoProvider):
    def __init__(self):
        super().__init__({})
        self.calls = []
        self.fail_review_once = False
        self.reject_once = False
        self.reject_always = False
        self.research_first = False
        self.bad_reference_once = False

    def initialize(self, s):
        self.calls.append('initialize')
        return super().initialize(s)

    def update(self, s, event):
        self.calls.append('update')
        return super().update(s, event)

    def strategy(self, s):
        self.calls.append('strategy')
        inv = s['investigation']
        if self.research_first and not inv['budget']['research']:
            return StrategyDecision(action='research', rationale='Need sector context', query='industrial quotation workflow', expected_information='Public baseline workflows')
        if inv['context_pending']:
            return StrategyDecision(action='refine', rationale='Check applicability of new sources')
        p = super().plan(s, []).candidates[0]
        if self.bad_reference_once:
            self.bad_reference_once = False
            p.condition_ids = ['missing-condition']
        return StrategyDecision(action=p.action, rationale='Chosen by test reasoner', target_ids=[p.inquiry_target_id], candidate=p)

    def refine(self, s, passages):
        self.calls.append('refine')
        assert passages
        # No new company claim can be established by the public result.
        return PlanBundle(patch=StatePatch(change_reason='Retrieved context reviewed; company evidence unchanged'))

    def review(self, s, proposal):
        self.calls.append('review')
        if self.fail_review_once:
            self.fail_review_once = False
            raise ProviderError('Test review outage')
        if self.reject_once or self.reject_always:
            self.reject_once = False
            return EvidenceReview(verdict='revise', summary='Causal attribution too strong', issues=[{'record_id': None, 'issue': 'Calendar time alone does not identify cause', 'required_change': 'Leave mechanism provisional'}], checks=scripted_checks(proposal))
        return EvidenceReview(verdict='accept', summary='Fixture review accepts', supports=[], checks=scripted_checks(proposal))


def configure(controller, reasoner):
    controller.mode = 'live'
    controller.config.runtime.update(provider='google_vertex', orchestration='investigation_v1', google_project_id='test', investigation_require_initial_context=False, investigation_requirement_assessment=False)
    controller.config.policy['allow_autonomous_web_research'] = True
    controller.provider_factory = lambda *a: reasoner
    return controller


def create(c):
    return c.create(CreateSession(application=APPLICATION, sector='industrial software', clock_mode='untimed'))


def test_complete_reviewed_loop_preserves_legacy_contracts(controller):
    p = Reasoner()
    c = configure(controller, p)
    s = create(c)
    assert s['status'] == 'ready', s['error']
    assert s['decisions'][-1]['selector'] == 'gemini_strategy_v1'
    assert p.calls == ['initialize', 'review', 'strategy', 'review']
    s = c.start(s['session_id'], s['revision'])
    s = c.answer(s['session_id'], AnswerRequest(expected_revision=s['revision'], client_message_id='investigation-message-001', answer='Every installation remains bespoke and no components have transferred to another customer.'))
    assert s['status'] == 'active', s['error']
    assert p.calls[4:] == ['update', 'review', 'strategy', 'review']
    assert s['investigation']['cycle'] == 1
    calls = len(p.calls)
    for snap in c.store.history(s['session_id']):
        c.graph(s['session_id'], revision=snap['revision'])
        c.evolution(s['session_id'], revision=snap['revision'])
    assert len(p.calls) == calls
    done = c.finish(s['session_id'], s['revision'])
    assert done['evaluations']['post_interview']
    assert len(p.calls) == calls


def test_review_outage_keeps_proposal_quarantined_and_retry_reuses_it(controller):
    p = Reasoner()
    p.fail_review_once = True
    c = configure(controller, p)
    s = create(c)
    assert s['status'] == 'error'
    assert s['venture']['claims'] == []
    assert s['plan']['targets'] == []
    pending = deepcopy(s['investigation']['pending']['preview'])
    assert pending['venture']['claims']
    assert s['recovery_stage'] == 'investigate_review'
    s = c.retry(s['session_id'], s['revision'])
    assert s['status'] == 'ready', s['error']
    assert p.calls.count('initialize') == 1
    assert s['venture'] == pending['venture']


def test_rejected_interpretation_saved_and_repaired_boundedly(controller):
    p = Reasoner()
    p.reject_once = True
    c = configure(controller, p)
    s = create(c)
    assert s['status'] == 'ready', s['error']
    assert p.calls.count('initialize') == 2
    reviews = [e for e in s['investigation']['events'] if e['kind'] == 'review']
    assert reviews[0]['data']['verdict'] == 'revise'
    assert s['model_calls'][0]['proposal_status'] == 'rejected'
    for snap in c.store.history(s['session_id']):
        if snap['investigation']['phase'] in {'repair', 'review', 'propose'} and not any(e['kind'] == 'accepted' for e in snap['investigation']['events']):
            assert not snap['venture']['claims']


def test_repair_budget_cannot_be_reset_by_retry(controller):
    p = Reasoner()
    p.reject_always = True
    c = configure(controller, p)
    s = create(c)
    assert s['status'] == 'error'
    assert s['recovery_stage'] == 'investigate_blocked'
    assert p.calls.count('initialize') == 3
    calls = len(p.calls)
    s = c.retry(s['session_id'], s['revision'])
    assert s['status'] == 'error'
    assert len(p.calls) == calls
    assert not s['venture']['claims']


def test_unknown_question_reference_repaired_before_reviewer(controller):
    p = Reasoner()
    p.bad_reference_once = True
    s = create(configure(controller, p))
    assert s['status'] == 'ready', s['error']
    assert p.calls == ['initialize', 'review', 'strategy', 'strategy', 'review']
    assert any(e['data'].get('reviewer') == 'structural_validator' for e in s['investigation']['events'])


def test_call_budget_is_durable(controller):
    p = Reasoner()
    c = configure(controller, p)
    c.config.runtime['investigation_max_calls'] = 2
    s = create(c)
    assert s['status'] == 'error'
    assert s['venture']['claims']
    before = len(p.calls)
    s = c.retry(s['session_id'], s['revision'])
    assert len(p.calls) == before
    assert s['investigation']['budget']['calls'] == 2


def test_real_research_result_is_session_scoped_and_refined(monkeypatch, controller):
    from interviewer import web_research
    p = Reasoner()
    p.research_first = True
    class Research:
        calls = 0
        def __init__(self, runtime):
            self.last_call = {'operation': 'research', 'provider': 'fake_search'}
        def research(self, s, request):
            Research.calls += 1
            return {'research_id': 'research_test', 'session_id': s['session_id'], 'query': request['query'], 'retrieved_at': '2026-10-19T12:00:00Z',
                    'summary': 'General workflow description', 'response_parts': [{'part_index': 0, 'text': 'A public workflow description'}], 'sources': [{'source_id': 'web_test', 'url': 'https://example.org/context', 'title': 'Example', 'grounding_chunk_index': 0}],
                    'findings': [{'text': 'A public workflow description', 'source_ids': ['web_test'], 'segment': {'part_index': 0, 'start_index': 0, 'end_index': 29, 'text': 'A public workflow description'}, 'grounding_chunk_indices': [0]}],
                    'search_queries': [request['query']], 'search_entry_point_html': '', 'grounding_status': 'grounded', 'limitations': []}
    monkeypatch.setattr(web_research, 'GoogleWebResearch', Research)
    c = configure(controller, p)
    c.researcher_factory = lambda runtime: Research(runtime)
    s = create(c)
    assert s['status'] == 'ready', s['error']
    assert Research.calls == 1
    assert 'refine' in p.calls
    assert s['investigation']['budget']['research'] == 1
    assert s['investigation']['budget']['refinements'] == 1
    assert s['investigation']['research'][0]['passages']
    assert all(x.get('session_id') == s['session_id'] for x in s['lookups'][-1]['chunks'])
    assert not any('public workflow' in x['statement'] for x in s['venture']['claims'])


def test_new_engine_configuration_explicit_and_pinned(monkeypatch):
    monkeypatch.setenv('INTERVIEWER_LLM_PROVIDER', 'google_vertex')
    monkeypatch.setenv('INTERVIEWER_ORCHESTRATION', 'investigation_v1')
    c = Configuration()
    assert c.runtime['orchestration'] == 'investigation_v1'
    assert c.policy['allow_autonomous_web_research']
    snap = c.snapshots('yc_public_guidance')
    c.runtime['orchestration'] = 'legacy'
    assert snap['runtime_snapshot']['orchestration'] == 'investigation_v1'
    with pytest.raises(ValueError, match='requires google_vertex'):
        Runtime.model_validate({**c.runtime, 'provider': 'openai', 'orchestration': 'investigation_v1'})
