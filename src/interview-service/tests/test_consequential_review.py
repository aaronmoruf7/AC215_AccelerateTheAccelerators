"""Consequential review is deterministic coverage, never a semantic keyword gate."""

from copy import deepcopy

import pytest

from interviewer.consequential_review import (
    OPPORTUNITY_FIELDS,
    build_review_obligations,
    validate_review_checks,
)
from interviewer.investigation_models import EvidenceReview, LegacyEvidenceReview, ReviewCheck


@pytest.fixture
def state():
    claim = {
        "claim_id": "claim-old",
        "statement": "Reuse might reduce cost.",
        "quote": "We believe reuse might reduce cost.",
        "source_id": "application",
        "source_type": "application",
        "provenance": "founder_reported_unverified",
        "condition_ids": ["condition-1"],
        "supersedes": [],
    }
    requirement = {
        "requirement_id": "requirement-1",
        "information_need": "A concrete response to a price offer.",
        "condition_ids": ["condition-1"],
        "acceptable_evidence_forms": ["A buyer's response at a stated price"],
        "coverage": "unexplored",
        "linked_claim_ids": [],
    }
    return {
        "session_id": "session-1",
        "venture": {
            "claims": [claim],
            "conditions": [
                {
                    "condition_id": "condition-1",
                    "proposition": "Buyers accept a price offer.",
                    "status": "unknown",
                    "claim_ids": ["claim-old"],
                    "interpretation": "Unknown.",
                }
            ],
            "hypotheses": [
                {
                    "hypothesis_id": "hypothesis-1",
                    "mechanism": "Reuse may reduce delivery cost.",
                    "condition_ids": ["condition-1"],
                    "supporting_claim_ids": ["claim-old"],
                    "challenging_claim_ids": [],
                    "status": "conditional",
                }
            ],
            "opportunity_paths": [
                {
                    "opportunity_id": "opportunity-1",
                    **{field: f"Proposed {field}" for field in OPPORTUNITY_FIELDS},
                    "condition_ids": ["condition-1"],
                    "claim_ids": ["claim-old"],
                }
            ],
            "business": [
                {
                    "name": "product",
                    "value": "Prototype",
                    "basis": "reported",
                    "claim_ids": ["claim-old"],
                }
            ],
            "classifications": [],
        },
        "plan": {
            "targets": [
                {
                    "target_id": "target-1",
                    "case_specific_question": "Will a buyer accept a price?",
                    "condition_ids": ["condition-1"],
                    "hypothesis_ids": ["hypothesis-1"],
                    "criterion_ids": ["criterion-1"],
                    "coverage": "unexplored",
                    "disposition": "active",
                    "disposition_reason": "Missing response.",
                    "remaining_gaps": ["No price offered"],
                    "resolution_contract": {
                        "contract_version": 1,
                        "information_requirements": [requirement],
                    },
                }
            ]
        },
        "criterion_map": [
            {
                "criterion_id": "criterion-1",
                "target_ids": ["target-1"],
                "condition_ids": ["condition-1"],
                "claim_ids": ["claim-old"],
                "interpretation": "Unknown.",
            }
        ],
        "context_graph": {"nodes": [], "edges": []},
    }


def proposed(state, *, correction=True):
    result = deepcopy(state)
    result["venture"]["claims"].append(
        {
            "claim_id": "claim-new",
            "statement": "No reusable engine exists.",
            "quote": "We have only the prototype, not a reusable engine.",
            "source_id": "answer-1",
            "source_type": "interview",
            "provenance": "founder_reported_unverified",
            "condition_ids": ["condition-1"],
            "supersedes": ["claim-old"] if correction else [],
        }
    )
    result["venture"]["conditions"][0]["interpretation"] = (
        "Only a prototype exists; demand remains unknown."
    )
    result["venture"]["conditions"][0]["claim_ids"] = ["claim-new"]
    return {"kind": "update", "bundle": {"patch": {}}, "preview": result}


