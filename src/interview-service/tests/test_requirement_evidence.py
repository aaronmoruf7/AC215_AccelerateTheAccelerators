"""Source-only requirement assessment contracts; fake data, no model calls."""

import json
from copy import deepcopy

import pytest

from interviewer.requirement_evidence import (
    RequirementEvidenceAssessment,
    build_requirement_evidence_request,
    compare_requirement_assessment,
    reuse_requirement_assessment,
    validate_requirement_assessment,
)


@pytest.fixture
def case():
    old = {
        "claim_id": "claim-old",
        "statement": "Interpretive claim statement must be omitted",
        "quote": "We may ask for payment.",
        "source_id": "application",
        "source_type": "application",
        "provenance": "founder_reported_unverified",
        "supersedes": [],
        "active": False,
    }
    new = {
        "claim_id": "claim-new",
        "statement": "Another interpretation to omit",
        "quote": "We have not offered a price.",
        "source_id": "answer-1",
        "source_type": "interview",
        "provenance": "founder_reported_unverified",
        "supersedes": ["claim-old"],
        "active": True,
    }
    requirement = {
        "requirement_id": "requirement-1",
        "information_need": "A buyer response to a concrete price offer.",
        "acceptable_evidence_forms": ["An attributed response to a stated price"],
        "coverage": "captured",
        "linked_claim_ids": ["claim-new"],
        "condition_ids": ["condition-1"],
    }
    target = {
        "target_id": "target-1",
        "case_specific_question": "How did the buyer respond to a price?",
        "disposition": "closed_for_now",
        "disposition_reason": "adequately_characterized",
        "resolution_contract": {
            "accepted_uncertainty": ["A qualitative buyer response can suffice."],
            "information_requirements": [requirement],
        },
    }
    session = {
        "session_id": "session-1",
        "application": "We may ask for payment.",
        "team_context": "Team background.",
        "processing_answer": {"turn_id": "answer-1", "text": "We have not offered a price."},
        "plan": {"targets": [target]},
        "criterion_map": [{"interpretation": "Reviewer should not see this opinion"}],
    }
    obligations = [
        {
            "obligation_id": "review:1",
            "kind": "requirement",
            "record_id": "requirement-1",
            "field_path": "record",
            "before": {**requirement, "coverage": "unavailable"},
            "after": requirement,
            "asserted_coverage": "captured",
            "evidence": [old, new],
        }
    ]
    proposal = {
        "kind": "update",
        "bundle": {"patch": {"change_reason": "Opinion that it is resolved."}},
        "preview": session,
        "review_obligations": obligations,
        "review": {"verdict": "accept"},
    }
    return session, proposal


def assessment(*, sufficiency="unavailable", ids=None):
    return {
        "requirements": [
            {
                "requirement_id": "requirement-1",
                "sufficiency": sufficiency,
                "evidence_ids": ["claim-new"] if ids is None else ids,
                "required_observation": "An actual response to a price offer.",
                "observed_evidence": "The founder says no price has been offered.",
                "remaining_gap": "No price response is available."
                if sufficiency != "sufficient"
                else "",
            }
        ]
    }


def test_request_is_evidence_first_without_proposal_conclusions(case):
    session, proposal = case
    original = deepcopy(case)
    request = build_requirement_evidence_request(session, proposal)
    assert request["requirements"] == [
        {
            "requirement_id": "requirement-1",
            "information_need": "A buyer response to a concrete price offer.",
            "acceptable_evidence_forms": ["An attributed response to a stated price"],
            "accepted_uncertainty": ["A qualitative buyer response can suffice."],
            "question": "How did the buyer respond to a price?",
            "evidence_ids": ["claim-old", "claim-new"],
        }
    ]
    text = json.dumps(request)
    for prohibited in [
        "coverage",
        "disposition",
        "adequately_characterized",
        "condition-1",
        "criterion_map",
        "change_reason",
        "verdict",
        "Interpretive claim",
        "Another interpretation",
        "Opinion that",
    ]:
        assert prohibited not in text
    assert request["evidence"][0]["evidence_role"] == "superseded_history"
    assert request["evidence"][1]["quote"] == "We have not offered a price."
    assert request["source_materials"]["latest_answer"] == {
        "source_id": "answer-1",
        "text": "We have not offered a price.",
    }
    assert case == original
    assert request == build_requirement_evidence_request(session, proposal)


def test_evidence_is_shared_once_across_requirements(case):
    session, proposal = case
    extra = deepcopy(proposal["review_obligations"][0])
    extra["record_id"] = extra["after"]["requirement_id"] = "requirement-2"
    proposal["review_obligations"].append(extra)
    request = build_requirement_evidence_request(session, proposal)
    assert len(request["requirements"]) == len(request["evidence"]) == 2
    assert request["requirements"][1]["evidence_ids"] == ["claim-old", "claim-new"]


