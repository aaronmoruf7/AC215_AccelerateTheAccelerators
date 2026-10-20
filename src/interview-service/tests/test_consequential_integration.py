"""Review-gate regressions: fake judgments exercise controls, not model accuracy."""

from copy import deepcopy

import pytest
from test_investigation import Reasoner, configure, create, scripted_checks

from interviewer.investigation_models import EvidenceReview
from interviewer.models import AnswerRequest
from interviewer.requirement_evidence import (
    RequirementEvidenceAssessment,
    build_requirement_evidence_request,
)


class EvidenceFirstReasoner(Reasoner):
    """Explicit test judgments exercise persistence/gating, not semantic quality."""

    def assess_requirements(self, state, proposal):
        self.calls.append('assess_requirements')
        request = build_requirement_evidence_request(state, proposal)
        return RequirementEvidenceAssessment(requirements=[{
            'requirement_id': row['requirement_id'], 'sufficiency': 'unavailable',
            'evidence_ids': [], 'required_observation': row['information_need'],
            'observed_evidence': 'Scripted test: the requested observation is absent.',
            'remaining_gap': 'The requested observation remains unavailable.',
        } for row in request['requirements']])


def test_assessment_saved_before_review_outage_and_reused_on_retry(controller):
    provider = EvidenceFirstReasoner()
    provider.fail_review_once = True
    c = configure(controller, provider)
    c.config.runtime['investigation_requirement_assessment'] = True
    s = create(c)
    assert s['status'] == 'error', s['error']
    assert s['recovery_stage'] == 'investigate_review'
    assert provider.calls == ['initialize', 'assess_requirements', 'review']
    pending = s['investigation']['pending']
    assert pending['requirement_assessment']['requirements']
    assert any(x['recovery_stage'] == 'investigate_assessment_validate'
               for x in c.store.history(s['session_id']))
    s = c.retry(s['session_id'], s['revision'])
    assert s['status'] == 'ready', s['error']
    assert provider.calls.count('initialize') == provider.calls.count('assess_requirements') == 1


def test_source_only_assessment_blocks_broader_review_approval(controller):
    provider = EvidenceFirstReasoner()
    c = configure(controller, provider)
    c.config.runtime['investigation_requirement_assessment'] = True
    s = create(c)
    assert s['status'] == 'ready', s['error']
    accepted = deepcopy(s['venture'])
    s = c.start(s['session_id'], s['revision'])
    s = c.answer(s['session_id'], AnswerRequest(
        expected_revision=s['revision'], client_message_id='evidence-first-block-001',
        answer='Every installation remains bespoke and no components have transferred to another customer.',
    ))
    assert s['status'] == 'error'
    assert s['venture'] == accepted
    pending = s['investigation']['pending']
    assert pending['raw_review']['verdict'] == 'accept'
    assert pending['review']['verdict'] == 'revise'
    assert any('evidence-first assessment unavailable' in x['issue'] for x in pending['review']['issues'])
    assert provider.calls.count('update') == 3
    # Same exact observations + contract do not buy a new opinion after repair,
    # including when canonical IDs are regenerated for the proposed new claims.
    assert provider.calls.count('assess_requirements') == 2
    assert any(e['data'].get('reused_from_event_id') for e in s['investigation']['events']
               if e['kind'] == 'requirement_assessment')


def test_invalid_assessment_retries_only_assessor_with_a_bound(controller):
    class IncompleteAssessor(EvidenceFirstReasoner):
        def assess_requirements(self, state, proposal):
            self.calls.append('assess_requirements')
            return RequirementEvidenceAssessment(requirements=[])

    provider = IncompleteAssessor()
    c = configure(controller, provider)
    c.config.runtime['investigation_requirement_assessment'] = True
    s = create(c)
    assert s['status'] == 'error'
    assert s['recovery_stage'] == 'investigate_blocked'
    assert provider.calls == ['initialize'] + ['assess_requirements'] * 3
    assert not s['venture']['claims']
    c.retry(s['session_id'], s['revision'])
    assert len(provider.calls) == 4


def test_saved_runtime_without_assessment_flag_retains_single_review_path(controller):
    provider = Reasoner()
    c = configure(controller, provider)
    c.config.runtime.pop('investigation_requirement_assessment')
    s = create(c)
    assert s['status'] == 'ready', s['error']
    assert s['investigation']['requirement_assessment'] is False
    assert provider.calls == ['initialize', 'review', 'strategy', 'review']


