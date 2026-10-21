"""Investigation views expose saved records without inference or mutation."""

import json
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from interviewer.api import create_app
from interviewer.evolution import build_evolution
from interviewer.explanations import build_explanation, target_axes
from interviewer.models import CreateSession


@pytest.fixture
def investigation_history(controller):
    ready = controller.create(CreateSession(
        application="Synthetic industrial quotation software for machine shops, with two unpaid pilots.",
        sector="industrial software", clock_mode="untimed",
    ))
    started = controller.start(ready["session_id"], ready["revision"])
    history = controller.store.history(started["session_id"])
    current = deepcopy(started)
    current["investigation"] = {
        "version": "investigation_v1", "cycle": 1, "phase": "strategy",
        "events": [], "research": [], "pending": None, "review_feedback": None,
        "budget": {"max_research_calls": 2, "research_calls": 0},
    }

    def save_event(kind, data, phase):
        current["revision"] += 1
        current["status"] = "processing"
        current["investigation"]["phase"] = phase
        current["investigation"]["events"].append({
            "event_id": f"event_{kind}", "kind": kind, "cycle": 1,
            "revision": current["revision"], "timestamp": "2026-10-19T12:00:00+00:00",
            "data": data,
        })
        history.append(deepcopy(current))
        return current["revision"]

    strategy_revision = save_event("strategy", {
        "action": "research", "rationale": "Clarify an unfamiliar implementation constraint.",
        "query": "machine shop quotation deployment practices", "target_ids": [],
        "expected_information": "Public context about deployment work; not proof about this applicant.",
    }, "research_pending")
    research = {
        "research_id": "research_fixture", "query": "machine shop quotation deployment practices",
        "retrieved_at": "2026-10-19T12:01:00+00:00", "summary": "LATER_RESEARCH_MARKER",
        "sources": [{"source_id": "public_1", "url": "https://example.org/context", "title": "Public context"}],
        "findings": [{"text": "A public implementation consideration", "source_ids": ["public_1"]}],
        "search_queries": ["machine shop quotation deployment practices"],
        "search_entry_point_html": '<div><a href="https://www.google.com/search?q=quotation">Saved search</a></div>',
        "grounding_status": "grounded", "limitations": ["Not applicant verification"],
    }
    current["investigation"]["research"].append(research)
    current["investigation"]["budget"]["research_calls"] = 1
    research_revision = save_event("research", {"research_id": research["research_id"]}, "proposal_pending")
    feedback = {"verdict": "revise", "summary": "Do not promote public context into company evidence.",
                "issues": [{"record_id": started["plan"]["targets"][0]["target_id"],
                            "issue": "Attribution needs clarification", "required_change": "Keep public context separate."}],
                "supports": []}
    current["investigation"]["review_feedback"] = feedback
    review_revision = save_event("review", feedback, "revision_pending")
    current["revision"] += 1
    current["status"] = "error"
    current["error"] = "Synthetic next-stage interruption"
    current["investigation"]["pending"] = {"action": "revise", "proposal_id": "proposal_fixture"}
    history.append(deepcopy(current))
    return controller, history, current, {
        "started": started["revision"], "strategy": strategy_revision,
        "research": research_revision, "review": review_revision,
    }


def test_investigation_snapshot_never_uses_later_research_or_feedback(investigation_history):
    _, history, current, revisions = investigation_history
    old = build_evolution(history, current, revision=revisions["strategy"])
    assert old["investigation"]["as_of_revision"] == revisions["strategy"]
    assert old["investigation"]["basis"] == "recorded_state"
    assert old["investigation"]["research"] == []
    assert old["investigation"]["review_feedback"] is None
    assert [event["kind"] for event in old["investigation"]["events"]] == ["strategy"]
    assert "LATER_RESEARCH_MARKER" not in json.dumps(old)
    assert "Attribution needs clarification" not in json.dumps(old)
    assert old["current_revision"] == current["revision"]


def test_pending_and_error_keep_research_review_visible_without_new_question(investigation_history):
    _, history, current, revisions = investigation_history
    for revision in (revisions["review"], current["revision"]):
        view = build_evolution(history, current, revision=revision)
        assert view["strategy"]["status"] in {"pending", "error"}
        assert view["strategy"]["selected"] is None
        assert view["strategy"]["candidates"] == []
        assert view["investigation"]["phase"] == "revision_pending"
        assert view["investigation"]["research"][0]["grounding_status"] == "grounded"
        assert view["investigation"]["review_feedback"]["verdict"] == "revise"
        assert view["investigation"]["events"][-1]["kind"] == "review"
    baseline = build_evolution(history, current, revision=revisions["started"])
    current_claims = [node for node in view["graph"]["nodes"] if node["kind"] == "claim"]
    baseline_claims = [node for node in baseline["graph"]["nodes"] if node["kind"] == "claim"]
    assert current_claims == baseline_claims


