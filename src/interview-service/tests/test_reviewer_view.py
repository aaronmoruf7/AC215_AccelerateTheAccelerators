"""Reviewer summaries are read-only joins, not a second judgment engine."""

from copy import deepcopy

import pytest
from fastapi.testclient import TestClient
from test_evaluation import sample_state

from interviewer.api import create_app
from interviewer.evaluation import build_evaluation
from interviewer.models import AnswerRequest, Claim, CreateSession, ReserveSession
from interviewer.reviewer_view import build_reviewer_view


def state():
    value = sample_state()
    value.update(status="active", decisions=[], evaluations={})
    return value


def interview(value, *, assessed=True, skip=False):
    value["decisions"] = [{"decision_id": "decision-1", "selected": {
        "candidate_id": "candidate-1", "inquiry_target_id": "target-1"}}]
    value["transcript"] = [
        {"role": "interviewer", "turn_id": "question-1", "question_id": "question-1",
         "decision_id": "decision-1", "text": "What happened?"},
        {"role": "founder", "turn_id": "answer-1", "question_id": "question-1",
         "text": "I do not know." if skip else "We rebuilt it.", "skip": skip},
    ]
    value["assessments"] = ([{"turn_id": "answer-1", "question_id": "question-1",
                              "target_ids": ["target-1"]}] if assessed else [])
    return value


def test_negative_adequate_is_separate_from_attention_and_not_admissions():
    value = state()
    result = build_reviewer_view([], value)
    target = result["targets"][0]
    assert (target["resolution"], target["finding"]) == ("sufficiently_addressed", "challenges")
    assert target["interview_attention"]["disposition"] == "closed_for_now"
    assert target["activity"]["asked"] is False
    assert result["summary"]["favorable_findings"] == result["summary"]["concerns"] == []
    assert result["summary"]["learned"][0]["text"] == value["application"]
    assert result["evaluation_status"]["post_interview"]["available"] is False


def test_paraphrase_is_not_used_as_quote_and_valid_criterion_narrative_remains():
    value = state()
    value["venture"]["claims"][0]["statement"] = "Unsupported guaranteed scalability."
    value["criterion_map"] = [{"criterion_id": "criterion-1", "target_ids": ["target-1"],
        "claim_ids": ["claim-1"], "coverage": "addressed", "concerns": ["Delivery is still bespoke."],
        "favorable_indications": [], "unknowns": []}]
    result = build_reviewer_view([], value)
    assert result["summary"]["learned"][0]["text"] == "Each installation remains bespoke."
    assert result["summary"]["concerns"][0]["text"] == "Delivery is still bespoke."
    assert result["summary"]["concerns"][0]["evidence_ids"] == ["claim-1"]
    assert "Unsupported" not in str(result["summary"])
    established = result["summary"]["established"]
    condition = next(item for item in established if item["kind"] == "recorded_condition_interpretation")
    assert condition["interpretation"] == "The founder describes bespoke delivery."
    assert condition["direction"] == "challenged"
    assert condition["evidence_ids"] == ["claim-1"]
    assert condition in result["targets"][0]["interpretations"]
    assert any(item["kind"] == "reported_business_interpretation" for item in established)
    # Statement history remains available without claiming its paraphrase is an exact quote.
    assert result["evidence"][0]["statement"] == "Unsupported guaranteed scalability."


def test_legacy_invalid_quote_is_visible_but_never_a_summary_observation():
    value = state()
    value["venture"]["claims"][0]["quote"] = "Invented quote"
    result = build_reviewer_view([], value)
    assert result["summary"]["learned"] == []
    assert result["evidence"][0]["quote_matches_source"] is False
    assert any("cannot be matched" in limit for limit in result["limits"])
    target = result["targets"][0]
    assert target["resolution"] is None and target["finding"] is None
    assert (target["recorded_resolution"], target["recorded_finding"]) == ("sufficiently_addressed", "challenges")
    assert target["support_status"] == "needs_review"
    assert target["excluded_evidence_ids"] == ["claim-1"]
    assert target["requirements"][0]["evidence_eligible"] is False
    assert result["summary"]["unresolved"][0]["target_ids"] == ["target-1"]
    value["venture"]["claims"][0]["quote"] = value["application"]
    valid = build_reviewer_view([], value)["targets"][0]
    assert (valid["resolution"], valid["finding"]) == ("sufficiently_addressed", "challenges")


