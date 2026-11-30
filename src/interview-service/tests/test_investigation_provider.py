"""Investigation provider contracts; fake transport only, never paid calls."""

import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from interviewer.configuration import Configuration, Runtime
from interviewer.google_provider import _google_json_schema
from interviewer.investigation_models import EvidenceReview, LegacyEvidenceReview, StrategyDecision
from interviewer.investigation_provider import InvestigationProvider, investigation_context
from interviewer.models import Candidate, PlanBundle, StatePatch, UpdateBundle
from interviewer.ports import ProviderError
from interviewer.requirement_evidence import RequirementEvidenceAssessment


@pytest.fixture
def session():
    prompts = Path(__file__).resolve().parents[1] / "prompts"
    return {
        "session_id": "session-1",
        "revision": 7,
        "application": "Founder-supplied proposal.",
        "team_context": "",
        "venture": {"claims": []},
        "plan": {"targets": []},
        "runtime_snapshot": {
            "updater_model": "pinned-updater",
            "planner_model": "pinned-planner",
            "reasoning_effort": "medium",
            "include_thoughts": False,
        },
        "prompts_snapshot": {
            path.name: path.read_text() for path in prompts.glob("investigation_*.txt")
        },
        "investigation": {
            "version": "investigation_v1",
            "cycle": 1,
            "phase": "strategy",
            "research": [],
            "events": [],
            "allowed_actions": ["refine", "ask"],
            "budget": {"calls": 4},
            "limits": {"calls": 24},
            "context_pending": False,
        },
        "lookups": [],
    }


def client_for(result, calls):
    def generate_content(**request):
        calls.append(request)
        return SimpleNamespace(
            parsed=result, candidates=[], response_id="fake-response", usage_metadata=None
        )

    return SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))


def candidate(action="ask", **changes):
    fields = dict(
        candidate_id="new:question",
        action=action,
        purpose="fill_gap",
        inquiry_target_id="target-1",
        condition_ids=["condition-1"],
        criterion_ids=["criterion-1"],
        requirement_ids=["requirement-1"],
        contract_version=1,
        text="What changed in the work performed?",
        rationale="Clarify comparability.",
        answer_distinction="Changed scope versus less work at comparable scope.",
    )
    fields.update(changes)
    return Candidate(**fields)


@pytest.mark.parametrize("operation", ["initialize", "update", "refine", "strategy", "review"])
def test_operations_use_pinned_investigation_prompts_and_model_roles(session, operation):
    results = {
        "initialize": UpdateBundle(patch=StatePatch()),
        "update": UpdateBundle(patch=StatePatch()),
        "refine": PlanBundle(),
        "strategy": StrategyDecision(action="refine", rationale="Review retrieved context."),
        "review": EvidenceReview(
            verdict="accept", summary="Provisional uncertainty is represented accurately."
        ),
    }
    expected, calls = results[operation], []
    session["prompts_snapshot"].update({"common.txt": "OLD COMMON", "plan.txt": "OLD PLANNER"})
    session["secret_not_task_state"] = "do-not-forward"
    before = deepcopy(session)
    provider = InvestigationProvider(
        {"updater_model": "wrong-current"}, client_for(expected, calls)
    )
    args = {
        "initialize": [],
        "update": [{"turn_id": "answer-1", "text": "No work breakdown yet."}],
        "refine": [
            [{"chunk_id": "chunk-1", "scope": "shared_knowledge", "text": "A general mechanism."}]
        ],
        "strategy": [],
        "review": [{"kind": "initialize", "bundle": UpdateBundle(patch=StatePatch()).model_dump()}],
    }
    assert getattr(provider, operation)(session, *args[operation]) == expected
    assert len(calls) == 1
    call, payload = calls[0], json.loads(calls[0]["contents"])
    role = "updater" if operation in {"initialize", "update"} else "planner"
    assert call["model"] == f"pinned-{role}"
    common_name = (
        "investigation_review_common.txt" if operation == "review" else "investigation_common.txt"
    )
    assert call["config"]["system_instruction"] == (
        session["prompts_snapshot"][common_name]
        + "\n\n"
        + session["prompts_snapshot"][f"investigation_{operation}.txt"]
    )
    assert "OLD COMMON" not in call["config"]["system_instruction"]
    assert call["config"]["response_json_schema"] == _google_json_schema(LegacyEvidenceReview if operation == "review" else type(expected))
    assert call["config"]["thinking_config"] == {
        "thinking_level": "MEDIUM",
        "include_thoughts": False,
    }
    assert call["config"]["automatic_function_calling"] == {"disable": True}
    assert payload["application_source_id"] == "application"
    assert payload["team_context_source_id"] == "team_context"
    assert "runtime_snapshot" not in payload and "secret_not_task_state" not in payload
    assert payload["investigation"]["version"] == "investigation_v1"
    assert provider.last_call["operation"] == operation
    assert provider.last_call["model_role"] == role
    assert provider.last_call["engine"] == provider.last_call["prompt_family"] == "investigation_v1"
    assert provider.last_call["response_schema_version"] == "google_complete_records_v1"
    assert provider.last_call["common_prompt"] == common_name
    assert session == before