def test_saved_loop_events_are_replay_milestones_without_future_payload(investigation_history):
    _, history, current, revisions = investigation_history
    view = build_evolution(history, current)
    rows = {row["revision"]: row for row in view["timeline"]}
    for kind in ("strategy", "research", "review"):
        row = rows[revisions[kind]]
        assert row["stage"] == f"investigation_{kind}"
        assert row["milestone"] is True
        assert "data" not in row and "research" not in row
    assert rows[current["revision"]]["stage"] == "error"


def test_investigation_projection_is_detached_from_storage(investigation_history):
    _, history, current, _ = investigation_history
    before = deepcopy((history, current))
    view = build_evolution(history, current)
    view["investigation"]["events"][0]["data"]["query"] = "Changed by a client"
    view["investigation"]["research"][0]["sources"].clear()
    view["investigation"]["review_feedback"]["issues"].clear()
    assert (history, current) == before


def test_review_obligations_and_unknown_parked_axes_are_exact_history(investigation_history):
    _, history, current, revisions = investigation_history
    prior = build_evolution(history, current, revision=revisions['strategy'])
    target = current['plan']['targets'][0]
    target.update(disposition='parked', remaining_gaps=['A comparable delivery example is unavailable.'])
    requirement = target['resolution_contract']['information_requirements'][0]
    requirement['coverage'] = 'unavailable'
    for condition in current['venture']['conditions']:
        if condition['condition_id'] in target['condition_ids']:
            condition['status'] = 'unknown'
    obligation = {'obligation_id': 'obligation-fixture', 'kind': 'requirement_coverage',
                  'record_id': requirement['requirement_id'], 'field_path': 'coverage',
                  'before': 'unexplored', 'after': 'unavailable', 'review_question': 'Does this accurately retain the gap?',
                  'evidence': [], 'trigger_claim_ids': [], 'related_record_ids': [target['target_id']]}
    check = {'obligation_id': obligation['obligation_id'], 'verdict': 'pass', 'evidence_ids': [],
             'evidence_sufficiency': 'unavailable', 'remaining_gap': target['remaining_gaps'][0],
             'explanation': 'The change honestly records unavailable information; it does not supply evidence.',
             'correction_resolution': 'not_applicable'}
    current['investigation']['pending']['review_obligations'] = [obligation]
    current['investigation']['events'][-1]['data'].update(checks=[check], obligations=[obligation])
    before = deepcopy((history, current))
    projected = build_evolution(history, current)
    axes = next(row for row in projected['target_axes'] if row['target_id'] == target['target_id'])
    assert axes['interview_attention']['disposition'] == 'parked'
    assert axes['evidence']['unresolved_requirements'][0]['coverage'] == 'unavailable'
    assert axes['evidence']['remaining_gaps'] == target['remaining_gaps']
    assert all(row['status'] == 'unknown' for row in axes['business_finding']['conditions'])
    assert projected['investigation']['events'][-1]['data']['checks'] == [check]
    assert projected['investigation']['pending']['review_obligations'] == [obligation]
    assert build_evolution(history, current, revision=revisions['strategy']) == prior
    projected['investigation']['events'][-1]['data']['checks'][0]['remaining_gap'] = 'client edit'
    assert (history, current) == before


def test_target_axes_qualify_superseded_links_without_rewriting_coverage():
    target = {'target_id': 'target', 'condition_ids': ['condition'], 'coverage': 'addressed',
              'disposition': 'closed_for_now', 'resolution_contract': {'information_requirements': [
                  {'requirement_id': 'requirement', 'coverage': 'captured', 'linked_claim_ids': ['old']}]}}
    state = {'venture': {'claims': [{'claim_id': 'old'}, {'claim_id': 'correction', 'supersedes': ['old']}],
                        'conditions': [{'condition_id': 'condition', 'status': 'supported', 'claim_ids': ['old']}]}}
    axes = target_axes(target, state)
    assert axes['evidence']['requirements'][0]['coverage'] == 'captured'
    assert axes['evidence']['requirements'][0]['evidence_current'] is False
    assert axes['evidence']['unresolved_requirements'][0]['requirement_id'] == 'requirement'
    assert axes['business_finding']['conditions'][0]['status'] == 'supported'
    assert axes['business_finding']['conditions'][0]['evidence_current'] is False
    assert axes['interview_attention']['disposition'] == 'closed_for_now'


