"""Explicit paid Gemini investigation demo; each stage persists in the supplied DB.

No credentials are printed. Output artifacts never overwrite. A saved ID can be
resumed after an interruption; omit --answer to inspect the real question
before supplying an answer, and use --finish to capture the qualitative outcome.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from interviewer.bootstrap import build_controller
from interviewer.models import AnswerRequest, CreateSession

APPLICATION = (
    "Synthetic demo venture: We build quotation software for small CNC machine shops. "
    "An estimator currently copies RFQ spreadsheet rows into a quote template and looks up earlier parts manually. "
    "Our prototype imports the rows, matches previously quoted parts, and drafts a quote for human approval. "
    "We do not read CAD or automatically set final prices. We have worked with two pilot shops but have no paid contracts. "
    "Calendar deployment fell from six weeks with two staff to two weeks with six staff. "
    "We have not measured staff hours, customer time savings, or willingness to pay. "
    "We believe reuse could make future delivery cheaper, but have not separated staffing, scope, and software effects. "
    "We have not yet compared current quotation tools or established which workflow differences buyers value."
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--session-id')
    parser.add_argument('--answer')
    parser.add_argument('--finish', action='store_true')
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        raise SystemExit('Output already exists; choose a new artifact name. No paid calls made.')
    if not os.getenv('DATABASE_URL') or not os.getenv('GOOGLE_CLOUD_PROJECT'):
        raise SystemExit('Set DATABASE_URL and GOOGLE_CLOUD_PROJECT. No paid calls made.')
    c = build_controller(mode='live')
    if c.config.runtime.get('provider') != 'google_vertex' or c.config.runtime.get('orchestration') != 'investigation_v1':
        raise SystemExit('Set INTERVIEWER_LLM_PROVIDER=google_vertex and INTERVIEWER_ORCHESTRATION=investigation_v1.')
    original_call = c._call
    def traced(state, stage, provider, *call_args):
        print(json.dumps({'stage': stage, 'revision': state['revision'], 'status': 'calling'}), flush=True)
        value = original_call(state, stage, provider, *call_args)
        print(json.dumps({'stage': stage, 'status': 'returned', 'duration_seconds': state['model_calls'][-1]['duration_seconds']}), flush=True)
        return value
    c._call = traced
    if args.session_id:
        state = c.get(args.session_id)
    else:
        state = c.create(CreateSession(profile_id='yc_public_guidance', application=APPLICATION,
                                      sector='industrial software', stage='prototype with pilots', clock_mode='untimed'), defer_prepare=True)
        print(json.dumps({'session_id': state['session_id'], 'status': state['status']}), flush=True)
    if state['status'] in {'error', 'preparing', 'processing'}:
        state = c.retry(state['session_id'], state['revision'])
    if args.answer and state['status'] in {'ready', 'active'}:
        if state['status'] == 'ready':
            state = c.start(state['session_id'], state['revision'])
        state = c.answer(state['session_id'], AnswerRequest(expected_revision=state['revision'],
                          client_message_id='investigation-smoke-answer-001', answer=args.answer))
    if args.finish and state['status'] in {'ready', 'active'}:
        state = c.finish(state['session_id'], state['revision'])
    history = c.store.history(state['session_id'])
    calls = len(state['model_calls'])
    for snap in history:
        c.graph(state['session_id'], revision=snap['revision'])
        c.evolution(state['session_id'], revision=snap['revision'])
    assert len(c.get(state['session_id'])['model_calls']) == calls
    inv = state['investigation']
    checks = {
        'no_error': state['status'] in {'ready', 'active', 'finished'},
        'live_gemini_reasoning': any(x.get('provider') == 'google_vertex' and x.get('status') == 'succeeded' for x in state['model_calls']),
        'grounded_research': any(r.get('grounding_status') == 'grounded' and r.get('passages') for r in inv['research']),
        'rag_retrieval': any(x['route'].startswith('retrieve_') and x.get('chunks') for x in state['lookups']),
        'accepted_graph_refinement': any(e['kind'] == 'accepted' and e['data'].get('kind') == 'refine' for e in inv['events']),
        'evidence_review': any(e['kind'] == 'review' and e['data'].get('verdict') == 'accept' for e in inv['events']),
        'llm_selected_question': any(d['selector'] == 'gemini_strategy_v1' and d.get('selected') for d in state['decisions']),
        'reviewed_answer': any(e['kind'] == 'accepted' and e['data'].get('kind') == 'update' for e in inv['events']),
        'all_saved_graph_revisions_readable': True,
        'saved_reads_make_no_model_calls': True,
    }
    artifact = {'session_id': state['session_id'], 'status': state['status'], 'revision': state['revision'],
                'checks': checks, 'complete_demo_passed': all(checks.values()), 'session': state,
                'history_revisions_checked': len(history),
                'qualification': 'Execution and recorded judgment audit only; not a general semantic-quality benchmark. Grounded web segments are generated synthesis, not downloaded page quotations.'}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x') as handle:
        json.dump(artifact, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
    print(json.dumps({k: artifact[k] for k in ('session_id', 'status', 'revision', 'checks')}), flush=True)
    if state.get('error'):
        print(state['error'], flush=True)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