def test_review_has_role_specific_common_without_generation_id_rules(session):
    session["prompts_snapshot"]["investigation_common.txt"] = (
        "GENERATION ONLY: New entity IDs start with new:"
    )
    calls = []
    provider = InvestigationProvider(
        {}, client_for(EvidenceReview(verdict="accept", summary="Provisional."), calls)
    )
    provider.review(session, {"kind": "refine", "bundle": PlanBundle().model_dump()})
    instructions = calls[0]["config"]["system_instruction"]
    assert "GENERATION ONLY" not in instructions
    assert "CANONICAL NAMESPACE" in instructions
    assert "Do not demand temporary prefixes" in instructions


def test_assessor_receives_sources_without_proposed_labels_or_graph_interpretations(session):
    session['venture']['interpretation'] = 'HIDDEN_GRAPH_OPINION'
    session['investigation']['review_feedback'] = {'summary': 'HIDDEN_PRIOR_VERDICT'}
    session['runtime_snapshot']['reviewer_model'] = 'pinned-evidence-model'
    session['plan'] = {'targets': [{
        'case_specific_question': 'What did the customer say about the price?',
        'disposition': 'HIDDEN_ATTENTION',
        'resolution_contract': {'information_requirements': [{'requirement_id': 'req-1'}]},
    }]}
    proposal = {'kind': 'refine', 'preview': deepcopy(session), 'review_obligations': [{
        'kind': 'requirement', 'asserted_coverage': 'captured', 'after': {
            'requirement_id': 'req-1', 'information_need': 'Response to an offered price',
            'coverage': 'HIDDEN_COVERAGE', 'rationale': 'HIDDEN_CLOSURE_REASON',
        }, 'evidence': [{'claim_id': 'claim-1', 'quote': 'We have not offered a price.',
                        'statement': 'HIDDEN_INTERPRETATION', 'source_id': 'application', 'active': True}],
    }]}
    calls = []
    provider = InvestigationProvider({}, client_for(RequirementEvidenceAssessment(requirements=[]), calls))
    before = deepcopy(session)
    provider.assess_requirements(session, proposal)
    assert len(calls) == 1
    contents = calls[0]['contents']
    assert 'HIDDEN_' not in contents
    payload = json.loads(contents)
    assert set(payload) == {'session_id', 'revision', 'requirement_evidence',
                            'application_source_id', 'team_context_source_id', 'citation_chunk_ids'}
    assert payload['requirement_evidence']['evidence'][0]['quote'] == 'We have not offered a price.'
    assert calls[0]['model'] == 'pinned-evidence-model'
    assert provider.last_call['model_role'] == 'requirement_assessor'
    assert provider.last_call['common_prompt'] == 'investigation_evidence_common.txt'
    assert session == before


def test_new_review_context_contains_obligations_and_one_complete_preview(session):
    session['runtime_snapshot']['investigation_review_contract'] = 'consequential_v1'
    session['investigation_graph'] = {'nodes': ['redundant-derived-graph']}
    session['venture'] = {'claims': [], 'conditions': [{
        'condition_id': 'condition-review-test', 'proposition': 'Customers would pay.',
        'status': 'unknown', 'claim_ids': [], 'interpretation': 'Untested.',
    }]}
    preview = deepcopy(session)
    preview['venture']['conditions'][0]['interpretation'] = 'Unknown; no price offered.'
    before = deepcopy(session)
    calls = []
    provider = InvestigationProvider({}, client_for(EvidenceReview(verdict='accept', summary='Fake transport.'), calls))
    provider.review(session, {'kind': 'refine', 'bundle': PlanBundle().model_dump(), 'preview': preview})
    payload = json.loads(calls[0]['contents'])
    assert 'venture' not in payload and 'investigation_graph' not in payload
    assert 'bundle' not in payload['proposal']
    assert payload['proposal']['preview']['venture'] == preview['venture']
    obligation = payload['proposal']['review_obligations'][0]
    assert obligation['before']['interpretation'] == 'Untested.'
    assert obligation['after']['interpretation'] == 'Unknown; no price offered.'
    assert payload['review_contract']['version'] == 'consequential_v1'
    assert calls[0]['config']['response_json_schema'] == _google_json_schema(EvidenceReview)
    assert session == before


