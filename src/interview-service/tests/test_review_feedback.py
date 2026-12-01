"""Offline representation/transport checks; no semantic correctness claim."""

from copy import deepcopy

import pytest
from pydantic import ValidationError
from test_review_batching_integration import BatchReasoner, assert_quarantined, pending_review

from interviewer.consequential_review import validate_review_checks
from interviewer.models import InformationRequirement, InquiryTarget
from interviewer.review_feedback import (
    project_review_feedback,
    review_field_contract,
    review_obligation_contract,
)


def requirement_obligation(coverage):
    return {
        "obligation_id": "review:requirement-1", "record_id": "requirement-1",
        "kind": "requirement", "before": {"coverage": "unexplored"},
        "after": {"coverage": coverage,
                  "linked_claim_ids": ["claim-current", "claim-history", "claim-absent"]},
        "asserted_coverage": coverage, "requires_dependency_resolution": False,
        "evidence": [{"claim_id": "claim-current", "active": True},
                     {"claim_id": "claim-history", "active": False},
                     {"claim_id": "claim-context", "active": True}],
    }


@pytest.mark.parametrize("coverage,sufficiency", [
    ("captured", "sufficient"), ("unavailable", "unavailable"),
])
def test_requirement_guidance_matches_current_linked_citation_gate(coverage, sufficiency):
    obligation = requirement_obligation(coverage)
    before = deepcopy(obligation)
    guidance = review_obligation_contract(obligation)
    rules = guidance["if_verdict_pass"]
    assert rules["evidence_sufficiency_required_value"] == sufficiency
    assert rules["evidence_ids"]["allowed_current_linked_claim_ids"] == ["claim-current"]
    assert rules["evidence_ids"]["must_be_nonempty"]
    check = {"obligation_id": obligation["obligation_id"], "verdict": "pass",
             "explanation": "Synthetic independent source judgment.",
             "evidence_sufficiency": sufficiency, "evidence_ids": ["claim-current"]}
    known = {"claim-current", "claim-history", "claim-context", "claim-absent"}
    assert validate_review_checks([obligation], {"checks": [check]}, known) == []
    for citations in ([], ["claim-history"], ["claim-context"], ["claim-absent"]):
        errors = validate_review_checks([obligation], {"checks": [{**check, "evidence_ids": citations}]}, known)
        assert any("current evidence linked" in error["issue"] for error in errors)
    guidance["if_verdict_pass"]["evidence_ids"]["allowed_current_linked_claim_ids"].clear()
    assert obligation == before


def test_requirement_guidance_reports_empty_eligible_set_and_does_not_relabel_missing_evidence():
    obligation = requirement_obligation("captured")
    obligation["after"]["linked_claim_ids"] = ["claim-history"]
    rules = review_obligation_contract(obligation)["if_verdict_pass"]
    assert rules["evidence_ids"]["allowed_current_linked_claim_ids"] == []
    assert rules["evidence_sufficiency_required_value"] == "sufficient"
    objection = {"obligation_id": obligation["obligation_id"], "verdict": "revise",
                 "explanation": "Historical evidence does not establish current capability.",
                 "remaining_gap": "Keep current capability unresolved.",
                 "evidence_sufficiency": "partial", "evidence_ids": ["claim-history"]}
    errors = validate_review_checks([obligation], {"checks": [objection]}, {"claim-history"})
    assert len(errors) == 1 and errors[0]["kind"] == "judgment"
    assert errors[0]["required_change"] == objection["remaining_gap"]


@pytest.mark.parametrize("coverage", ["unexplored", "partial", "not_applicable"])
def test_other_requirement_coverage_does_not_invent_current_citation_gate(coverage):
    rules = review_obligation_contract(requirement_obligation(coverage))["if_verdict_pass"]
    assert "evidence_ids" not in rules
    assert rules.get("evidence_sufficiency_required_value") == (
        "not_applicable" if coverage == "not_applicable" else None
    )


