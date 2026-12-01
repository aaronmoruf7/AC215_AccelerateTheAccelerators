"""Independent evidence-compaction regressions; fake transport, no cloud calls."""

import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from interviewer.google_provider import _google_json_schema
from interviewer.investigation_models import EvidenceReview, LegacyEvidenceReview, StrategyDecision
from interviewer.investigation_provider import InvestigationProvider
from interviewer.models import PlanBundle, StatePatch, UpdateBundle
from interviewer.ports import ProviderError


@pytest.fixture
def session():
    prompts = Path(__file__).resolve().parents[1] / "prompts"
    passages = []
    for index in range(22):
        text = f"FINDING_{index}_TEXT."
        if index == 18:
            text += "Complete source support " + "z" * 6500 + " END_OF_FINDING_18"
        passages.append({
            "chunk_id": f"research-1_finding_{index}", "source_id": f"source-{index}",
            "source_ids": [f"source-{index}"], "scope": "shared_knowledge", "session_id": "owner",
            "text": text, "title": f"Source {index}", "original_or_derived": "derived",
            "source_role": "google_search_grounded_generated_segment",
            "url": f"https://vertexaisearch.cloud.google.com/grounding-api-redirect/OPAQUE-{index}",
            "sources": [{"source_id": f"source-{index}", "title": f"Source {index}",
                         "url": f"https://vertexaisearch.cloud.google.com/grounding-api-redirect/OPAQUE-{index}"}],
            "grounding_segment": {"text": text, "part_index": 0, "start_index": 0,
                                  "end_index": len(text.encode())},
            "grounding_chunk_indices": [index], "grounding_support_index": index,
            "interpretation_limit": "Generated public context, not applicant proof or page quotation.",
        })
    return {
        "session_id": "owner", "revision": 12, "application": "Applicant statement.", "team_context": "",
        "venture": {"claims": []}, "plan": {"targets": []}, "context_graph": {"nodes": [], "edges": []},
        "runtime_snapshot": {"updater_model": "pinned-updater", "planner_model": "pinned-planner",
                             "reasoning_effort": "medium", "include_thoughts": False},
        "prompts_snapshot": {p.name: p.read_text() for p in prompts.glob("investigation_*.txt")},
        "lookups": [{"route": "research", "query": "Generic industrial workflow",
                     "filters": {"session_id": "owner"}, "chunks": deepcopy(passages)}],
        "investigation": {
            "version": "investigation_v1", "cycle": 0, "phase": "review", "events": [],
            "research": [{
                "research_id": "research-1", "session_id": "owner", "query": "Generic industrial workflow",
                "summary": "UNSUPPORTED_SUMMARY_MUST_NOT_ENTER_REASONING",
                "grounding_status": "grounded", "limitations": ["Provider-reported support only."],
                "sources": [deepcopy(p["sources"][0]) for p in passages],
                "findings": [{"text": p["text"], "source_ids": p["source_ids"], "segment": p["grounding_segment"]} for p in passages],
                "passages": deepcopy(passages), "response_parts": [{"text": "WHOLE_RESPONSE_NOT_EVIDENCE"}],
                "search_entry_point_html": "<script>UNTRUSTED_SEARCH_HTML</script>",
            }],
            "pending": {"kind": "refine", "bundle": {"patch": {"change_reason": "ORIGINAL_PENDING_ONLY"}},
                        "preview": {"context_graph": {"nodes": [{"description": "DUPLICATE_PREVIEW_MARKER"}]}}},
            "context_pending": True, "allowed_actions": ["refine"], "budget": {"calls": 6},
            "limits": {"calls": 24},
        },
    }


class Client:
    def __init__(self, result=None):
        self.calls = []
        self.result = result or EvidenceReview(verdict="accept", summary="Scripted review output.")
        self.models = SimpleNamespace(generate_content=self.generate_content)

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(parsed=self.result, candidates=[], response_id="fake", usage_metadata=None)