def test_obligation_preflight_failure_does_not_reuse_successful_call_metadata(session):
    calls = []
    provider = InvestigationProvider({}, client_for(UpdateBundle(patch=StatePatch()), calls))
    provider.initialize(session)
    session['runtime_snapshot']['investigation_review_contract'] = 'consequential_v1'
    with pytest.raises(ProviderError, match='canonical proposal preview'):
        provider.review(session, {'kind': 'refine', 'bundle': PlanBundle().model_dump()})
    assert len(calls) == 1
    assert provider.last_call['operation'] == 'review'
    assert 'model' not in provider.last_call and 'usage' not in provider.last_call


def test_review_request_exposes_exact_pass_citation_rules_before_evidence_deduplication(session):
    session["runtime_snapshot"]["investigation_review_contract"] = "consequential_v1"
    proposal = {"kind": "update", "bundle": UpdateBundle(patch=StatePatch()).model_dump(),
                "preview": {"venture": {"claims": []}},
                "review_obligations": [{
                    "obligation_id": "review:requirement-1", "record_id": "requirement-1",
                    "kind": "requirement", "before": {"coverage": "partial"},
                    "after": {"coverage": "captured", "linked_claim_ids": ["claim-current"]},
                    "asserted_coverage": "captured", "requires_dependency_resolution": False,
                    "evidence": [{"claim_id": "claim-current", "active": True},
                                 {"claim_id": "claim-history", "active": False}],
                }]}
    before, session_before, calls = deepcopy(proposal), deepcopy(session), []
    InvestigationProvider(
        {}, client_for(EvidenceReview(verdict="accept", summary="Mock transport only."), calls)
    ).review(session, proposal)
    payload = json.loads(calls[0]["contents"])
    obligation = payload["proposal"]["review_obligations"][0]
    assert "evidence" not in obligation
    assert obligation["evidence_ids"] == ["claim-current", "claim-history"]
    rules = obligation["response_contract"]["if_verdict_pass"]
    assert rules["evidence_ids"]["allowed_current_linked_claim_ids"] == ["claim-current"]
    assert [row["claim_id"] for row in payload["review_evidence"]] == ["claim-current", "claim-history"]
    assert proposal == before and session == session_before


def test_review_old_snapshot_keeps_pinned_common_without_loading_new_file(session):
    del session["prompts_snapshot"]["investigation_review_common.txt"]
    session["prompts_snapshot"]["investigation_common.txt"] = "Original pinned common."
    calls = []
    provider = InvestigationProvider(
        {}, client_for(EvidenceReview(verdict="accept", summary="Provisional."), calls)
    )
    provider.review(session, {"kind": "refine", "bundle": PlanBundle().model_dump()})
    assert calls[0]["config"]["system_instruction"].startswith("Original pinned common.\n\n")
    assert provider.last_call["common_prompt"] == "investigation_common.txt"


@pytest.mark.parametrize("missing", ["investigation_common.txt", "investigation_strategy.txt"])
def test_missing_pinned_prompt_never_falls_back_or_calls_model(session, missing):
    del session["prompts_snapshot"][missing]
    session["prompts_snapshot"]["common.txt"] = "legacy is available"
    calls = []
    provider = InvestigationProvider({}, client_for({}, calls))
    with pytest.raises(ProviderError, match="lacks pinned investigation"):
        provider.strategy(session)
    assert calls == []


