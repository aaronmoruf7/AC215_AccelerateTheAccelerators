"""Lossless context and coherent repair namespaces; no live/model calls."""

import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from interviewer.google_provider import _google_json_schema
from interviewer.investigation_models import EvidenceReview
from interviewer.investigation_provider import (
    InvestigationProvider,
    _compact_records,
    _repair_reference_map,
)
from interviewer.models import StatePatch, UpdateBundle
from interviewer.ports import ProviderError
from interviewer.review_feedback import review_obligation_contract


def expand(payload):
    """Independent decoder proves no field/evidence is lost by shared records."""
    records = payload.get("context_records", {})

    def visit(value, stack=()):
        if isinstance(value, dict):
            if set(value) == {"context_ref"}:
                ref = value["context_ref"]
                assert ref not in stack
                return visit(records[ref], (*stack, ref))
            return {key: visit(item, stack) for key, item in value.items()}
        if isinstance(value, list):
            return [visit(item, stack) for item in value]
        return value

    return visit({key: value for key, value in payload.items()
                  if key not in {"context_records", "context_encoding"}})


def test_shared_records_roundtrip_keeps_different_versions_of_same_id_and_exact_text():
    before = {"condition_id": "existing", "status": "unknown", "interpretation": "Before " * 100}
    after = {**before, "status": "challenged", "interpretation": "Different after " * 100}
    value = {"preview": [after] * 4, "obligations": [{"before": before, "after": after}] * 4,
             "evidence": [{"claim_id": "source", "quote": 'Exact "quote"\n源 text ' * 100}] * 3}
    original = deepcopy(value)
    packed = _compact_records(value)
    assert expand(packed) == original
    assert value == original
    assert len(json.dumps(packed)) < len(json.dumps(value)) * 0.7
    assert len(packed["context_records"]) == 3


@pytest.fixture
def repair_session():
    quote = "No renewal discussion yet. Literal claim_unaccepted appears in this source."
    claim = {"claim_id": "new:renewal", "statement": "No renewal discussion yet.",
             "quote": quote, "source_id": "application", "source_type": "application",
             "condition_ids": [], "supersedes": [], "period": None, "units": None,
             "provenance": "founder_reported_unverified"}
    original = UpdateBundle(patch=StatePatch(claims=[claim])).model_dump()
    canonical = deepcopy(original)
    canonical["patch"]["claims"][0]["claim_id"] = "claim_unaccepted"
    evidence = {**canonical["patch"]["claims"][0], "active": True}
    obligations = [{"obligation_id": f"review:{i}", "kind": "claim", "record_id": "claim_unaccepted",
                    "field_path": "record", "before": None, "after": canonical["patch"]["claims"][0],
                    "evidence": [deepcopy(evidence)], "related_record_ids": ["condition_accepted"],
                    "trigger_claim_ids": ["claim_unaccepted"], "requires_dependency_resolution": False,
                    "review_question": "Does the claim retain source meaning?"} for i in range(4)]
    pending = {"kind": "initialize", "bundle": original, "accepted": canonical,
               "preview": {"venture": {"claims": canonical["patch"]["claims"]}},
               "review_obligations": obligations,
               "requirement_assessment": {"requirements": [{"requirement_id": "requirement_accepted",
                   "evidence_ids": ["claim_unaccepted"], "sufficiency": "unavailable",
                   "observed_evidence": "The reported omission (claim_unaccepted) leaves intent unknown."}]},
               "review": {"checks": [{"obligation_id": "review:0", "verdict": "revise",
                                           "evidence_ids": ["claim_unaccepted"], "explanation": "Check claim_unaccepted."},
                                          {"obligation_id": "review:1", "verdict": "pass"}]}}
    prompts = Path(__file__).resolve().parents[1] / "prompts"
    return {"session_id": "session-test", "revision": 18, "application": quote,
            "team_context": "Exact team text.", "transcript": [{"role": "founder", "turn_id": "answer-1",
                                                                    "text": "Exact answer is not changed."}],
            "venture": {"claims": [], "conditions": [{"condition_id": "condition_accepted"}]},
            "plan": {"targets": []}, "context_graph": {"nodes": [], "edges": []}, "lookups": [],
            "runtime_snapshot": {"updater_model": "pinned-updater", "planner_model": "pinned-planner",
                                 "investigation_review_contract": "consequential_v1"},
            "prompts_snapshot": {p.name: p.read_text() for p in prompts.glob("investigation_*.txt")},
            "investigation": {"pending": pending, "phase": "propose", "budget": {"calls": 7},
                "limits": {"calls": 24}, "review_feedback": {"verdict": "revise", "issues": [{
                    "record_id": "claim_unaccepted", "issue": "Check claim_unaccepted against condition_accepted.",
                    "required_change": "Retain the source's actual uncertainty."}]},
                "events": [{"kind": "review", "data": {"verdict": "revise", "checks": pending["review"]["checks"],
                    "summary": "OLD_REVIEW_BODY_MUST_NOT_REPEAT", "issues": []}}]}}