def test_asked_unavailable_and_untouched_are_distinct_from_parked_unknown():
    value = interview(state(), skip=True)
    target = value["plan"]["targets"][0]
    target.update(disposition="parked", disposition_reason="founder_unavailable_or_declined", coverage="partial")
    target["resolution_contract"]["information_requirements"][0]["coverage"] = "unavailable"
    value["venture"]["conditions"][0]["status"] = "unknown"
    untouched = deepcopy(target)
    untouched.update(target_id="target-2", case_specific_question="An untouched topic", disposition="active")
    value["plan"]["targets"].append(untouched)
    result = build_reviewer_view([], value)
    asked, not_asked = result["targets"]
    assert all(asked["activity"][key] is True for key in ("asked", "answered", "assessed"))
    assert asked["activity"]["skipped_answer_ids"] == ["answer-1"]
    assert (asked["resolution"], asked["finding"]) == ("still_open", "insufficient_evidence")
    assert asked["interview_attention"]["disposition"] == "parked"
    assert all(not_asked["activity"][key] is False for key in ("asked", "answered", "assessed"))


def test_unassessed_and_mismatched_assessment_cannot_enter_conclusions():
    value = interview(state(), assessed=False)
    value["venture"]["claims"].append(Claim(claim_id="claim-answer", statement="We rebuilt it.",
        quote="We rebuilt it.", source_id="answer-1", source_type="interview").model_dump())
    value["plan"]["targets"][0]["relevant_claim_ids"].append("claim-answer")
    for assessments in ([], [{"turn_id": "answer-1", "question_id": "wrong-question", "target_ids": ["target-1"]}]):
        value["assessments"] = assessments
        result = build_reviewer_view([], value)
        assert result["activity"]["unassessed_answer_ids"] == ["answer-1"]
        assert result["targets"][0]["activity"]["answered"] is True
        assert result["targets"][0]["activity"]["assessed"] is False
        assert "We rebuilt it." not in str(result["summary"])
        assert all("claim-answer" not in item["evidence_ids"] for item in result["summary"]["established"])


def test_correction_excludes_old_support_and_retains_exact_history():
    value = interview(state())
    value["venture"]["claims"].append(Claim(claim_id="claim-new", statement="We rebuilt it.",
        quote="We rebuilt it.", source_id="answer-1", source_type="interview",
        supersedes=["claim-1"]).model_dump())
    result = build_reviewer_view([], value)
    evidence = {e["claim_id"]: e for e in result["evidence"]}
    assert evidence["claim-1"]["active"] is False
    assert evidence["claim-1"]["superseded_by"] == ["claim-new"]
    assert result["targets"][0]["finding"] == "insufficient_evidence"
    assert result["targets"][0]["history_evidence_ids"] == ["claim-1"]
    assert [item["text"] for item in result["summary"]["learned"]] == ["We rebuilt it."]
    # New quotes do not inherit the old claim's links or make an unresolved target adequate.
    assert result["targets"][0]["resolution"] == "still_open"
    assert result["summary"]["established"] == []


def test_missing_question_history_is_unknown_and_archived_exact_link_recovers_it():
    value = interview(state())
    value["decisions"] = []
    result = build_reviewer_view([], value)
    assert result["targets"][0]["activity"]["asked"] is None
    assert result["activity"]["linkage_complete"] is False
    old = deepcopy(value)
    old["revision"] -= 1
    old["pending_question"] = {"question_id": "question-1", "inquiry_target_id": "target-1"}
    assert build_reviewer_view([old], value)["targets"][0]["activity"]["asked"] is True
    foreign = deepcopy(old)
    foreign["session_id"] = "another-session"
    with pytest.raises(ValueError, match="another session"):
        build_reviewer_view([foreign], value)
    future = deepcopy(old)
    future["revision"] = value["revision"] + 1
    assert build_reviewer_view([future], value)["targets"][0]["activity"]["asked"] is None


def test_saved_baseline_is_preserved_and_missing_history_is_not_reconstructed():
    value = state()
    before = deepcopy(value)
    before.update(status="ready", revision=2)
    pre = build_evaluation(before, "pre_interview")
    value["evaluations"] = {"pre_interview": pre}
    result = build_reviewer_view([], value)
    assert result["evaluation_status"]["pre_interview"] == {"available": True, "source_revision": 2, "origin": "saved"}
    assert result["evaluation_status"]["comparison_available"] is False
    value["evaluations"] = {}
    assert build_reviewer_view([], value)["evaluation_status"]["pre_interview"]["available"] is False
    assert build_reviewer_view([before], value)["evaluation_status"]["pre_interview"]["origin"] == "archived_projection"