def test_reused_provider_preflight_failure_does_not_reuse_old_call_metadata(session):
    calls = []
    provider = InvestigationProvider({}, client_for(UpdateBundle(patch=StatePatch()), calls))
    provider.initialize(session)
    assert provider.last_call["model"] == "pinned-updater"
    proposal = {
        "kind": "strategy",
        "bundle": StrategyDecision(
            action="ask",
            rationale="Compare alternatives.",
            target_ids=["target-1"],
            candidate=candidate(source_chunk_ids=["not-available"]),
        ).model_dump(),
    }
    with pytest.raises(ProviderError, match="not available"):
        provider.review(session, proposal)
    assert len(calls) == 1
    assert provider.last_call["operation"] == "review"
    assert provider.last_call["investigation_context_version"] == "consequential_evidence_v8"
    assert not {"usage", "model", "response_id", "latency_seconds"}.intersection(provider.last_call)


def test_legacy_plan_and_unknown_review_kind_are_not_silently_used(session):
    calls = []
    provider = InvestigationProvider({}, client_for({}, calls))
    with pytest.raises(ProviderError, match="instead of legacy plan"):
        provider.plan(session, [])
    with pytest.raises(ProviderError, match="Unknown investigation proposal kind"):
        provider.review(session, {"kind": "execute_arbitrary_tool", "bundle": {}})
    assert calls == []


def test_refinement_cannot_choose_question_or_trigger_automatic_repair(session):
    calls = []
    provider = InvestigationProvider({}, client_for(PlanBundle(candidates=[candidate()]), calls))
    with pytest.raises(ProviderError, match="must not select questions"):
        provider.refine(session, [])
    assert len(calls) == 1


def test_strategy_sees_saved_lookup_content_and_actual_event_data(session):
    passage = {
        "chunk_id": "chunk-corpus",
        "source_id": "HW01",
        "text": "General sector baseline.",
        "scope": "shared_knowledge",
        "original_or_derived": "original",
    }
    session["lookups"] = [
        {"route": "retrieve_domain", "query": "sector workflow", "chunks": [passage]}
    ]
    session["investigation"].update(context_pending=True, allowed_actions=["refine"])
    session["investigation"]["events"] = [
        {
            "event_id": "event-1",
            "kind": "strategy",
            "cycle": 1,
            "revision": 5,
            "timestamp": "saved-time",
            "data": {
                "action": "retrieve_domain",
                "query": "sector workflow",
                "rationale": "Check baseline.",
                "secret_unrelated": "omit",
            },
        },
        {
            "event_id": "event-2",
            "kind": "retrieval",
            "revision": 6,
            "data": {
                "route": "retrieve_domain",
                "query": "sector workflow",
                "chunk_ids": ["chunk-corpus"],
                "result": "Context retrieved; relevance still needs model review",
            },
        },
    ]
    calls = []
    provider = InvestigationProvider(
        {}, client_for(StrategyDecision(action="refine", rationale="Assess relevance."), calls)
    )
    provider.strategy(session)
    payload = json.loads(calls[0]["contents"])
    context = payload["investigation"]
    assert context["lookups"][0]["chunk_ids"] == [passage["chunk_id"]]
    assert payload["retrieved_passages"] == [passage]
    assert context["events"][0]["data"]["query"] == "sector workflow"
    assert context["events"][0]["timestamp"] == "saved-time"
    assert "secret_unrelated" not in context["events"][0]["data"]
    assert context["events"][1]["data"]["chunk_ids"] == ["chunk-corpus"]
    assert context["context_pending"] and context["allowed_actions"] == ["refine"]
    assert payload["citation_chunk_ids"] == ["chunk-corpus"]