def test_latest_answer_uses_saved_founder_text_when_not_processing(case):
    session, proposal = case
    del session["processing_answer"]
    session["transcript"] = [
        {"role": "founder", "turn_id": "answer-2", "text": "Latest answer."},
        {"role": "interviewer", "turn_id": "question-3", "text": "A later question."},
    ]
    request = build_requirement_evidence_request(session, proposal)
    assert request["source_materials"]["latest_answer"]["source_id"] == "answer-2"


def test_no_requirement_obligations_need_no_assessment(case):
    session, proposal = case
    proposal["review_obligations"] = []
    request = build_requirement_evidence_request(session, proposal)
    assert request["requirements"] == [] and request["evidence"] == []
    assert validate_requirement_assessment(request, {"requirements": []}) == []


def test_no_obligations_cannot_silently_bypass_assessment(case):
    session, proposal = case
    del proposal["review_obligations"]
    with pytest.raises(ValueError, match="review_obligations"):
        build_requirement_evidence_request(session, proposal)


def test_duplicate_or_conflicting_evidence_request_rejected(case):
    session, proposal = case
    proposal["review_obligations"].append(deepcopy(proposal["review_obligations"][0]))
    with pytest.raises(ValueError, match="Duplicate"):
        build_requirement_evidence_request(session, proposal)
    proposal["review_obligations"][-1]["after"]["requirement_id"] = "requirement-2"
    proposal["review_obligations"][-1]["evidence"][0]["quote"] = "Different quote under same ID."
    with pytest.raises(ValueError, match="Conflicting"):
        build_requirement_evidence_request(session, proposal)


@pytest.mark.parametrize("label", ["sufficient", "partial", "unavailable", "not_applicable"])
def test_typed_judgments_validate_without_deterministic_semantic_gate(case, label):
    request = build_requirement_evidence_request(*case)
    result = assessment(sufficiency=label)
    assert RequirementEvidenceAssessment.model_validate(result).requirements[0].sufficiency == label
    assert validate_requirement_assessment(request, result) == []
    # This deliberately allows a wrong sufficient judgment: completeness and
    # references cannot establish the truth of its semantic interpretation.


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "duplicate",
        "unknown",
        "malformed",
        "unknown_evidence",
        "historical_sufficient",
        "historical_unavailable",
        "blank_rationale",
        "blank_gap",
    ],
)
def test_assessment_completeness_and_reference_guards(case, mutation):
    request = build_requirement_evidence_request(*case)
    result = assessment()
    row = result["requirements"][0]
    if mutation == "missing":
        result["requirements"] = []
    elif mutation == "duplicate":
        result["requirements"].append(deepcopy(row))
    elif mutation == "unknown":
        row["requirement_id"] = "foreign-requirement"
    elif mutation == "malformed":
        row["sufficiency"] = "looks-good"
    elif mutation == "unknown_evidence":
        row["evidence_ids"] = ["foreign-claim"]
    elif mutation == "historical_sufficient":
        row.update(sufficiency="sufficient", evidence_ids=["claim-old"])
    elif mutation == "historical_unavailable":
        row["evidence_ids"] = ["claim-old"]
    elif mutation == "blank_rationale":
        row["required_observation"] = " "
    elif mutation == "blank_gap":
        row["remaining_gap"] = " "
    issues = validate_requirement_assessment(request, result)
    assert issues and all(i["kind"] == "contract" for i in issues)


def test_unavailable_can_describe_omission_without_inventing_citation(case):
    request = build_requirement_evidence_request(*case)
    assert validate_requirement_assessment(request, assessment(ids=[])) == []
    assert validate_requirement_assessment(request, assessment(sufficiency="sufficient", ids=[]))


def test_other_requirement_current_claim_is_still_out_of_scope(case):
    request = build_requirement_evidence_request(*case)
    request["evidence"].append(
        {"claim_id": "unrelated", "quote": "Another observation", "active": True}
    )
    assert validate_requirement_assessment(request, assessment(ids=["unrelated"]))


@pytest.mark.parametrize(
    "coverage,sufficiency,blocked",
    [
        ("captured", "sufficient", False),
        ("captured", "partial", True),
        ("captured", "unavailable", True),
        ("captured", "not_applicable", True),
        ("partial", "partial", False),
        ("partial", "sufficient", False),
        ("partial", "unavailable", True),
        ("unavailable", "unavailable", False),
        ("unavailable", "sufficient", True),
        ("unavailable", "partial", True),
        ("not_applicable", "not_applicable", False),
        ("not_applicable", "unavailable", True),
        ("unexplored", "sufficient", False),
        ("unexplored", "unavailable", False),
    ],
)
def test_separate_judgment_controls_proposed_coverage(case, coverage, sufficiency, blocked):
    obligations = case[1]["review_obligations"]
    obligations[0]["asserted_coverage"] = coverage
    issues = compare_requirement_assessment(obligations, assessment(sufficiency=sufficiency))
    assert bool(issues) is blocked
    assert all(i["kind"] == "judgment" for i in issues)


