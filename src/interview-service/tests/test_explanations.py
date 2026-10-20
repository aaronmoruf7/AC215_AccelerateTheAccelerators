from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from interviewer.api import create_app
from interviewer.explanations import build_explanation
from interviewer.models import AnswerRequest, CreateSession
from interviewer.state import select_candidate

APPLICATION = "We build industrial quotation software for machine shops. Calendar deployment fell from six weeks with two staff to two weeks with six staff."
POSITIVE = "We reused the same connector on three comparable projects. Logged work fell from 80 hours to 20 hours."
NEGATIVE = "Every installation remains bespoke and no components have transferred to another customer."
UNKNOWN = "We do not know the effort and cannot supply a concrete reuse example."


def start(controller):
    state = controller.create(CreateSession(application=APPLICATION))
    return controller.start(state['session_id'], state['revision'])


def answer(controller, state, text, client_message_id="explanation-answer-1"):
    return controller.answer(state['session_id'], AnswerRequest(
        expected_revision=state['revision'], answer=text, client_message_id=client_message_id,
    ))


def test_question_explanation_links_contract_hypotheses_quotes_and_actual_selector(controller):
    state = start(controller)
    sid, question = state['session_id'], state['pending_question']
    before = deepcopy(controller.store.get(sid))
    history = deepcopy(controller.store.history(sid))
    result = controller.explain(sid, 'question', question['question_id'])
    assert result['as_of_revision'] < state['revision']  # Prepared selection precedes Start.
    assert result['question']['text'] == question['text']
    assert result['targets'][0]['target_id'] == question['inquiry_target_id']
    assert result['hypotheses'] and result['requirements']
    assert not result['claims']  # Unknown initial targets have no linked supporting evidence yet.
    assert result['input_context'][0]['quote'] == APPLICATION
    decision = result['decision']
    snapshot = next(s for s in history if s['revision'] == result['as_of_revision'])
    actual = select_candidate(decision['candidates'], snapshot, decision['remaining_seconds'])
    assert decision['selected']['candidate_id'] == actual['candidate_id']
    ranked = decision['selection_policy']['candidates']
    assert next(c for c in ranked if c['selected'])['feasible_rank'] == 1
    all_chunks = {c['chunk_id'] for lookup in snapshot['lookups'] for c in lookup.get('chunks', [])}
    assert {c['chunk_id'] for c in result['context']} <= all_chunks
    assert controller.store.get(sid) == before
    assert controller.store.history(sid) == history
    assert controller.clock() == controller.clock.value


@pytest.mark.parametrize('text,disposition,status', [
    (POSITIVE, 'closed_for_now', 'supported'),
    (NEGATIVE, 'closed_for_now', 'challenged'),
    (UNKNOWN, 'parked', 'unknown'),
])
def test_answer_explains_information_adequacy_separately_from_favorable_evidence(controller, text, disposition, status):
    state = start(controller)
    target_id = state['pending_question']['inquiry_target_id']
    state = answer(controller, state, text)
    result = controller.explain(state['session_id'], 'answer', state['assessment']['turn_id'])
    target = next(t for t in result['targets'] if t['target_id'] == target_id)
    assert target['disposition'] == disposition
    assert result['previous_targets'][0]['disposition'] == 'active'
    condition = next(c for c in result['conditions'] if c['canonical_key'] == 'repeatable_delivery')
    assert condition['status'] == status
    assert any(c['quote'] == text for c in result['claims'])
    assert all(r['before_coverage'] is not None for r in result['requirements'])
    assert result['question']['contract_version'] == target['resolution_contract']['contract_version']
    if disposition == 'parked':
        assert any(r['coverage'] == 'unavailable' for r in result['requirements'])
    axes = next(row for row in result['target_axes'] if row['target_id'] == target_id)
    assert axes['interview_attention']['disposition'] == disposition
    assert next(c for c in axes['business_finding']['conditions'] if c['canonical_key'] == 'repeatable_delivery')['status'] == status
    if disposition == 'parked':
        assert axes['evidence']['unresolved_requirements']
        assert any(r['coverage'] == 'unavailable' for r in axes['evidence']['unresolved_requirements'])
        assert axes['evidence']['remaining_gaps'] == target['remaining_gaps']
        assert 'attention moved on' in axes['interview_attention']['label']
        assert 'Unknown is not adverse' in axes['business_finding']['qualification']
    assert any('does not mean a favorable result' in limit for limit in result['limits'])