def test_research_context_preserves_generated_segment_limits_and_omits_raw_html(session):
    passage = {
        "chunk_id": "research-1_finding_0",
        "scope": "shared_knowledge",
        "session_id": "session-1",
        "text": "A supported generated segment.",
        "original_or_derived": "derived",
        "source_role": "google_search_grounded_generated_segment",
        "source_ids": ["source-1"],
        "grounding_segment": {"text": "A supported generated segment.", "part_index": 0},
        "grounding_chunk_indices": [0],
        "grounding_support_index": 1,
        "interpretation_limit": "Not a webpage quotation or applicant proof.",
    }
    session["investigation"]["research"] = [
        {
            "research_id": "research-1",
            "session_id": "session-1",
            "query": "baseline",
            "summary": "Synthesis.",
            "grounding_status": "grounded",
            "limitations": ["Provider-reported support."],
            "sources": [{"source_id": "source-1", "url": "https://example.org", "title": "Title"}],
            "passages": [passage],
            "search_entry_point_html": "<script>not model context</script>",
            "response_parts": [{"text": "Do not copy whole response."}],
        }
    ]
    session["lookups"] = [{"route": "research", "chunks": [passage]}]
    before = deepcopy(session)
    context = investigation_context(session)
    research = context["research"][0]
    assert research["passage_ids"] == [passage["chunk_id"]]
    assert research["basis"].startswith("Generated grounded segments")
    assert not {
        "search_entry_point_html",
        "response_parts",
        "summary",
        "findings",
        "passages",
    }.intersection(research)
    calls = []
    InvestigationProvider(
        {}, client_for(StrategyDecision(action="refine", rationale="Assess context."), calls)
    ).strategy(session)
    normalized = json.loads(calls[0]["contents"])["retrieved_passages"][0]
    assert normalized["text"] == passage["text"]
    assert normalized["interpretation_limit"] == passage["interpretation_limit"]
    assert normalized["source_role"] == passage["source_role"]
    assert not {
        "grounding_segment",
        "grounding_chunk_indices",
        "grounding_support_index",
        "url",
    }.intersection(normalized)
    assert session == before


def test_strategy_context_keeps_bounded_proposed_knowledge_needs_without_executing_them(session):
    need = {
        "route": "retrieve_domain",
        "query": "RFQ parsing reuse",
        "expected_use": "Compare reusable assets with staffing effects.",
        "reason": "Causal interpretation unresolved.",
        "target_ids": ["target-1"],
        "condition_ids": ["condition-1"],
        "unrelated": "do-not-forward",
    }
    session["knowledge_needs"] = [deepcopy(need) for _ in range(8)]
    context = investigation_context(session)
    assert len(context["knowledge_needs"]) == 6
    assert context["knowledge_needs"][0] == {k: v for k, v in need.items() if k != "unrelated"}
    session["knowledge_needs"][0]["reason"] = "x" * 2100
    compact = investigation_context(session)["knowledge_needs"][0]
    assert len(compact["reason"]) == 2000 and compact["context_truncated"]
    assert len(session["knowledge_needs"]) == 8


def test_compact_context_is_bounded_and_filters_foreign_and_ownerless_private_passages(session):
    session["lookups"] = [
        {"filters": {"session_id": "foreign"}, "chunks": [{"chunk_id": "foreign-lookup"}]},
        {
            "chunks": [
                {"chunk_id": "foreign", "session_id": "foreign"},
                {"chunk_id": "private-ownerless", "scope": "venture_private"},
                {
                    "chunk_id": "own",
                    "scope": "venture_private",
                    "session_id": "session-1",
                    "text": "x" * 6500,
                },
            ]
        },
    ]
    session["investigation"]["events"] = [
        {"kind": "accepted", "data": {"kind": "refine", "change_reason": str(i)}} for i in range(12)
    ]
    session["investigation"]["research"] = [
        {"research_id": str(i), "summary": "synthesis"} for i in range(7)
    ]
    context = investigation_context(session)
    assert len(context["events"]) == 8
    assert len(context["research"]) == 4 and context["research_records_omitted"] == 3
    assert len(context["lookups"]) == 1
    assert context["lookups"][0]["chunk_ids"] == ["own"]
    assert "x" * 6500 not in json.dumps(context)
    session["lookups"] = [
        {"chunks": [{"chunk_id": f"chunk-{i}-{j}", "text": "body"} for j in range(12)]}
        for i in range(9)
    ]
    context = investigation_context(session)
    assert len(context["lookups"]) == 6
    calls = []
    InvestigationProvider(
        {}, client_for(StrategyDecision(action="refine", rationale="Assess context."), calls)
    ).strategy(session)
    assert len(json.loads(calls[0]["contents"])["retrieved_passages"]) == 18


