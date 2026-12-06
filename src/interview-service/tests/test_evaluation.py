"""Qualitative evaluation invariants, independent of any live reasoning provider."""

from copy import deepcopy

import pytest

from interviewer.evaluation import Evaluation, build_evaluation, compare_evaluations
from interviewer.models import (
    AnswerRequest,
    BusinessField,
    Claim,
    Condition,
    CreateSession,
    CriterionAssessment,
    Hypothesis,
    InformationRequirement,
    InquiryTarget,
    ResolutionContract,
)


def sample_state():
    claim = Claim(
        claim_id="claim-1",
        statement="Each installation remains bespoke.",
        quote="Each installation remains bespoke.",
        source_id="application",
        source_type="application",
        condition_ids=["condition-1"],
    ).model_dump()
    condition = Condition(
        condition_id="condition-1",
        proposition="Delivery assets transfer between customers.",
        canonical_key="repeatability",
        status="challenged",
        claim_ids=["claim-1"],
        interpretation="The founder describes bespoke delivery.",
    ).model_dump()
    hypothesis = Hypothesis(
        hypothesis_id="hypothesis-1",
        kind="current_business_explanation",
        mechanism="Reusable assets reduce delivery effort.",
        condition_ids=["condition-1"],
        challenging_claim_ids=["claim-1"],
    ).model_dump()
    target = InquiryTarget(
        target_id="target-1",
        case_specific_question="Do delivery assets transfer?",
        criterion_ids=["criterion-1"],
        condition_ids=["condition-1"],
        hypothesis_ids=["hypothesis-1"],
        materiality_reason="Delivery economics depend on reuse.",
        relevant_claim_ids=["claim-1"],
        coverage="addressed",
        disposition="closed_for_now",
        disposition_reason="adequately_characterized",
        resolution_contract=ResolutionContract(
            information_requirements=[
                InformationRequirement(
                    requirement_id="requirement-1",
                    information_need="Describe one comparable reuse attempt.",
                    condition_ids=["condition-1"],
                    coverage="captured",
                    linked_claim_ids=["claim-1"],
                )
            ],
            adequacy_checks=["The example distinguishes reuse from rebuilding."],
        ),
    ).model_dump()
    return {
        "session_id": "session-1",
        "revision": 4,
        "mode": "demo",
        "started_at": None,
        "application": claim["quote"],
        "team_context": "",
        "transcript": [],
        "assessments": [],
        "profile_snapshot": {"profile_id": "profile-1", "version": "1.0.0"},
        "venture": {
            "claims": [claim],
            "conditions": [condition],
            "hypotheses": [hypothesis],
            "business": [
                BusinessField(
                    name="delivery",
                    value="Bespoke installations",
                    basis="reported",
                    claim_ids=["claim-1"],
                ).model_dump()
            ],
        },
        "plan": {"targets": [target]},
        "criterion_map": [],
    }


def row(state, phase="post_interview"):
    return build_evaluation(state, phase)["questions"][0]


def test_adequately_characterized_negative_answer_is_resolved_without_favorable_judgment():
    result = build_evaluation(sample_state(), "post_interview")
    question = result["questions"][0]
    assert question["resolution"] == "sufficiently_addressed"
    assert question["finding"] == "challenges"
    assert result["summary"]["favorable_findings"] == []
    assert (
        result["summary"]["concerns"] == []
    )  # Only explicit criterion assessments populate these.
    assert "unfavorable answer" in question["explanation"]


def test_support_for_negative_proposition_is_not_automatically_favorable():
    state = sample_state()
    state["venture"]["conditions"][0].update(
        proposition="Every installation requires bespoke work.", status="supported"
    )
    result = build_evaluation(state, "pre_interview")
    assert result["questions"][0]["finding"] == "supports"
    assert result["summary"]["favorable_findings"] == []
    assert any(
        "Every installation requires bespoke work" in item
        for item in result["summary"]["established"]
    )


def test_unknown_required_condition_is_not_outvoted_by_supported_hypotheses():
    state = sample_state()
    state["venture"]["conditions"][0]["status"] = "unknown"
    for index in range(8):
        hypothesis = deepcopy(state["venture"]["hypotheses"][0])
        hypothesis.update(
            hypothesis_id=f"hypothesis-extra-{index}",
            supporting_claim_ids=["claim-1"],
            challenging_claim_ids=[],
        )
        state["venture"]["hypotheses"].append(hypothesis)
        state["plan"]["targets"][0]["hypothesis_ids"].append(hypothesis["hypothesis_id"])
    question = row(state)
    assert question["finding"] == "insufficient_evidence"
    assert question["resolution"] == "sufficiently_addressed"
    assert "Unresolved proposition" in question["explanation"]