def test_historical_explanations_do_not_change_after_a_correction(controller):
    state = start(controller)
    sid, question_id = state['session_id'], state['pending_question']['question_id']
    state = answer(controller, state, POSITIVE)
    turn_id = state['assessment']['turn_id']
    before_question = controller.explain(sid, 'question', question_id)
    before_answer = controller.explain(sid, 'answer', turn_id)
    correction = 'Correction: the connector was rebuilt for each customer, not reused.'
    state = answer(controller, state, correction, 'explanation-correction-2')
    for kind, record_id, original in [('question', question_id, before_question), ('answer', turn_id, before_answer)]:
        later = controller.explain(sid, kind, record_id)
        assert later.pop('current_revision') > original.pop('current_revision')
        assert later == original
        assert all(c['quote'] != correction for c in later['claims'])
    target_id = before_answer['targets'][0]['target_id']
    current = controller.explain(sid, 'target', target_id)
    assert current['targets'][0]['disposition'] == 'active'
    assert any(c['quote'] == correction for c in current['claims'])
    assert any(t['from'] == 'closed_for_now' and t['to'] == 'active' for t in current['transitions'])


def test_legacy_questions_resolve_using_archived_pending_candidate(controller):
    state = start(controller)
    qid = state['pending_question']['question_id']
    state = answer(controller, state, POSITIVE)
    history = deepcopy(controller.store.history(state['session_id']))
    for snapshot in [*history, state]:
        for entry in snapshot['transcript']:
            entry.pop('decision_id', None)
            entry.pop('candidate_id', None)
        if snapshot.get('pending_question'):
            snapshot['pending_question'].pop('decision_id', None)
    result = build_explanation(history, state, 'question', qid)
    assert result['question']['question_id'] == qid
    assert result['decision']['selected']['candidate_id']


def test_finish_explains_budget_and_preserves_unresolved_targets(controller):
    state = start(controller)
    controller.clock.advance(601)
    state = answer(controller, state, UNKNOWN)
    assert state['status'] == 'finished'
    result = controller.explain(state['session_id'], 'finish')
    assert result['stop_reason'] == 'elapsed_target'
    assert result['decision'] is None  # Not misattributed to the previous question's selection.
    assert 'does not make an answer adequate' in result['summary']
    assert any(t['disposition'] != 'closed_for_now' for t in result['targets'])


def test_explanation_endpoint_rejects_cross_session_ids_and_invalid_kind(controller):
    first, second = start(controller), start(controller)
    with TestClient(create_app(controller, include_ui=False)) as client:
        path = f"/api/sessions/{first['session_id']}/explanations"
        response = client.get(path, params={'kind': 'question', 'record_id': first['pending_question']['question_id']})
        assert response.status_code == 200
        assert response.json()['basis'] == 'recorded_state'
        assert client.get(path, params={'kind': 'question', 'record_id': second['pending_question']['question_id']}).status_code == 422
        assert client.get(path, params={'kind': 'answer'}).status_code == 422
        assert client.get(path, params={'kind': 'finish'}).status_code == 422
        assert client.get(path, params={'kind': 'raw_thoughts'}).status_code == 422
        assert client.get('/api/sessions/missing/explanations').status_code == 404


def test_missing_original_revisions_do_not_use_later_evidence(controller):
    state = start(controller)
    question_id = state['pending_question']['question_id']
    state = answer(controller, state, POSITIVE)
    sid, turn_id = state['session_id'], state['assessment']['turn_id']
    history = controller.store.history(sid)
    for kind, record in [('question', question_id), ('answer', turn_id)]:
        with pytest.raises(ValueError, match='original.*revision is unavailable'):
            build_explanation([history[-1]], state, kind, record)
    # Legacy assessments have no revision map; complete history is required.
    state.pop('assessment_revisions')
    with pytest.raises(ValueError, match='incomplete legacy history'):
        build_explanation([history[-1]], state, 'answer', turn_id)


def test_followup_keeps_preceding_answer_separate_from_new_target_evidence(controller):
    state = start(controller)
    old_target = state['pending_question']['inquiry_target_id']
    state = answer(controller, state, NEGATIVE)
    result = controller.explain(state['session_id'], 'question', state['pending_question']['question_id'])
    assert result['targets'][0]['target_id'] != old_target
    previous = result['preceding_answer']
    assert previous['answer']['text'] == NEGATIVE
    assert previous['targets'][0]['target_id'] == old_target
    assert previous['targets'][0]['disposition'] == 'closed_for_now'
    assert previous['assessment']['turn_id'] == state['assessment']['turn_id']


def test_future_selector_is_not_explained_using_current_algorithm(controller):
    state = start(controller)
    sid, qid = state['session_id'], state['pending_question']['question_id']
    history = controller.store.history(sid)
    for snapshot in [*history, state]:
        for decision in snapshot['decisions']:
            decision['selector'] = 'future_team_selector_v2'
    result = build_explanation(history, state, 'question', qid)
    assert result['decision']['selection_policy']['selector'] == 'future_team_selector_v2'
    assert 'ordering' not in result['decision']['selection_policy']