def proposal(ids):
    return {
        "kind": "refine",
        "bundle": {"patch": {}, "context_nodes": [{"node_id": "node-canonical", "source_chunk_ids": ids}],
                   "context_edges": [], "candidates": []},
        "preview": {"venture": {"claims": []}, "plan": {"targets": []},
                    "context_graph": {"nodes": [], "edges": []}},
    }


def review(session, reviewed):
    client = Client()
    provider = InvestigationProvider({}, client)
    provider.review(session, reviewed)
    return json.loads(client.calls[0]["contents"]), provider, client


def test_review_cited_finding_18_is_first_complete_and_present_once(session):
    original = deepcopy(session)
    source = session["lookups"][0]["chunks"][18]
    payload, provider, client = review(session, proposal([source["chunk_id"]]))
    passages = payload["retrieved_passages"]
    assert passages[0]["chunk_id"] == source["chunk_id"]
    assert passages[0]["text"] == source["text"]
    assert passages[0]["text"].endswith("END_OF_FINDING_18")
    assert client.calls[0]["contents"].count(source["text"]) == 1
    assert "context_truncated" not in passages[0]
    assert source["chunk_id"] in payload["citation_chunk_ids"]
    assert provider.last_call["investigation_context_version"] == "consequential_evidence_v8"
    assert session == original


def test_mandatory_source_order_uses_typed_references_before_background(session):
    reviewed = proposal(["research-1_finding_18", "research-1_finding_3"])
    reviewed["bundle"]["context_edges"] = [
        {"source_refs": ["research-1_finding_20", "research-1_finding_18"]},
        {"relation": "supported_by_source", "target_id": "research-1_finding_1"},
    ]
    reviewed["preview"]["context_graph"]["nodes"] = [{"source_chunk_ids": ["research-1_finding_21"]}]
    reviewed["bundle"]["patch"]["change_reason"] = "Mentioning nonexistent-id in prose does not cite it."
    payload, _, _ = review(session, reviewed)
    ids = [p["chunk_id"] for p in payload["retrieved_passages"]]
    assert ids[:5] == [f"research-1_finding_{i}" for i in (18, 3, 20, 1, 21)]
    assert len(ids) == len(set(ids))


def test_research_and_lookup_metadata_do_not_duplicate_text_or_redirects(session):
    before = deepcopy(session)
    payload, _, client = review(session, proposal(["research-1_finding_18"]))
    inv = payload["investigation"]
    record = inv["research"][0]
    assert {"summary", "findings", "passages", "response_parts", "search_entry_point_html"}.isdisjoint(record)
    assert record["passage_ids"] == [p["chunk_id"] for p in session["lookups"][0]["chunks"]]
    assert all(set(source) <= {"source_id", "title"} for source in record["sources"])
    assert inv["lookups"][0]["chunk_ids"] == record["passage_ids"]
    assert "chunks" not in inv["lookups"][0]
    assert inv["pending"] is None
    serialized = client.calls[0]["contents"]
    for forbidden in ("OPAQUE-", "grounding_segment", "grounding_chunk_indices", "grounding_support_index",
                      "UNSUPPORTED_SUMMARY", "WHOLE_RESPONSE", "UNTRUSTED_SEARCH_HTML", "DUPLICATE_PREVIEW_MARKER"):
        assert forbidden not in serialized
    assert all(p["original_or_derived"] == "derived" for p in payload["retrieved_passages"])
    assert all("not applicant proof" in p["interpretation_limit"] for p in payload["retrieved_passages"])
    assert session == before


@pytest.mark.parametrize("placement", ["chunk_owner", "lookup_owner", "ownerless_private", "missing"])
def test_missing_or_foreign_mandatory_source_stops_before_model_call(session, placement):
    chunk = session["lookups"][0]["chunks"][18]
    if placement == "chunk_owner":
        chunk["session_id"] = "other-session"
    elif placement == "lookup_owner":
        session["lookups"][0]["filters"]["session_id"] = "other-session"
    elif placement == "ownerless_private":
        chunk.pop("session_id")
        chunk["scope"] = "venture_private"
    else:
        session["lookups"][0]["chunks"].pop(18)
    before = deepcopy(session)
    client = Client()
    with pytest.raises(ProviderError, match="not available"):
        InvestigationProvider({}, client).review(session, proposal(["research-1_finding_18"]))
    assert client.calls == []
    assert session == before