@pytest.mark.parametrize("missing", [False, True])
def test_required_conditions_without_evidence_remain_visible_instead_of_disappearing(missing):
    state = sample_state()
    state["plan"]["targets"][0]["condition_ids"].append("condition-unknown")
    if not missing:
        state["venture"]["conditions"].append(
            Condition(
                condition_id="condition-unknown",
                canonical_key="demand",
                proposition="Customers value the proposed workflow.",
            ).model_dump()
        )
    question = row(state)
    assert question["finding"] == "insufficient_evidence"
    assert "condition-unknown" in question["condition_ids"]
    assert any("missing" in step or "Customers value" in step for step in question["next_steps"])


def test_unavailable_information_keeps_question_open_and_is_not_negative_evidence():
    state = sample_state()
    target = state["plan"]["targets"][0]
    target.update(
        disposition="parked",
        coverage="partial",
        disposition_reason="founder_unavailable_or_declined",
    )
    target["resolution_contract"]["information_requirements"][0]["coverage"] = "unavailable"
    state["venture"]["conditions"][0]["status"] = "unknown"
    question = row(state)
    assert question["resolution"] == "still_open"
    assert question["finding"] == "insufficient_evidence"
    assert "does not establish an adverse finding" in question["evidence_note"]
    assert "Describe one comparable reuse attempt." in question["next_steps"]
    assert question['interview_attention']['disposition'] == 'parked'


@pytest.mark.parametrize('disposition', ['active', 'parked', 'closed_for_now'])
def test_evidence_sufficiency_is_independent_of_interview_attention(disposition):
    state = sample_state()
    state['plan']['targets'][0]['disposition'] = disposition
    question = row(state)
    assert question['resolution'] == 'sufficiently_addressed'
    assert question['finding'] == 'challenges'
    assert question['interview_attention']['disposition'] == disposition


@pytest.mark.parametrize('disposition', ['active', 'parked', 'closed_for_now'])
def test_moving_on_does_not_turn_unavailable_unknown_into_sufficient_or_negative(disposition):
    state = sample_state()
    target = state['plan']['targets'][0]
    target.update(disposition=disposition, coverage='addressed', remaining_gaps=['An actual reuse example remains unavailable.'])
    target['resolution_contract']['information_requirements'][0]['coverage'] = 'unavailable'
    state['venture']['conditions'][0]['status'] = 'unknown'
    question = row(state)
    assert question['resolution'] == 'still_open'
    assert question['finding'] == 'insufficient_evidence'
    assert question['interview_attention']['remaining_gaps'] == target['remaining_gaps']


def test_attention_comparison_is_explicit_and_legacy_evaluations_remain_untouched():
    state = sample_state()
    state['plan']['targets'][0]['disposition'] = 'active'
    before = build_evaluation(state, 'pre_interview')
    state['plan']['targets'][0]['disposition'] = 'parked'
    after = build_evaluation(state, 'post_interview')
    change = compare_evaluations(before, after)['changes'][0]
    assert change['before_resolution'] == change['after_resolution'] == 'sufficiently_addressed'
    assert change['before_finding'] == change['after_finding'] == 'challenges'
    assert (change['before_attention'], change['after_attention']) == ('active', 'parked')
    legacy = deepcopy(before)
    legacy['method'] = 'deterministic_qualitative_projection_v1'
    legacy['questions'][0].pop('interview_attention')
    original = deepcopy(legacy)
    comparison = compare_evaluations(legacy, after)
    assert comparison['changes'][0]['before_attention'] is None
    assert legacy == original


def test_not_applicable_requires_explicit_contract_and_target_coverage():
    state = sample_state()
    target = state["plan"]["targets"][0]
    target["coverage"] = "not_applicable"
    assert row(state)["resolution"] != "not_applicable"
    target["resolution_contract"]["information_requirements"][0]["coverage"] = "not_applicable"
    assert row(state)["resolution"] == "not_applicable"
    assert row(state)["finding"] == "insufficient_evidence"


def add_correction(state, claim_id, previous, quote, assessed=True):
    source_id = f"turn-{claim_id}"
    state["venture"]["claims"].append(
        Claim(
            claim_id=claim_id,
            statement=quote,
            quote=quote,
            source_id=source_id,
            source_type="interview",
            supersedes=[previous],
            condition_ids=["condition-1"],
        ).model_dump()
    )
    state["transcript"].append({"turn_id": source_id, "role": "founder", "text": quote})
    if assessed:
        state["assessments"].append({"turn_id": source_id})
    return source_id


