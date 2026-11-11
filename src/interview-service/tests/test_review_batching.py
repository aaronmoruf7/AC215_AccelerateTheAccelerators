"""Pure batch contracts and fake transport: no model calls or credentials."""
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from interviewer.investigation_models import EvidenceReview
from interviewer.investigation_provider import InvestigationProvider
from interviewer.review_batching import (
    aggregate_rejection,
    aggregate_reviews,
    batch_obligations,
    batch_scope,
    create_review_batches,
)


def pending(count=5, size=2):
    claim = {"claim_id": "claim-1", "quote": "Exact founder words.",
             "source_id": "application", "source_type": "application",
             "provenance": "founder_reported_unverified", "active": True}
    result = {"kind": "initialize", "accepted": {"patch": {}},
              "preview": {"venture": {"claims": [claim]}, "plan": {"targets": []}},
              "review_obligations": [{"obligation_id": f"o{i}", "record_id": f"c{i}",
                  "kind": "condition", "before": None, "after": {"condition_id": f"c{i}"},
                  "evidence": [deepcopy(claim)], "requires_dependency_resolution": False}
                  for i in range(count)]}
    result["review_batches"] = create_review_batches(result, size)
    return result


def review(obligations, *, reject=False):
    return EvidenceReview(verdict="revise" if reject else "accept", summary="Fixture judgment",
        issues=[{"record_id": row["record_id"], "issue": f"Concern {row['record_id']}",
                 "required_change": "Preserve the uncertainty"} for row in obligations] if reject else [],
        checks=[{"obligation_id": row["obligation_id"], "verdict": "pass",
                 "evidence_ids": ["claim-1"], "explanation": "Fixture judgment only"} for row in obligations]
    ).model_dump()


def fill(value, *, reject=False):
    plan = value["review_batches"]
    for index in range(len(plan["obligation_groups"])):
        plan["results"].append({"batch_index": index, "call_index": index,
                                "review": review(batch_obligations(value, index), reject=reject)})


def test_partition_is_stable_complete_and_does_not_mutate_original_records():
    value = pending()
    original = deepcopy(value)
    assert value["review_batches"]["obligation_groups"] == [["o0", "o1"], ["o2", "o3"], ["o4"]]
    assert batch_scope(value, 2)["total_obligation_count"] == 5
    selected = batch_obligations(value, 0)
    selected[0]["evidence"][0]["quote"] = "changed copy"
    assert value == original


@pytest.mark.parametrize("key", ["accepted", "preview", "review_obligations", "requirement_assessment"])
def test_saved_partition_cannot_be_reused_for_changed_proposal(key):
    value = pending()
    value[key] = {"changed": True}
    with pytest.raises(ValueError, match="different proposal"):
        batch_obligations(value, 0)


@pytest.mark.parametrize("fault", ["missing_batch", "duplicate_batch", "missing_check", "duplicate_check", "foreign_check"])
def test_aggregate_requires_every_original_check_exactly_once(fault):
    value = pending()
    fill(value)
    results = value["review_batches"]["results"]
    if fault == "missing_batch":
        results.pop()
    elif fault == "duplicate_batch":
        results[1] = deepcopy(results[0])
    elif fault == "missing_check":
        results[0]["review"]["checks"].pop()
    elif fault == "duplicate_check":
        results[0]["review"]["checks"].append(deepcopy(results[0]["review"]["checks"][0]))
    else:
        results[0]["review"]["checks"][0]["obligation_id"] = "outside"
    with pytest.raises(ValueError):
        aggregate_reviews(value)


def test_aggregate_retains_all_checks_and_raw_issues_while_capping_schema_summary():
    value = pending(12, 4)
    fill(value, reject=True)
    original = deepcopy(value)
    result = aggregate_reviews(value)
    assert result["verdict"] == "revise"
    assert len(result["checks"]) == 12
    assert len(result["issues"]) == 8
    assert sum(len(row["review"]["issues"]) for row in value["review_batches"]["results"]) == 12
    assert value == original


def test_partial_rejection_preserves_previous_and_current_objections_without_allowing_accept():
    value = pending()
    first = review(batch_obligations(value, 0), reject=True)
    value["review_batches"]["results"].append({"batch_index": 0, "call_index": 0, "review": first})
    second = review(batch_obligations(value, 1), reject=True)
    second["checks"] = []
    result = aggregate_rejection(value, second, [])
    assert result["verdict"] == "revise"
    assert len(result["issues"]) == 4
    assert result["checks"] == first["checks"]
    with pytest.raises(ValueError):
        aggregate_reviews(value)


def test_provider_scope_preserves_full_states_evidence_and_medium_role():
    value = pending()
    prompts = Path(__file__).resolve().parents[1] / "prompts"
    state = {"session_id": "session-1", "revision": 5, "application": "Exact founder words.",
             "team_context": "", "venture": {"claims": [], "business": [{"name": "stage", "value": "old accepted state"}]},
             "plan": {"targets": []}, "lookups": [],
             "runtime_snapshot": {"updater_model": "updater", "planner_model": "planner",
                 "reasoning_effort": "medium", "investigation_review_contract": "consequential_v1"},
             "prompts_snapshot": {p.name: p.read_text() for p in prompts.glob("investigation_*.txt")},
             "investigation": {"pending": value, "events": [], "research": []}}
    proposal = {"kind": value["kind"], "bundle": value["accepted"], "preview": value["preview"],
                "review_obligations": batch_obligations(value, 1), "review_scope": batch_scope(value, 1)}
    before = deepcopy((state, proposal))
    calls = []
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: calls.append(kw) or SimpleNamespace(
        parsed=review(proposal["review_obligations"]), candidates=[], usage_metadata=None)))
    provider = InvestigationProvider({}, client)
    provider.review(state, proposal)
    wire = json.loads(calls[0]["contents"])
    records = wire.get("context_records", {})
    def expand(item):
        if isinstance(item, dict):
            if set(item) == {"context_ref"}:
                return expand(records[item["context_ref"]])
            return {k: expand(v) for k, v in item.items()}
        return [expand(v) for v in item] if isinstance(item, list) else item
    payload = expand(wire)
    assert payload["accepted_state"]["venture"] == state["venture"]
    assert payload["proposal"]["preview"] == proposal["preview"]
    assert [x["obligation_id"] for x in payload["proposal"]["review_obligations"]] == ["o2", "o3"]
    assert payload["review_evidence"][0]["quote"] == state["application"]
    assert payload["review_contract"]["scope"]["batch_count"] == 3
    assert calls[0]["config"]["thinking_config"]["thinking_level"] == "MEDIUM"
    assert provider.last_call["review_batch_index"] == 1
    assert provider.last_call["review_total_obligation_count"] == 5
    assert len(calls) == 1 and (state, proposal) == before