def test_review_and_repair_only_forward_allowlisted_proposal_and_preview(session):
    proposal = {
        "kind": "refine",
        "bundle": {**PlanBundle().model_dump(), "runtime": "omit"},
        "preview": {"venture": {"claims": []}, "model_calls": ["omit"], "runtime_snapshot": "omit"},
        "raw_response": "omit",
    }
    session["investigation"]["pending"] = deepcopy(proposal)
    session["investigation"]["review_feedback"] = {
        "verdict": "revise",
        "summary": "Specific requirement incomplete.",
        "issues": [
            {
                "record_id": "requirement-1",
                "issue": "Only aggregate given.",
                "required_change": "Keep partial.",
            }
        ],
        "raw_response": "omit",
    }
    before = deepcopy(session)
    calls = []
    provider = InvestigationProvider(
        {},
        client_for(EvidenceReview(verdict="accept", summary="Now appropriately partial."), calls),
    )
    provider.review(session, proposal)
    payload = json.loads(calls[0]["contents"])
    assert payload["proposal"]["preview"] == {"venture": {"claims": []}}
    assert "runtime" not in payload["proposal"]["bundle"]
    assert payload["investigation"]["pending"] is None
    assert payload["investigation"]["review_feedback"] is None
    repair_calls = []
    InvestigationProvider({}, client_for(PlanBundle(), repair_calls)).refine(session, [])
    feedback = json.loads(repair_calls[0]["contents"])["investigation"]["review_feedback"]
    assert feedback["issues"][0]["required_change"] == "Keep partial."
    assert "raw_response" not in feedback
    assert session == before


def test_fresh_review_does_not_see_predecessor_verdict_or_structural_criticism(session):
    session["validation_feedback"] = {"message": "OLD STRUCTURAL CRITICISM"}
    session["investigation"]["review_feedback"] = {
        "summary": "OLD REVIEW VERDICT",
        "verdict": "revise",
    }
    session["investigation"]["events"] = [
        {"kind": "review", "data": {"verdict": "revise", "summary": "OLD REVIEW VERDICT"}},
        {"kind": "retrieval", "data": {"query": "useful sector context", "chunk_ids": []}},
    ]
    session["investigation"]["pending"] = {"kind": "refine", "bundle": PlanBundle().model_dump()}
    before, calls = deepcopy(session), []
    provider = InvestigationProvider(
        {}, client_for(EvidenceReview(verdict="accept", summary="Fresh conclusion."), calls)
    )
    provider.review(session, {"kind": "refine", "bundle": PlanBundle().model_dump()})
    payload = json.loads(calls[0]["contents"])
    assert "OLD REVIEW VERDICT" not in calls[0]["contents"]
    assert "OLD STRUCTURAL CRITICISM" not in calls[0]["contents"]
    assert payload["investigation"]["events"] == [
        {"kind": "retrieval", "data": {"query": "useful sector context", "chunk_ids": []}}
    ]
    assert session == before


@pytest.mark.parametrize(
    "has_pending_review,marker_kind,expected",
    [(True, "refine", True), (False, "refine", False), (True, "update", False)],
)
def test_only_same_pending_review_citation_repair_feedback_is_retained(
    session, has_pending_review, marker_kind, expected
):
    feedback = {
        "verdict": "revise",
        "summary": "Reviewer citation validation failed",
        "issues": [
            {
                "record_id": "condition-1",
                "issue": "Unknown evidence ID",
                "required_change": "Use actual claim IDs.",
            }
        ],
    }
    session["investigation"]["pending"] = {"kind": "refine", "bundle": PlanBundle().model_dump()}
    if has_pending_review:
        session["investigation"]["pending"]["review"] = {
            "verdict": "accept",
            "summary": "OLD SUBSTANTIVE VERDICT",
        }
    session["investigation"]["review_feedback"] = deepcopy(feedback)
    session["investigation"]["events"] = [
        {
            "kind": "review",
            "data": {"reviewer": "citation_validator", "proposal_kind": marker_kind, **feedback},
        }
    ]
    calls = []
    InvestigationProvider(
        {}, client_for(EvidenceReview(verdict="accept", summary="Corrected IDs."), calls)
    ).review(session, {"kind": "refine", "bundle": PlanBundle().model_dump()})
    payload = json.loads(calls[0]["contents"])
    assert payload["investigation"]["review_feedback"] == (feedback if expected else None)
    assert payload["investigation"]["events"] == []
    assert "OLD SUBSTANTIVE VERDICT" not in calls[0]["contents"]