def pass_checks(obligations):
    checks = []
    for obligation in obligations:
        coverage = obligation.get("asserted_coverage")
        checks.append(
            {
                "obligation_id": obligation["obligation_id"],
                "verdict": "pass",
                "explanation": "The representation preserves uncertainty at the stated scope.",
                "evidence_ids": [],
                "remaining_gap": "Underlying outcome remains unmeasured.",
                "evidence_sufficiency": {
                    "captured": "sufficient",
                    "unavailable": "unavailable",
                    "not_applicable": "not_applicable",
                }.get(coverage, "not_assessed"),
                "correction_resolution": "retained_with_reason"
                if obligation["requires_dependency_resolution"]
                else "not_applicable",
            }
        )
    return {"verdict": "accept", "issues": [], "checks": checks}


def requirement_case(state, coverage):
    after = deepcopy(state)
    requirement = after["plan"]["targets"][0]["resolution_contract"]["information_requirements"][0]
    requirement.update(coverage=coverage, linked_claim_ids=["claim-old"])
    obligations = build_review_obligations(
        state, {"kind": "update", "bundle": {}, "preview": after}
    )
    review = pass_checks(obligations)
    check = next(
        c
        for c in review["checks"]
        if next(o for o in obligations if o["obligation_id"] == c["obligation_id"])["kind"]
        == "requirement"
    )
    check["evidence_ids"] = ["claim-old"]
    return obligations, review, check


def test_corrected_claim_reaches_unchanged_capability_and_summaries(state):
    proposal = proposed(state)
    original = deepcopy((state, proposal))
    obligations = build_review_obligations(state, proposal)
    capability = next(o for o in obligations if o["field_path"] == "accumulated_capabilities")
    assert capability["change_type"] == "dependency_impact"
    assert capability["requires_dependency_resolution"]
    assert capability["trigger_claim_ids"] == ["claim-new"]
    assert capability["before"] == capability["after"]
    assert {r["claim_id"]: r["active"] for r in capability["evidence"]} == {
        "claim-new": True,
        "claim-old": False,
    }
    assert (
        next(r for r in capability["evidence"] if r["claim_id"] == "claim-new")["quote"]
        == "We have only the prototype, not a reusable engine."
    )
    assert {o["record_id"] for o in obligations} >= {
        "condition-1",
        "hypothesis-1",
        "criterion-1",
        "target-1",
        "requirement-1",
    }
    assert len(obligations) < 30
    assert (state, proposal) == original
    assert obligations == build_review_obligations(state, proposal)


def test_new_linked_claim_without_supersession_still_reviews_stale_dependencies(state):
    obligations = build_review_obligations(state, proposed(state, correction=False))
    assert any(
        o["record_id"] == "opportunity-1" and o["requires_dependency_resolution"]
        for o in obligations
    )
    assert all(e["active"] for o in obligations for e in o["evidence"])


def test_correction_follows_old_claim_condition_links_when_new_links_empty(state):
    proposal = proposed(state)
    proposal["preview"]["venture"]["claims"][-1]["condition_ids"] = []
    obligations = build_review_obligations(state, proposal)
    assert any(
        o["field_path"] == "accumulated_capabilities"
        and o["trigger_claim_ids"] == ["claim-new"]
        and o["requires_dependency_resolution"]
        for o in obligations
    )


def test_superseded_claim_is_archival_not_current_fact_retention(state):
    obligations = build_review_obligations(state, proposed(state))
    historical = next(o for o in obligations if o["record_id"] == "claim-old")
    assert historical["historical_only"] is True
    assert historical["requires_dependency_resolution"] is False
    review = pass_checks(obligations)
    check = next(c for c in review["checks"] if c["obligation_id"] == historical["obligation_id"])
    check["correction_resolution"] = "not_applicable"
    assert validate_review_checks(obligations, review, {"claim-old", "claim-new"}) == []


def test_no_change_produces_no_checks(state):
    assert (
        build_review_obligations(
            state, {"kind": "refine", "bundle": {}, "preview": deepcopy(state)}
        )
        == []
    )


def test_opportunity_evidence_link_change_reviews_unchanged_fields(state):
    after = deepcopy(state)
    after["venture"]["opportunity_paths"][0]["claim_ids"] = []
    obligations = build_review_obligations(
        state, {"kind": "refine", "bundle": {}, "preview": after}
    )
    assert {o["field_path"] for o in obligations} == set(OPPORTUNITY_FIELDS)
    assert all(o["requires_dependency_resolution"] for o in obligations)