def test_transitive_supersession_retains_quotes_but_never_transfers_old_support_to_new_claim():
    state = sample_state()
    add_correction(state, "claim-2", "claim-1", "Correction: one component was reused.")
    add_correction(
        state, "claim-3", "claim-2", "Correction: the component was rebuilt, not reused."
    )
    question = row(state)
    assert question["claim_ids"] == ["claim-3"]
    evidence = {c["claim_id"]: c for c in question["evidence"]}
    assert evidence["claim-1"]["active"] is False
    assert evidence["claim-2"]["active"] is False
    assert evidence["claim-1"]["superseded_by"] == ["claim-2", "claim-3"]
    assert evidence["claim-3"]["quote"] == "Correction: the component was rebuilt, not reused."
    assert evidence["claim-3"]["provenance"] == "founder_reported_unverified"
    assert question["finding"] == "insufficient_evidence"
    assert question["resolution"] == "still_open"
    assert "do not inherit old support relationships" in question["evidence_note"]
    assert "historical links" in question["evidence_note"]


def test_assessed_correction_can_be_interpreted_after_explicit_current_links_are_updated():
    state = sample_state()
    add_correction(
        state, "claim-2", "claim-1", "Correction: the same component was reused unchanged."
    )
    state["venture"]["conditions"][0].update(status="supported", claim_ids=["claim-2"])
    state["plan"]["targets"][0]["resolution_contract"]["information_requirements"][0][
        "linked_claim_ids"
    ] = ["claim-2"]
    assert row(state)["finding"] == "supports"
    assert row(state)["resolution"] == "sufficiently_addressed"


def test_unassessed_interview_claim_cannot_invalidate_or_support_a_saved_finding():
    state = sample_state()
    turn_id = add_correction(
        state, "claim-2", "claim-1", "A not-yet-assessed correction.", assessed=False
    )
    result = build_evaluation(state, "post_interview")
    assert result["questions"][0]["finding"] == "challenges"
    assert result["questions"][0]["claim_ids"] == ["claim-1"]
    assert [c["claim_id"] for c in result["questions"][0]["evidence"]] == ["claim-1"]
    assert result["unassessed_answer_ids"] == [turn_id]
    state["venture"]["conditions"][0]["claim_ids"] = ["claim-2"]
    assert row(state)["finding"] == "insufficient_evidence"


@pytest.mark.parametrize("change", ["started", "answer", "phase"])
def test_pre_interview_requires_a_real_pre_interview_snapshot(change):
    state = sample_state()
    if change == "started":
        state["started_at"] = "2026-10-18T00:00:00Z"
    if change == "answer":
        state["transcript"].append({"turn_id": "turn-1", "role": "founder", "text": "Later answer"})
    with pytest.raises(ValueError):
        build_evaluation(state, "unknown" if change == "phase" else "pre_interview")


def test_favorable_and_concern_summaries_require_explicit_current_criterion_assessments():
    state = sample_state()
    state["criterion_map"] = [
        CriterionAssessment(
            criterion_id="criterion-1",
            target_ids=["target-1"],
            condition_ids=["condition-1"],
            claim_ids=["claim-1"],
            favorable_indications=["A clearly bounded initial workflow."],
            concerns=["Delivery still requires bespoke work."],
            interpretation="Attributed interpretation.",
        ).model_dump()
    ]
    result = build_evaluation(state, "pre_interview")
    assert result["summary"]["favorable_findings"] == [
        "Recorded criterion assessment (criterion-1): A clearly bounded initial workflow."
    ]
    assert result["summary"]["concerns"] == [
        "Recorded criterion assessment (criterion-1): Delivery still requires bespoke work."
    ]
    add_correction(state, "claim-2", "claim-1", "Correction to the proposal statement.")
    result = build_evaluation(state, "post_interview")
    assert not result["summary"]["favorable_findings"] and not result["summary"]["concerns"]
    assert any("requires current" in text for text in result["summary"]["unresolved_questions"])


def test_builder_is_deterministic_typed_and_does_not_mutate_nested_inputs():
    state = sample_state()
    original = deepcopy(state)
    result = build_evaluation(state, "pre_interview", source_revision=5)
    assert result == build_evaluation(state, "pre_interview", source_revision=5)
    assert Evaluation.model_validate(result).source_revision == 5
    assert state == original
    result["questions"][0]["evidence"][0]["quote"] = "Mutated output"
    result["questions"][0]["requirements"][0]["linked_claim_ids"].clear()
    assert state == original


def test_pre_proposal_material_is_visible_without_falsely_linking_it_to_targets(controller):
    application = "We build industrial quotation software for machine shops and are investigating implementation effort."
    state = controller.create(
        CreateSession(
            application=application, team_context="A technical founder and an operations founder."
        )
    )
    result = build_evaluation(state, "pre_interview")
    assert result["proposal"][0]["basis"] == "reported"
    assert result["input_materials"][0]["quote"] == application
    assert result["input_materials"][1]["source_type"] == "team_context"
    assert any(
        text.startswith("Reported in proposal:") for text in result["summary"]["established"]
    )
    assert all(not question["evidence"] for question in result["questions"])