def test_missing_assessment_is_contract_failure(case):
    issues = compare_requirement_assessment(case[1]["review_obligations"], {"requirements": []})
    assert len(issues) == 1 and issues[0]["kind"] == "contract"


def test_absent_observation_repair_preserves_unexplored_option_and_gap(case):
    obligations = case[1]["review_obligations"]
    obligations[0]["asserted_coverage"] = "partial"
    judgment = assessment(sufficiency="unavailable", ids=[])
    before = deepcopy((obligations, judgment))
    issues = compare_requirement_assessment(obligations, judgment)
    assert len(issues) == 1 and issues[0]["kind"] == "judgment"
    assert "unexplored for an unasked/unreported topic" in issues[0]["required_change"]
    assert "attributed claim establishing absence" in issues[0]["required_change"]
    assert judgment["requirements"][0]["remaining_gap"] in issues[0]["required_change"]
    assert (obligations, judgment) == before
    obligations[0]["asserted_coverage"] = "unexplored"
    assert compare_requirement_assessment(obligations, judgment) == []


def test_assessment_comparison_does_not_mutate_inputs(case):
    request = build_requirement_evidence_request(*case)
    result = assessment()
    original = deepcopy((request, result, case))
    validate_requirement_assessment(request, result)
    compare_requirement_assessment(case[1]["review_obligations"], result)
    assert (request, result, case) == original


def renamed_request(request):
    result = deepcopy(request)
    mapping = {
        "claim-old": "claim-remapped-old",
        "claim-new": "claim-remapped-new",
        "requirement-1": "requirement-remapped",
    }
    for row in result["requirements"]:
        row["requirement_id"] = mapping.get(row["requirement_id"], row["requirement_id"])
        row["evidence_ids"] = [mapping.get(cid, cid) for cid in row["evidence_ids"]]
    for row in result["evidence"]:
        row["claim_id"] = mapping.get(row["claim_id"], row["claim_id"])
        row["supersedes"] = [mapping.get(cid, cid) for cid in row.get("supersedes", [])]
    return result


def test_reuse_preserves_judgment_across_new_generated_ids(case):
    before = build_requirement_evidence_request(*case)
    after = renamed_request(before)
    result = assessment()
    original = deepcopy((before, after, result))
    reused = reuse_requirement_assessment(before, result, after)
    assert reused["requirements"][0]["requirement_id"] == "requirement-remapped"
    assert reused["requirements"][0]["evidence_ids"] == ["claim-remapped-new"]
    assert reused["requirements"][0]["sufficiency"] == "unavailable"
    assert validate_requirement_assessment(after, reused) == []
    assert (before, after, result) == original


def test_reuse_ignores_collection_order_but_not_content(case):
    before = build_requirement_evidence_request(*case)
    after = renamed_request(before)
    after["evidence"].reverse()
    after["requirements"][0]["evidence_ids"].reverse()
    assert reuse_requirement_assessment(before, assessment(), after) is not None


@pytest.mark.parametrize(
    "change",
    [
        "quote",
        "source_id",
        "source_type",
        "provenance",
        "active",
        "history_role",
        "supersedes",
        "need",
        "forms",
        "uncertainty",
        "question",
        "source_text",
    ],
)
def test_changed_source_contract_or_history_prevents_reuse(case, change):
    before = build_requirement_evidence_request(*case)
    after = renamed_request(before)
    claim = after["evidence"][1]
    requirement = after["requirements"][0]
    if change in {"quote", "source_id", "source_type", "provenance"}:
        claim[change] += " changed"
    elif change == "active":
        claim["active"] = False
    elif change == "history_role":
        claim["evidence_role"] = "superseded_history"
    elif change == "supersedes":
        claim["supersedes"] = []
    elif change == "need":
        requirement["information_need"] = "Whether a price offer occurred."
    elif change == "forms":
        requirement["acceptable_evidence_forms"].append("Another form")
    elif change == "uncertainty":
        requirement["accepted_uncertainty"] = []
    elif change == "question":
        requirement["question"] = "A different inquiry?"
    elif change == "source_text":
        after["source_materials"]["latest_answer"]["text"] += " A new observation."
    assert reuse_requirement_assessment(before, assessment(), after) is None