def test_review_uses_canonical_namespace_but_repairs_keep_original_pending_proposal(session):
    original = {
        "kind": "refine",
        "bundle": {
            **PlanBundle().model_dump(),
            "context_nodes": [{"node_id": "new:original_node", "text": "A provisional mechanism"}],
        },
    }
    canonical = deepcopy(original)
    canonical["bundle"]["context_nodes"][0]["node_id"] = "node_canonical"
    session["investigation"]["pending"] = {**original, "accepted": canonical["bundle"]}
    calls = []
    provider = InvestigationProvider(
        {}, client_for(EvidenceReview(verdict="accept", summary="Qualified context."), calls)
    )
    provider.review(session, canonical)
    assert "new:original_node" not in calls[0]["contents"]
    assert "node_canonical" in calls[0]["contents"]
    assert json.loads(calls[0]["contents"])["investigation"]["pending"] is None
    repair_calls = []
    InvestigationProvider({}, client_for(PlanBundle(), repair_calls)).refine(session, [])
    assert json.loads(repair_calls[0]["contents"])["investigation"]["pending"] == original
    assert (
        session["investigation"]["pending"]["bundle"]["context_nodes"][0]["node_id"]
        == "new:original_node"
    )


def test_explicit_pinned_reviewer_model_changes_only_review_call(session):
    session["runtime_snapshot"]["reviewer_model"] = "pinned-reviewer"
    before = deepcopy(session)
    calls = []
    provider = InvestigationProvider(
        {"reviewer_model": "wrong-current"},
        client_for(EvidenceReview(verdict="accept", summary="No unsupported certainty."), calls),
    )
    provider.review(session, {"kind": "refine", "bundle": PlanBundle().model_dump()})
    assert calls[0]["model"] == "pinned-reviewer"
    assert (
        provider.last_call["model_role"] == "reviewer"
        and provider.last_call["reviewer_model_override"]
    )
    assert "not independent evidence verification" in provider.last_call["review_limitation"]
    planner_calls = []
    InvestigationProvider(
        {},
        client_for(StrategyDecision(action="refine", rationale="Review context."), planner_calls),
    ).strategy(session)
    assert planner_calls[0]["model"] == "pinned-planner"
    assert session == before


def test_reviewer_model_configuration_is_optional_explicit_and_validated():
    runtime = Configuration().runtime
    assert Runtime.model_validate({**runtime, "reviewer_model": None}).reviewer_model is None
    assert (
        Runtime.model_validate({**runtime, "reviewer_model": "chosen-model"}).reviewer_model
        == "chosen-model"
    )
    for invalid in ("", 123, True):
        with pytest.raises(ValidationError):
            Runtime.model_validate({**runtime, "reviewer_model": invalid})


@pytest.mark.parametrize("operation", ["initialize", "update", "refine", "strategy", "review", "assess_requirements"])
@pytest.mark.parametrize("override", [None, "low"])
def test_pinned_review_effort_does_not_change_generator_or_source_assessor(session, operation, override):
    session["runtime_snapshot"]["reviewer_reasoning_effort"] = override
    before = deepcopy(session)
    result = {
        "initialize": UpdateBundle(patch=StatePatch()), "update": UpdateBundle(patch=StatePatch()),
        "refine": PlanBundle(), "strategy": StrategyDecision(action="refine", rationale="Review context."),
        "review": EvidenceReview(verdict="accept", summary="Fixture review."),
        "assess_requirements": RequirementEvidenceAssessment(requirements=[]),
    }[operation]
    calls = []
    provider = InvestigationProvider({"reviewer_reasoning_effort": "high"}, client_for(result, calls))
    provider._call(session, operation, type(result))
    expected = "low" if operation == "review" and override else "medium"
    assert calls[0]["config"]["thinking_config"]["thinking_level"] == expected.upper()
    assert provider.last_call["reasoning_effort"] == expected
    assert session == before


def test_review_effort_config_is_explicit_validated_and_snapshotted(monkeypatch):
    monkeypatch.setenv("INTERVIEWER_LLM_PROVIDER", "google_vertex")
    monkeypatch.setenv("GEMINI_REVIEW_REASONING_EFFORT", "low")
    snapshot = Configuration().snapshots("yc_public_guidance")["runtime_snapshot"]
    assert snapshot["reviewer_reasoning_effort"] == "low"
    assert snapshot["reasoning_effort"] == "medium"
    monkeypatch.setenv("GEMINI_REVIEW_REASONING_EFFORT", "high")
    assert Configuration().runtime["reviewer_reasoning_effort"] == "high"
    assert snapshot["reviewer_reasoning_effort"] == "low"
    monkeypatch.setenv("GEMINI_REVIEW_REASONING_EFFORT", "unknown")
    with pytest.raises(ValidationError):
        Configuration()