def test_pure_deterministic_detached_and_criterion_only_evidence():
    value = state()
    value["plan"]["targets"] = []
    value["venture"]["business"] = []
    value["criterion_map"] = [{"criterion_id": "criterion-1", "claim_ids": ["claim-1"],
                                "concerns": ["Bespoke delivery remains."], "unknowns": []}]
    original = deepcopy(value)
    one, two = build_reviewer_view([], value), build_reviewer_view([], value)
    assert one == two and value == original
    assert one["summary"]["concerns"][0]["evidence_ids"] == ["claim-1"]
    one["evidence"][0]["quote"] = "changed result"
    assert value == original


def test_controller_http_projection_never_writes_or_calls_model(controller, monkeypatch):
    value = controller.create(CreateSession(application="We build quoting software for CNC shops."))
    value = controller.start(value["session_id"], value["revision"])
    value = controller.answer(value["session_id"], AnswerRequest(expected_revision=value["revision"],
        client_message_id="reviewer-test", answer="I cannot provide that information."))
    value = controller.finish(value["session_id"], value["revision"])
    sid = value["session_id"]
    before = controller.store.history(sid)
    def forbidden(*args, **kwargs):
        raise AssertionError("Read-only projection attempted a mutation or inference")
    monkeypatch.setattr(controller, "provider_factory", forbidden)
    monkeypatch.setattr(controller, "_save", forbidden)
    monkeypatch.setattr(controller.retrieval, "search", forbidden)
    with TestClient(create_app(controller, include_ui=False)) as client:
        response = client.get(f"/api/sessions/{sid}/reviewer")
        assert response.status_code == 200
        result = response.json()
        assert result["mode"] == "demo" and result["status"] == "finished"
        assert result["activity"]["assessed_count"] == 1
        assert result["evaluation_status"]["post_interview"]["origin"] == "saved"
        assert result["evaluation_status"]["comparison_available"] is True
        assert client.get(f"/api/sessions/{sid}/reviewer").json() == result
        assert client.get("/api/sessions/missing/reviewer").status_code == 404
    assert controller.store.history(sid) == before


def test_mismatched_answer_assessment_withholds_sole_requirement_and_condition_support():
    value = interview(state())
    claim = value["venture"]["claims"][0]
    claim.update(source_id="answer-1", source_type="interview", quote="We rebuilt it.")
    value["assessments"][0]["question_id"] = "not-the-answered-question"
    before = deepcopy(value)
    result = build_reviewer_view([], value)
    target = result["targets"][0]
    assert result["activity"]["unassessed_answer_ids"] == ["answer-1"]
    assert target["evidence_ids"] == [] and target["interpretations"] == []
    assert target["resolution"] is None and target["finding"] is None
    assert target["recorded_resolution"] == "sufficiently_addressed"
    assert target["recorded_finding"] == "challenges"
    assert value == before
    value["assessments"][0]["question_id"] = "question-1"
    valid = build_reviewer_view([], value)
    assert valid["targets"][0]["resolution"] == "sufficiently_addressed"
    assert valid["targets"][0]["finding"] == "challenges"
    assert valid["targets"][0]["evidence_ids"] == ["claim-1"]


def test_reserved_revision_zero_and_preparation_error_have_read_only_empty_reviewer(controller, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Reserved reviewer must not invoke inference or retrieval")
    monkeypatch.setattr(controller, "provider_factory", forbidden)
    monkeypatch.setattr(controller.retrieval, "search", forbidden)
    value, _ = controller.reserve(ReserveSession(idempotency_key="application:reviewer-reserved",
        application="We build quotation software for machine shops.", profile_id="generic_accelerator_demo"))
    sid = value["session_id"]
    before = deepcopy(controller.store.history(sid))
    with TestClient(create_app(controller, include_ui=False)) as client:
        response = client.get(f"/api/sessions/{sid}/reviewer")
        assert response.status_code == 200
        result = response.json()
        assert result["revision"] == 0 and result["status"] == "preparing"
        assert result["targets"] == result["evidence"] == []
        assert result["activity"]["asked_count"] == 0
        assert result["input_materials"][0]["quote"] == value["application"]
        assert result["evaluation_status"]["pre_interview"]["available"] is False
    assert controller.store.history(sid) == before
    value.update(status="error", error="Preparation failed before graph acceptance")
    assert build_reviewer_view([], value)["status"] == "error"