def test_post_before_any_answer_explicitly_discloses_no_interview_evidence():
    result = build_evaluation(sample_state(), "post_interview")
    assert any("No interview answers were recorded" in limit for limit in result["limits"])


def test_comparison_detects_contract_and_hypothesis_changes_even_with_identical_labels():
    state = sample_state()
    before = build_evaluation(state, "pre_interview")
    state["plan"]["targets"][0]["resolution_contract"]["contract_version"] = 2
    state["plan"]["targets"][0]["resolution_contract"]["adequacy_checks"] = [
        "Require a comparable workload and staffing scope."
    ]
    state["venture"]["hypotheses"][0]["mechanism"] = "Additional staffing explains faster delivery."
    after = build_evaluation(state, "post_interview")
    originals = deepcopy((before, after))
    result = compare_evaluations(before, after)
    change = result["changes"][0]
    assert change["change"] == "changed"
    assert change["before_resolution"] == change["after_resolution"]
    assert change["before_finding"] == change["after_finding"]
    assert any("contract" in detail for detail in change["details"])
    assert any("hypothesis mechanisms" in detail for detail in change["details"])
    assert (before, after) == originals
    assert result == compare_evaluations(before, after)


def test_comparison_detects_evidence_correction_without_label_change():
    state = sample_state()
    before = build_evaluation(state, "pre_interview")
    add_correction(
        state, "claim-2", "claim-1", "Correction: every installation still needs a new component."
    )
    state["venture"]["conditions"][0]["claim_ids"] = ["claim-2"]
    state["plan"]["targets"][0]["resolution_contract"]["information_requirements"][0][
        "linked_claim_ids"
    ] = ["claim-2"]
    after = build_evaluation(state, "post_interview")
    change = compare_evaluations(before, after)["changes"][0]
    assert change["before_finding"] == change["after_finding"] == "challenges"
    assert any("supersession history" in detail for detail in change["details"])


def test_comparison_added_removed_and_unchanged_targets_do_not_imply_improvement():
    state = sample_state()
    before = build_evaluation(state, "pre_interview")
    assert (
        compare_evaluations(before, build_evaluation(state, "post_interview"))["changes"][0][
            "change"
        ]
        == "unchanged"
    )
    state["plan"]["targets"][0]["target_id"] = "new-target"
    changes = compare_evaluations(before, build_evaluation(state, "post_interview"))["changes"]
    assert [change["change"] for change in changes] == ["removed", "added"]
    assert "does not mean it was resolved" in changes[0]["details"][0]


@pytest.mark.parametrize(
    "field,value",
    [
        ("session_id", "another"),
        ("profile_id", "another"),
        ("profile_version", "2.0"),
        ("phase", "pre_interview"),
    ],
)
def test_comparison_rejects_incompatible_pairs(field, value):
    before = build_evaluation(sample_state(), "pre_interview")
    after = build_evaluation(sample_state(), "post_interview")
    after[field] = value
    with pytest.raises(ValueError):
        compare_evaluations(before, after)


@pytest.mark.parametrize(
    "answer,expected_resolution",
    [
        (
            "We reused the same connector on three comparable projects. Logged work fell from 80 hours to 20 hours.",
            "sufficiently_addressed",
        ),
        (
            "Every installation remains bespoke and no components have transferred to another customer.",
            "sufficiently_addressed",
        ),
        ("We do not know the effort and cannot supply a concrete reuse example.", "still_open"),
    ],
)
def test_demo_fixture_resolution_preserves_positive_negative_and_unknown_distinctions(
    controller, answer, expected_resolution
):
    state = controller.create(
        CreateSession(
            application="We build industrial quotation software for machine shops. Delivery effort remains unclear."
        )
    )
    before = build_evaluation(state, "pre_interview")
    state = controller.start(state["session_id"], state["revision"])
    target_id = state["pending_question"]["inquiry_target_id"]
    state = controller.answer(
        state["session_id"],
        AnswerRequest(
            expected_revision=state["revision"],
            client_message_id="evaluation-fixture-answer",
            answer=answer,
        ),
    )
    after = build_evaluation(state, "post_interview")
    question = next(
        question for question in after["questions"] if question["target_id"] == target_id
    )
    assert question["resolution"] == expected_resolution
    assert any(claim["quote"] == answer for claim in question["evidence"])
    assert (
        next(
            change
            for change in compare_evaluations(before, after)["changes"]
            if change["target_id"] == target_id
        )["change"]
        == "changed"
    )