@pytest.mark.parametrize('status', ['validated', 'invalid'])
def test_source_requirement_assessment_is_distinct_historical_and_read_only(investigation_history, status):
    _, history, current, revisions = investigation_history
    target = current['plan']['targets'][0]
    requirement = target['resolution_contract']['information_requirements'][0]
    assessment = {'requirements': [{'requirement_id': requirement['requirement_id'],
                                   'sufficiency': 'unavailable', 'evidence_ids': [],
                                   'required_observation': 'One comparable reuse example.',
                                   'observed_evidence': 'No such example was supplied.',
                                   'remaining_gap': 'A concrete example remains unavailable.'}]}
    request = {'requirements': [requirement], 'evidence': [],
               'source_materials': {'application': {'source_id': 'application', 'text': 'SOURCE_ASSESSMENT_ONLY_MARKER'}}}
    event = {'event_id': 'source_assessment_fixture', 'kind': 'requirement_assessment',
             'cycle': 1, 'revision': current['revision'], 'timestamp': '2026-10-20T00:00:00Z',
             'data': {'assessment': assessment, 'request': request, 'status': status,
                      'validation_issues': [] if status == 'validated' else [{'issue': 'Missing required judgment'}]}}
    current['status'] = 'processing'
    current['investigation']['events'].append(event)
    current['investigation']['phase'] = 'review'
    saved = deepcopy((history, current))
    view = build_evolution(history, current)
    assert view['investigation']['events'][-1] == event
    timeline = next(row for row in view['timeline'] if row['revision'] == current['revision'])
    assert timeline['stage'] == 'investigation_requirement_assessment'
    assert timeline['milestone'] is True
    explained = build_explanation(history, current, 'target', target['target_id'])
    assert explained['requirement_assessments'] == [event]
    assert event not in explained['reviews']
    old = build_evolution(history, current, revision=revisions['research'])
    assert 'SOURCE_ASSESSMENT_ONLY_MARKER' not in json.dumps(old)
    assert (history, current) == saved


def test_model_selector_keeps_selection_without_inventing_deterministic_ranks(controller, monkeypatch):
    state = controller.create(CreateSession(application="Synthetic industrial quotation software with two unpaid machine-shop pilots."))
    decision = state["decisions"][-1]
    decision["selector"] = "gemini_strategy_v1"

    def no_ranking(*args, **kwargs):
        raise AssertionError("A model selection must not invoke ordinal ranking")

    monkeypatch.setattr("interviewer.evolution.candidate_sort_key", no_ranking)
    view = build_evolution([], state)
    policy = view["strategy"]["selection_policy"]
    assert policy["basis"] == "recorded_model_selection"
    assert policy["selector"] == "gemini_strategy_v1"
    assert policy["ordering"] == []
    assert view["strategy"]["selected"] == decision["selected"]
    for candidate in view["strategy"]["candidates"]:
        assert candidate["selection"]["feasible_rank"] is None
        assert candidate["selection"]["sort_key"] is None
        assert candidate["selection"]["why_not_selected"] is None


def test_investigation_get_reads_history_without_mutation_or_provider(investigation_history, monkeypatch):
    controller, history, current, revisions = investigation_history
    before = deepcopy((history, current))
    monkeypatch.setattr(controller.store, "get", lambda sid: deepcopy(current) if sid == current["session_id"] else None)
    monkeypatch.setattr(controller.store, "history", lambda sid: deepcopy(history))

    def forbidden(*args, **kwargs):
        raise AssertionError("A read-only investigation view attempted a write or model call")

    monkeypatch.setattr(controller.store, "save", forbidden)
    monkeypatch.setattr(controller.store, "create", forbidden)
    monkeypatch.setattr(controller, "provider_factory", forbidden)
    with TestClient(create_app(controller, include_ui=False)) as client:
        response = client.get(f"/api/sessions/{current['session_id']}/evolution", params={"revision": revisions["research"]})
    assert response.status_code == 200
    result = response.json()
    assert result["investigation"]["research"] == history[-3]["investigation"]["research"]
    assert result["investigation"]["review_feedback"] is None
    assert (history, current) == before


def test_legacy_sessions_have_no_invented_investigation(controller):
    state = controller.create(CreateSession(application="Synthetic industrial quotation software for small machine shops."))
    state.pop("investigation", None)
    view = build_evolution([], state)
    assert view["investigation"] is None
    assert view["strategy"]["selection_policy"]["basis"] == "deterministic_policy_projection"