@pytest.mark.parametrize("changed,dependent,historical,allowed", [
    (False, True, False, ["retained_with_reason"]),
    (False, False, False, ["retained_with_reason", "not_applicable"]),
    (False, False, True, ["retained_with_reason", "not_applicable"]),
    (True, False, False, ["corrected", "retained_with_reason", "not_applicable"]),
])
def test_correction_guidance_matches_gate_without_forcing_archival_retention(
    changed, dependent, historical, allowed
):
    obligation = {"obligation_id": "review:claim-1", "record_id": "claim-1", "kind": "claim",
                  "before": {"text": "Earlier assertion"},
                  "after": {"text": "Corrected assertion" if changed else "Earlier assertion"},
                  "requires_dependency_resolution": dependent,
                  "historical_only": historical, "evidence": []}
    guidance = review_obligation_contract(obligation)
    assert guidance["if_verdict_pass"]["correction_resolution_allowed_values"] == allowed
    assert ("historical_only" in guidance) == historical
    for resolution in ("corrected", "retained_with_reason", "not_applicable"):
        check = {"obligation_id": obligation["obligation_id"], "verdict": "pass",
                 "explanation": "Synthetic preservation judgment.", "correction_resolution": resolution}
        errors = validate_review_checks([obligation], {"checks": [check]}, set())
        assert bool(errors) == (resolution not in allowed)


def test_field_guidance_matches_real_schemas_and_keeps_unavailable_on_requirements_only():
    guidance = review_field_contract()
    target = dict(target_id="target-1", case_specific_question="What is known?",
                  criterion_ids=[], condition_ids=[], materiality_reason="Material unknown",
                  resolution_contract={"information_requirements": [], "adequacy_checks": []})
    assert guidance["target.coverage"] == InquiryTarget.model_json_schema()["properties"]["coverage"]["enum"]
    assert guidance["requirement.coverage"] == InformationRequirement.model_json_schema()["properties"]["coverage"]["enum"]
    assert "unavailable" not in guidance["target.coverage"]
    assert "unavailable" in guidance["requirement.coverage"]
    with pytest.raises(ValidationError):
        InquiryTarget(**target, coverage="unavailable")
    assert InquiryTarget(**target, coverage="partial").coverage == "partial"
    assert InformationRequirement(requirement_id="r1", information_need="Measured effort",
                                  condition_ids=[], coverage="unavailable").coverage == "unavailable"
    assert "personally absent" in guidance["parking_meaning"]
    assert "An unasked topic alone does not establish inability" in guidance["parking_meaning"]


def test_projection_removes_only_exact_duplicates_across_issue_arrays_without_touching_raw():
    issue = {"record_id": "target-1", "obligation_id": "o1", "issue": "Unsupported",
             "required_change": "Keep unknown"}
    other_record = {**issue, "record_id": "target-2"}
    other_obligation = {**issue, "obligation_id": "o2"}
    other_text = {**issue, "required_change": "Keep the observation unknown"}
    raw = {"verdict": "revise", "summary": "Do not override this opinion",
           "issues": [issue, deepcopy(issue), other_record],
           "additional_issues": [deepcopy(issue), other_obligation, other_text],
           "checks": [{"obligation_id": "o1", "verdict": "revise"},
                      {"obligation_id": "o2", "verdict": "revise"}]}
    before = deepcopy(raw)
    projected = project_review_feedback(raw)
    assert projected["issues"] == [issue, other_record]
    assert projected["additional_issues"] == [other_obligation, other_text]
    assert projected["checks"] == raw["checks"]
    assert projected["exact_duplicate_issue_entries_omitted"] == 2
    assert projected["verdict"] == "revise"
    projected["issues"][0]["issue"] = "Changed copy"
    assert raw == before


@pytest.mark.parametrize("required_change", [
    "Set target.coverage to unavailable",  # illegal prose is NOT silently ignored
    "Keep target.coverage partial and its unresolved evidence explicit",
])
def test_field_guidance_does_not_override_or_keyword_filter_review_rejection(controller, required_change):
    def reject(number, review, proposal):
        review["verdict"] = "revise"
        review["issues"] = [{"record_id": proposal["review_obligations"][0]["record_id"],
                             "issue": "Synthetic coverage objection", "required_change": required_change}]

    _, provider, engine, state = pending_review(controller, BatchReasoner(reject))
    engine.review(state)
    raw = deepcopy(state["investigation"]["pending"]["review"])
    engine.validate_review(state)
    while state["recovery_stage"] == "investigate_review":
        engine.review(state)
        engine.validate_review(state)
    assert state["recovery_stage"] == "investigate_repair"
    assert_quarantined(state)
    assert state["investigation"]["pending"]["review_batches"]["attempts"][0]["review"] == raw
    assert provider.calls[0] == "initialize"
    assert set(provider.calls[1:]) == {"review"}