def test_incomplete_review_blocks_without_repeating_the_graph_proposal(controller):
    class EmptyReview(Reasoner):
        def review(self, state, proposal):
            self.calls.append('review')
            return EvidenceReview(verdict='accept', summary='No explicit checks were supplied.')

    provider = EmptyReview()
    s = create(configure(controller, provider))
    assert s['status'] == 'error'
    assert s['recovery_stage'] == 'investigate_blocked'
    assert s['investigation']['pending']['review_obligations']
    assert s['venture']['claims'] == []
    assert provider.calls.count('initialize') == 1
    assert provider.calls.count('review') == 3
    before = len(provider.calls)
    controller.retry(s['session_id'], s['revision'])
    assert len(provider.calls) == before


@pytest.mark.parametrize('omit_another_check', [False, True])
def test_negative_check_overrides_aggregate_acceptance_and_is_preserved(controller, omit_another_check):
    class Skeptic(Reasoner):
        def review(self, state, proposal):
            self.calls.append('review')
            checks = scripted_checks(proposal)
            checks[0].update(verdict='uncertain', explanation='This assertion is unresolved.',
                             remaining_gap='Retain uncertainty in the proposed graph.')
            if omit_another_check:
                checks.pop()
            return EvidenceReview(verdict='accept', summary='Incorrect aggregate verdict.', checks=checks)

    provider = Skeptic()
    s = create(configure(controller, provider))
    assert s['status'] == 'error'
    assert s['venture']['claims'] == []
    assert provider.calls.count('initialize') == 3
    pending = s['investigation']['pending']
    assert pending['raw_review']['verdict'] == 'accept'
    assert pending['review']['verdict'] == 'revise'
    assert any(e['data'].get('checks') and e['data']['verdict'] == 'revise'
               for e in s['investigation']['events'] if e['kind'] == 'review')
    assert not any(e['data'].get('reviewer') == 'consequential_validator'
                   for e in s['investigation']['events'] if e['kind'] == 'review')


def test_review_can_cite_server_generated_business_obligation_identity(controller):
    class BusinessReview(Reasoner):
        def review(self, state, proposal):
            result = super().review(state, proposal)
            business = next((o for o in proposal.get('review_obligations', []) if o['kind'] == 'business'), None)
            if business:
                from interviewer.investigation_models import ReviewSupport
                result.supports.append(ReviewSupport(record_id=business['record_id'], evidence_ids=[],
                                                      explanation='This field remains unknown.'))
            return result

    s = create(configure(controller, BusinessReview()))
    assert s['status'] == 'ready', s['error']
    assert any(o['kind'] == 'business' for e in s['investigation']['events']
               if e['kind'] == 'review' for o in e['data'].get('obligations', []))


def test_partial_evidence_check_cannot_close_requirement_or_mutate_accepted_graph(controller):
    class InsufficientUpdate(Reasoner):
        def review(self, state, proposal):
            result = super().review(state, proposal)
            if proposal['kind'] == 'update':
                captured = next(o for o in proposal['review_obligations']
                                if o.get('asserted_coverage') == 'captured')
                check = next(c for c in result.checks if c.obligation_id == captured['obligation_id'])
                check.evidence_sufficiency = 'partial'
                check.remaining_gap = 'Evidence does not cover the full requirement.'
            return result

    provider = InsufficientUpdate()
    c = configure(controller, provider)
    s = create(c)
    accepted = deepcopy(s['venture'])
    s = c.start(s['session_id'], s['revision'])
    s = c.answer(s['session_id'], AnswerRequest(
        expected_revision=s['revision'], client_message_id='consequential-partial-001',
        answer='Every installation remains bespoke and no components have transferred to another customer.',
    ))
    assert s['status'] == 'error'
    assert s['venture'] == accepted
    assert sum(t['role'] == 'founder' for t in s['transcript']) == 1
    assert s['investigation']['pending']['review']['verdict'] == 'revise'
    assert any('sufficiency partial' in i['issue'] for i in s['investigation']['pending']['review']['issues'])


def test_legacy_snapshot_does_not_acquire_new_review_obligations(controller):
    class OldReview(Reasoner):
        def review(self, state, proposal):
            self.calls.append('review')
            assert 'review_obligations' not in proposal
            return EvidenceReview(verdict='accept', summary='Original review contract.')

    c = configure(controller, OldReview())
    c.config.runtime.pop('investigation_review_contract', None)
    s = create(c)
    assert s['status'] == 'ready', s['error']
    assert s['investigation']['review_contract'] == 'legacy'
    assert 'review_obligations' not in (s['investigation'].get('pending') or {})