@pytest.mark.parametrize(
    "bad_mapping",
    [
        "duplicate_claim_id",
        "equivalent_claims",
        "equivalent_requirements",
        "unresolved_supersession",
        "cycle",
        "unknown_reference",
    ],
)
def test_reuse_fails_closed_for_ambiguous_or_malformed_mapping(case, bad_mapping):
    before = build_requirement_evidence_request(*case)
    after = renamed_request(before)
    if bad_mapping == "duplicate_claim_id":
        after["evidence"].append(deepcopy(after["evidence"][0]))
    elif bad_mapping == "equivalent_claims":
        duplicate = deepcopy(after["evidence"][0])
        duplicate["claim_id"] = "another-id"
        after["evidence"].append(duplicate)
    elif bad_mapping == "equivalent_requirements":
        duplicate = deepcopy(after["requirements"][0])
        duplicate["requirement_id"] = "another-requirement"
        after["requirements"].append(duplicate)
    elif bad_mapping == "unresolved_supersession":
        after["evidence"][1]["supersedes"] = ["not-supplied"]
    elif bad_mapping == "cycle":
        after["evidence"][0]["supersedes"] = ["claim-remapped-new"]
    elif bad_mapping == "unknown_reference":
        after["requirements"][0]["evidence_ids"].append("not-supplied")
    assert reuse_requirement_assessment(before, assessment(), after) is None


def test_unvalidated_assessment_cannot_be_reused(case):
    request = build_requirement_evidence_request(*case)
    assert reuse_requirement_assessment(request, {"requirements": []}, request) is None


def test_generated_explanation_references_rebind_without_mutating_original(case):
    request = build_requirement_evidence_request(*case)
    result = assessment()
    original = deepcopy((request, result))
    result["requirements"][0]["required_observation"] = "Address requirement-1."
    result["requirements"][0]["observed_evidence"] = (
        "The current report (claim-new) says no price was offered; claim-old is historical."
    )
    result["requirements"][0]["remaining_gap"] = "Need a price response for requirement-1."
    snapshot = deepcopy(result)
    reused = reuse_requirement_assessment(request, result, renamed_request(request))
    row = reused["requirements"][0]
    assert (
        row["observed_evidence"]
        == "The current report (claim-remapped-new) says no price was offered; claim-remapped-old is historical."
    )
    assert row["required_observation"] == "Address requirement-remapped."
    assert row["remaining_gap"] == "Need a price response for requirement-remapped."
    assert request == original[0] and result == snapshot


@pytest.mark.parametrize(
    "text",
    [
        "prefix_claim-new",
        "claim-new_suffix",
        "xclaim-new",
        "claim-newx",
        "namespace:claim-new",
        "claim-new.property",
        "prefix.claim-new",
        "/path/claim-new",
    ],
)
def test_embedded_generated_id_declines_reuse(case, text):
    request = build_requirement_evidence_request(*case)
    result = assessment()
    result["requirements"][0]["observed_evidence"] = text
    assert reuse_requirement_assessment(request, result, renamed_request(request)) is None


@pytest.mark.parametrize("location", ["source_material", "claim_quote"])
def test_ids_present_in_original_source_text_are_never_rewritten(case, location):
    request = build_requirement_evidence_request(*case)
    if location == "source_material":
        request["source_materials"]["application"]["text"] += " The source says (claim-new)."
    else:
        request["evidence"][1]["quote"] += " The source says (claim-new)."
    result = assessment()
    result["requirements"][0]["observed_evidence"] = "The source says (claim-new)."
    assert reuse_requirement_assessment(request, result, renamed_request(request)) is None


def test_id_swaps_are_rebound_simultaneously(case):
    request = build_requirement_evidence_request(*case)
    after = deepcopy(request)
    swap = {"claim-old": "claim-new", "claim-new": "claim-old"}
    for row in after["evidence"]:
        row["claim_id"] = swap[row["claim_id"]]
        row["supersedes"] = [swap[cid] for cid in row["supersedes"]]
    after["requirements"][0]["evidence_ids"] = [
        swap[cid] for cid in after["requirements"][0]["evidence_ids"]
    ]
    result = assessment()
    result["requirements"][0]["observed_evidence"] = "Current (claim-new); historical (claim-old)."
    reused = reuse_requirement_assessment(request, result, after)
    assert (
        reused["requirements"][0]["observed_evidence"]
        == "Current (claim-old); historical (claim-new)."
    )
    assert reused["requirements"][0]["evidence_ids"] == ["claim-old"]


def test_reuse_can_preserve_empty_reference_unavailable_assessment(case):
    before = build_requirement_evidence_request(*case)
    result = assessment(ids=[])
    reused = reuse_requirement_assessment(before, result, renamed_request(before))
    assert reused["requirements"][0]["evidence_ids"] == []