def capture(session, operation):
    calls = []
    result = EvidenceReview(verdict="accept", summary="Capture only") if operation == "review" else UpdateBundle(patch=StatePatch())
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: (
        calls.append(kw) or SimpleNamespace(parsed=result, candidates=[], usage_metadata=None))))
    provider = InvestigationProvider({}, client)
    if operation == "review":
        pending = session["investigation"]["pending"]
        provider.review(session, {"kind": pending["kind"], "bundle": pending["accepted"],
                                  **{key: pending[key] for key in ("preview", "review_obligations", "requirement_assessment")}})
    else:
        provider.initialize(session)
    return json.loads(calls[0]["contents"]), calls[0], provider


def test_repair_retains_original_bundle_all_obligations_and_rebinds_only_unaccepted_ids(repair_session):
    original = deepcopy(repair_session)
    payload, call, provider = capture(repair_session, "initialize")
    decoded = expand(payload)
    pending = decoded["investigation"]["pending"]
    assert pending["bundle"] == original["investigation"]["pending"]["bundle"]
    assert len(pending["review_obligations"]) == 4
    assert [o["obligation_id"] for o in pending["review_obligations"]] == [f"review:{i}" for i in range(4)]
    for obligation in pending["review_obligations"]:
        assert obligation["record_id"] == "new:renewal"
        assert obligation["after"]["claim_id"] == "new:renewal"
        assert obligation["evidence_ids"] == ["new:renewal"]
        assert obligation["related_record_ids"] == ["condition_accepted"]
    assert decoded["repair_evidence"][0]["quote"] == original["application"]
    assert decoded["repair_evidence"][0]["active"] is True
    assert decoded["repair_evidence"][0]["provenance"] == "founder_reported_unverified"
    assert decoded["application"] == original["application"]
    assert decoded["team_context"] == original["team_context"]
    assert decoded["transcript"] == original["transcript"]
    feedback = decoded["investigation"]["review_feedback"]
    assert feedback["issues"][0]["issue"] == "Check new:renewal against condition_accepted."
    assert feedback["checks"][0]["evidence_ids"] == ["new:renewal"]
    assert feedback["passed_checks_omitted"] == 1
    assert "OLD_REVIEW_BODY_MUST_NOT_REPEAT" not in call["contents"]
    assert pending["requirement_assessment"]["requirements"][0]["observed_evidence"] == (
        "The reported omission (new:renewal) leaves intent unknown.")
    assert decoded["investigation"]["budget"] == original["investigation"]["budget"]
    assert decoded["investigation"]["limits"] == original["investigation"]["limits"]
    assert call["config"]["response_json_schema"] == _google_json_schema(UpdateBundle)
    assert call["config"]["system_instruction"] == original["prompts_snapshot"]["investigation_common.txt"] + "\n\n" + original["prompts_snapshot"]["investigation_initialize.txt"]
    assert provider.last_call["context_record_count"] > 0
    assert repair_session == original