def test_shared_criterion_does_not_flood_unrelated_targets(state):
    extra = deepcopy(state["plan"]["targets"][0])
    extra.update(target_id="unrelated-target", condition_ids=[], hypothesis_ids=[])
    extra["resolution_contract"]["information_requirements"] = []
    state["plan"]["targets"].append(extra)
    state["criterion_map"][0]["target_ids"].append("unrelated-target")
    obligations = build_review_obligations(state, proposed(state))
    assert "unrelated-target" not in {o["record_id"] for o in obligations}


def test_requirement_definition_change_and_target_disposition_are_checked(state):
    after = deepcopy(state)
    target = after["plan"]["targets"][0]
    target.update(disposition="parked", disposition_reason="needs_external_evidence")
    target["resolution_contract"]["contract_version"] = 2
    target["resolution_contract"]["information_requirements"][0]["information_need"] = (
        "Whether a price was offered."
    )
    obligations = build_review_obligations(
        state, {"kind": "update", "bundle": {}, "preview": after}
    )
    assert {o["kind"] for o in obligations} == {"requirement", "target"}
    req = next(o for o in obligations if o["kind"] == "requirement")
    assert req["before"]["information_need"] != req["after"]["information_need"]


def test_new_business_context_classification_and_assessment_are_not_omitted(state):
    after = deepcopy(state)
    after["venture"]["business"][0]["value"] = "Production platform"
    after["venture"]["classifications"] = [
        {"label": "SaaS", "confidence": "tentative", "basis": "Model interpretation"}
    ]
    after["context_graph"] = {
        "nodes": [
            {
                "node_id": "node-1",
                "text": "A sourced context assertion.",
                "source_chunk_ids": ["passage-1"],
            }
        ],
        "edges": [
            {
                "edge_id": "edge-1",
                "source_id": "node-1",
                "target_id": "condition-1",
                "relation": "informs_interpretation",
                "qualification": "General context only.",
            }
        ],
    }
    after["assessment"] = {
        "turn_id": "answer-1",
        "claim_ids": ["claim-old"],
        "target_ids": ["target-1"],
    }
    obligations = build_review_obligations(
        state, {"kind": "update", "bundle": {}, "preview": after}
    )
    assert {o["kind"] for o in obligations} >= {
        "business",
        "context",
        "context_edge",
        "classification",
        "assessment",
    }


def test_strategy_is_one_exact_action_obligation(state):
    decision = {
        "action": "ask",
        "rationale": "Investigate",
        "condition_ids": ["condition-1"],
        "target_ids": ["target-1"],
        "candidate": {"text": "What happened?"},
    }
    obligations = build_review_obligations(
        state, {"kind": "strategy", "bundle": decision, "preview": None}
    )
    assert len(obligations) == 1
    assert obligations[0]["after"] == decision
    assert obligations[0]["evidence"][0]["claim_id"] == "claim-old"


def test_missing_preview_or_unknown_kind_rejected(state):
    with pytest.raises(ValueError, match="preview"):
        build_review_obligations(state, {"kind": "update", "bundle": {}})
    with pytest.raises(ValueError, match="Unknown"):
        build_review_obligations(state, {"kind": "other"})


@pytest.mark.parametrize(
    "coverage,sufficiency",
    [
        ("captured", "sufficient"),
        ("unavailable", "unavailable"),
        ("not_applicable", "not_applicable"),
    ],
)
def test_honest_coverage_can_pass_independent_of_business_direction(state, coverage, sufficiency):
    obligations, review, check = requirement_case(state, coverage)
    check["evidence_sufficiency"] = sufficiency
    assert validate_review_checks(obligations, review, {"claim-old"}) == []


def test_false_capture_is_proposal_judgment_not_pressure_to_change_review(state):
    obligations, review, check = requirement_case(state, "captured")
    check.update(evidence_sufficiency="unavailable", remaining_gap="No price offer was made.")
    issues = validate_review_checks(obligations, review, {"claim-old"})
    assert {i["kind"] for i in issues} == {"judgment"}
    assert "coverage disagrees" in issues[0]["issue"]


