"""Offline representation/transport checks; no semantic correctness claim."""

from copy import deepcopy

import pytest
from pydantic import ValidationError
from test_review_batching_integration import BatchReasoner, assert_quarantined, pending_review

from interviewer.models import InformationRequirement, InquiryTarget
from interviewer.review_feedback import project_review_feedback, review_field_contract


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