def test_review_roundtrip_preserves_canonical_preview_every_obligation_and_full_cited_passage(repair_session):
    passage = {"chunk_id": "cited", "text": "Exact public context. " + "a" * 7000,
               "scope": "shared_knowledge", "original_or_derived": "original"}
    repair_session["lookups"] = [{"chunks": [passage]}]
    pending = repair_session["investigation"]["pending"]
    pending["preview"]["context_graph"] = {"nodes": [{"node_id": "node-new", "source_chunk_ids": ["cited"]}]}
    original = deepcopy(repair_session)
    payload, call, _ = capture(repair_session, "review")
    decoded = expand(payload)
    assert decoded["proposal"]["preview"] == original["investigation"]["pending"]["preview"]
    assert decoded["proposal"]["requirement_assessment"] == pending["requirement_assessment"]
    for expected, actual in zip(pending["review_obligations"], decoded["proposal"]["review_obligations"], strict=True):
        assert {k: v for k, v in actual.items() if k not in {"evidence_ids", "response_contract"}} == {k: v for k, v in expected.items() if k != "evidence"}
        assert actual["response_contract"] == review_obligation_contract(expected)
        assert actual["evidence_ids"] == ["claim_unaccepted"]
    assert decoded["review_evidence"] == pending["review_obligations"][0]["evidence"]
    assert decoded["retrieved_passages"][0]["text"] == passage["text"]
    assert call["contents"].count(passage["text"]) == 1
    assert decoded["application"] == original["application"]
    assert decoded["transcript"] == original["transcript"]
    assert decoded["investigation"]["pending"] is None
    assert decoded["investigation"]["review_feedback"] is None
    assert "unasked/unreported" in decoded["review_contract"]["instruction"]
    assert call["config"]["response_json_schema"] == _google_json_schema(EvidenceReview)
    assert repair_session == original


@pytest.mark.parametrize("defect", ["changed_content", "different_shape", "accepted_collision", "ambiguous_mapping"])
def test_unproven_repair_mapping_fails_closed_before_transport(repair_session, defect):
    pending = repair_session["investigation"]["pending"]
    canonical = pending["accepted"]["patch"]["claims"][0]
    if defect == "changed_content":
        canonical["statement"] = "Different meaning"
    elif defect == "different_shape":
        pending["accepted"]["patch"]["claims"] = []
    elif defect == "accepted_collision":
        repair_session["venture"]["claims"] = [{"claim_id": "claim_unaccepted"}]
    else:
        second = deepcopy(pending["bundle"]["patch"]["claims"][0])
        second["claim_id"] = "new:other"
        pending["bundle"]["patch"]["claims"].append(second)
        pending["accepted"]["patch"]["claims"].append(deepcopy(canonical))
    calls = []
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: calls.append(kw)))
    original = deepcopy(repair_session)
    with pytest.raises(ProviderError, match="unique repair"):
        InvestigationProvider({}, client).initialize(repair_session)
    assert not calls
    assert repair_session == original


def test_repair_mapping_is_not_derived_from_similar_labels(repair_session):
    pending = repair_session["investigation"]["pending"]
    assert _repair_reference_map(repair_session, pending) == {"claim_unaccepted": "new:renewal"}
    pending.pop("accepted")
    assert _repair_reference_map(repair_session, pending) == {}


@pytest.mark.parametrize("operation", ["review", "initialize"])
def test_review_and_repair_receive_field_guidance_without_changing_wire_schema_or_raw_feedback(repair_session, operation):
    feedback = repair_session["investigation"]["review_feedback"]
    original_issue = deepcopy(feedback["issues"][0])
    feedback["issues"].append(deepcopy(original_issue))
    feedback["additional_issues"] = [deepcopy(original_issue)]
    before = deepcopy(repair_session)
    payload, call, _ = capture(repair_session, operation)
    decoded = expand(payload)
    contract = decoded["review_contract" if operation == "review" else "repair_context"]["field_contract"]
    assert "unavailable" not in contract["target.coverage"]
    assert "unavailable" in contract["requirement.coverage"]
    if operation == "initialize":
        projected = decoded["investigation"]["review_feedback"]
        assert len(projected["issues"]) == 1
        assert projected["additional_issues"] == []
        assert projected["exact_duplicate_issue_entries_omitted"] == 2
        assert len(decoded["investigation"]["pending"]["review_obligations"]) == 4
    assert repair_session == before
    assert call["config"]["response_json_schema"] == _google_json_schema(
        EvidenceReview if operation == "review" else UpdateBundle)