def test_foreign_optional_lookup_and_research_cannot_leak(session):
    session["lookups"].append({"filters": {"session_id": "foreign"},
                               "chunks": [{"chunk_id": "foreign-id", "text": "FOREIGN_PRIVATE_SNIPPET"}]})
    session["investigation"]["research"].append({"research_id": "foreign-research", "session_id": "foreign",
                                               "query": "FOREIGN_RESEARCH_QUERY", "summary": "FOREIGN_SUMMARY"})
    _, _, client = review(session, proposal(["research-1_finding_18"]))
    assert "FOREIGN_" not in client.calls[0]["contents"]
    assert "foreign-id" not in client.calls[0]["contents"]


@pytest.mark.parametrize("overflow", ["count", "serialized_characters"])
def test_required_evidence_overflow_stops_before_model_call(session, overflow):
    if overflow == "count":
        chunks = [{"chunk_id": f"mandatory-{i}", "scope": "shared_knowledge", "text": str(i)} for i in range(65)]
    else:
        # The decoded text is below96000 chars; JSON escaping crosses the limit.
        chunks = [{"chunk_id": "mandatory-escaped", "scope": "shared_knowledge", "text": '"' * 50000}]
    session["lookups"] = [{"chunks": chunks}]
    client = Client()
    before = deepcopy(session)
    with pytest.raises(ProviderError, match="bound"):
        InvestigationProvider({}, client).review(session, proposal([p["chunk_id"] for p in chunks]))
    assert client.calls == []
    assert session == before


def test_schema_and_semantic_boundary_remain_unchanged_by_structural_validation(session):
    schema_before = EvidenceReview.model_json_schema()
    payload, _, client = review(session, proposal(["research-1_finding_18"]))
    validation = payload.get("structural_validation") or payload["proposal"]["structural_validation"]
    assert validation["schema_passed"] is True
    assert validation["references_passed"] is True
    assert validation["canonical_ids"] == "server_assigned"
    assert validation["semantic_entailment"] == "not_validated"
    assert client.calls[0]["config"]["response_json_schema"] == _google_json_schema(LegacyEvidenceReview)
    assert EvidenceReview.model_json_schema() == schema_before
    assert "not applicant proof" in payload["retrieved_passages"][0]["interpretation_limit"]


@pytest.mark.parametrize("operation", ["initialize", "update", "refine", "strategy"])
def test_each_reasoning_operation_receives_single_evidence_body_and_no_pending_preview(session, operation):
    session["lookups"][0]["chunks"] = session["lookups"][0]["chunks"][:2]
    expected = {
        "initialize": UpdateBundle(patch=StatePatch()), "update": UpdateBundle(patch=StatePatch()),
        "refine": PlanBundle(), "strategy": StrategyDecision(action="refine", rationale="Review context."),
    }[operation]
    client = Client(expected)
    provider = InvestigationProvider({}, client)
    args = {
        "initialize": [], "update": [{"turn_id": "answer-1", "text": "An answer."}],
        "refine": [deepcopy(session["lookups"][0]["chunks"])], "strategy": [],
    }[operation]
    before = deepcopy(session)
    getattr(provider, operation)(session, *args)
    payload = json.loads(client.calls[0]["contents"])
    assert len(payload["retrieved_passages"]) == 2
    assert all(client.calls[0]["contents"].count(p["text"]) == 1 for p in payload["retrieved_passages"])
    assert "preview" not in payload["investigation"]["pending"]
    assert "ORIGINAL_PENDING_ONLY" in client.calls[0]["contents"]
    assert "DUPLICATE_PREVIEW_MARKER" not in client.calls[0]["contents"]
    assert session == before