@pytest.mark.parametrize("verdict", ["revise", "uncertain"])
def test_negative_check_blocks_global_accept_as_judgment(state, verdict):
    obligations, review, check = requirement_case(state, "captured")
    check.update(
        verdict=verdict,
        explanation="The evidence is missing.",
        remaining_gap="Obtain a price response.",
    )
    issues = validate_review_checks(obligations, review, {"claim-old"})
    assert len(issues) == 1 and issues[0]["kind"] == "judgment"
    assert issues[0]["required_change"] == "Obtain a price response."


@pytest.mark.parametrize(
    "mutation", ["missing", "duplicate", "unknown", "bad_evidence", "malformed"]
)
def test_review_completeness_and_identity_defects_are_contract_errors(state, mutation):
    obligations, review, check = requirement_case(state, "captured")
    if mutation == "missing":
        review["checks"] = []
    elif mutation == "duplicate":
        review["checks"].append(deepcopy(check))
    elif mutation == "unknown":
        check["obligation_id"] = "unknown"
    elif mutation == "bad_evidence":
        check["evidence_ids"] = ["foreign-secret"]
    elif mutation == "malformed":
        check["verdict"] = "approved"
    issues = validate_review_checks(obligations, review, {"claim-old"})
    assert issues and {i["kind"] for i in issues} == {"contract"}


def test_captured_review_cannot_use_unlinked_or_superseded_evidence(state):
    proposal = proposed(state)
    requirement = proposal["preview"]["plan"]["targets"][0]["resolution_contract"][
        "information_requirements"
    ][0]
    requirement.update(coverage="captured", linked_claim_ids=["claim-old"])
    obligations = build_review_obligations(state, proposal)
    review = pass_checks(obligations)
    check = next(
        c
        for c in review["checks"]
        if c["obligation_id"]
        == next(o for o in obligations if o["kind"] == "requirement")["obligation_id"]
    )
    check["evidence_ids"] = ["claim-old"]
    assert any(
        "current evidence" in i["issue"]
        for i in validate_review_checks(obligations, review, {"claim-old", "claim-new"})
    )
    check["evidence_ids"] = ["claim-new"]
    assert any(
        "current evidence" in i["issue"]
        for i in validate_review_checks(obligations, review, {"claim-old", "claim-new"})
    )


def test_unchanged_dependency_needs_retention_reason_and_cannot_claim_corrected(state):
    obligations = build_review_obligations(state, proposed(state))
    review = pass_checks(obligations)
    impacted = next(o for o in obligations if o["field_path"] == "accumulated_capabilities")
    check = next(c for c in review["checks"] if c["obligation_id"] == impacted["obligation_id"])
    check["correction_resolution"] = "corrected"
    issues = validate_review_checks(obligations, review, {"claim-old", "claim-new"})
    assert any("Unchanged assertion" in i["issue"] for i in issues)
    check["correction_resolution"] = "retained_with_reason"
    assert validate_review_checks(obligations, review, {"claim-old", "claim-new"}) == []


def test_validator_does_not_pretend_to_understand_free_text(state):
    obligations, review, check = requirement_case(state, "captured")
    # This deliberately bad explanation demonstrates the boundary: a model
    # incorrectly judging sufficient evidence cannot be fixed by ID checks.
    check["explanation"] = "An obviously unsupported sentence that code must not keyword-score."
    assert validate_review_checks(obligations, review, {"claim-old"}) == []


def test_schema_legacy_and_new_contracts_remain_distinct():
    legacy = LegacyEvidenceReview(verdict="accept", summary="Legacy record.")
    assert "checks" not in legacy.model_dump()
    assert "checks" not in LegacyEvidenceReview.model_json_schema()["properties"]
    assert EvidenceReview(verdict="accept", summary="Compatible local load.").checks == []
    assert "remaining_gap" in ReviewCheck.model_json_schema()["properties"]


def test_obligation_ids_change_when_the_assertion_changes(state):
    one = proposed(state)
    two = deepcopy(one)
    two["preview"]["venture"]["opportunity_paths"][0]["accumulated_capabilities"] = (
        "Only a prototype, broader reuse hypothetical."
    )
    first = next(
        o
        for o in build_review_obligations(state, one)
        if o["field_path"] == "accumulated_capabilities"
    )
    second = next(
        o
        for o in build_review_obligations(state, two)
        if o["field_path"] == "accumulated_capabilities"
    )
    assert first["obligation_id"] != second["obligation_id"]