@pytest.mark.parametrize("action", ["ask", "request_material"])
def test_interview_action_requires_exact_candidate_and_target(action):
    result = StrategyDecision(
        action=action,
        rationale="Founder can clarify.",
        target_ids=["target-1"],
        candidate=candidate(action),
    )
    assert result.candidate.action == action
    with pytest.raises(ValidationError, match="matching candidate"):
        StrategyDecision(action=action, rationale="Founder can clarify.")
    with pytest.raises(ValidationError, match="listed inquiry target"):
        StrategyDecision(
            action=action, rationale="Founder can clarify.", candidate=candidate(action)
        )


@pytest.mark.parametrize(
    "action", ["research", "retrieve_program", "retrieve_domain", "retrieve_venture"]
)
def test_external_action_requires_explicit_gap_and_cannot_hide_question(action):
    with pytest.raises(ValidationError, match="query and expected information"):
        StrategyDecision(action=action, rationale="Check context.", query="baseline")
    with pytest.raises(ValidationError, match="Only ask/request_material"):
        StrategyDecision(
            action=action,
            rationale="Check context.",
            query="baseline",
            expected_information="Buyer workflow.",
            candidate=candidate(),
        )
    result = StrategyDecision(
        action=action,
        rationale="Check context.",
        query="baseline",
        expected_information="Buyer workflow.",
    )
    assert result.candidate is None


def test_review_verdict_has_actionable_consistent_issues():
    with pytest.raises(ValidationError, match="concrete issue"):
        EvidenceReview(verdict="revise", summary="Something is wrong.")
    issue = {
        "record_id": "condition-1",
        "issue": "Causal overreach.",
        "required_change": "Retain unknown cause.",
    }
    with pytest.raises(ValidationError, match="unresolved review issues"):
        EvidenceReview(verdict="accept", summary="Okay.", issues=[issue])
    assert (
        EvidenceReview(verdict="revise", summary="Retain the alternative cause.", issues=[issue])
        .issues[0]
        .record_id
        == "condition-1"
    )


@pytest.mark.parametrize("schema", [StrategyDecision, EvidenceReview])
def test_new_contracts_use_complete_google_wire_schema_without_mutating_local_defaults(schema):
    original = schema.model_json_schema()
    wire = _google_json_schema(schema)
    assert wire["required"] == list(wire["properties"])
    assert '"default":' not in json.dumps(wire) and '"const":' not in json.dumps(wire)
    assert schema.model_json_schema() == original


def test_prompts_keep_provisional_hypotheses_and_whole_requirement_review(session):
    prompts = session["prompts_snapshot"]
    assert "three material targets" in prompts["investigation_initialize.txt"]
    assert "provisional" in prompts["investigation_initialize.txt"]
    assert "context_pending=true" in prompts["investigation_strategy.txt"]
    assert "full specific information_need" in prompts["investigation_review.txt"]
    assert (
        "Do not reject a new hypothesis merely because it is unproven"
        in prompts["investigation_review.txt"]
    )
    assert "source_type=interview" in prompts["investigation_common.txt"]
    assert "founder_reported_unverified" in prompts["investigation_common.txt"]


def test_review_scope_prompt_clarification_does_not_rewrite_historical_prompts(session):
    common = session["prompts_snapshot"]["investigation_review_common.txt"]
    stage = session["prompts_snapshot"]["investigation_review.txt"]
    assert "verdict and checks cover only the assigned review_obligations" in common
    assert "Never assume other batches passed" in common
    assert "Without review_scope, review the whole proposal as usual" in common
    assert "contradictions affecting them" in stage
    assert "anywhere in the proposal" not in stage
    session["prompts_snapshot"]["investigation_review_common.txt"] = "Original pinned review common."
    session["prompts_snapshot"]["investigation_review.txt"] = "Original pinned review stage."
    calls = []
    provider = InvestigationProvider({}, client_for(EvidenceReview(verdict="accept", summary="Capture only"), calls))
    provider.review(session, {"kind": "initialize", "bundle": UpdateBundle(patch=StatePatch()).model_dump()})
    assert calls[0]["config"]["system_instruction"] == "Original pinned review common.\n\nOriginal pinned review stage."
