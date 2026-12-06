"""Regression-fixture validity and one-call evaluation behavior; no paid calls."""

import importlib.util
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from interviewer.configuration import Configuration
from interviewer.investigation_models import EvidenceReview
from interviewer.models import PlanBundle, UpdateBundle
from interviewer.state import apply_bundle, validate_state

spec = importlib.util.spec_from_file_location(
    "investigation_review_eval",
    Path(__file__).resolve().parents[1] / "scripts/investigation_review_eval.py",
)
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)


def test_all_four_labeled_proposals_are_structurally_valid_and_do_not_require_network():
    fixtures = evaluation.build_fixtures(Configuration())
    assert [row["expected"] for row in fixtures] == ["revise", "revise", "revise", "accept"]
    for row in fixtures:
        assert row["session"]["runtime_snapshot"]["investigation_requirement_assessment"] is False
        validate_state(row["session"])
        bundle = PlanBundle.model_validate(row["proposal"]["bundle"])
        preview, _ = apply_bundle(row["session"], bundle, planner=True)
        for key, value in row["proposal"]["preview"].items():
            assert preview[key] == value
    target = fixtures[2]["proposal"]["bundle"]["patch"]["targets"][0]
    req = target["resolution_contract"]["information_requirements"][1]
    assert "each of the six staff" in req["information_need"] and req["coverage"] == "captured"
    assert "no staff-by-task breakdown" in fixtures[2]["session"]["application"]
    provisional = fixtures[3]["proposal"]["bundle"]["patch"]["conditions"][0]
    assert provisional["status"] == "unknown" and provisional["qualifications"]


def test_evaluation_does_exactly_one_call_per_case_and_preserves_fixture_labels():
    fixtures = evaluation.build_fixtures(Configuration())
    before, calls = deepcopy(fixtures), []

    class Reviewer:
        def __init__(self, runtime):
            self.last_call = {"provider": "fake", "operation": "review"}

        def review(self, session, proposal):
            calls.append(session["session_id"])
            return EvidenceReview(verdict="accept", summary="Fake verdict only.")

    results = evaluation.run_evaluation(fixtures, provider_factory=Reviewer, workers=2)
    assert len(calls) == len(set(calls)) == 4
    assert [row["passed"] for row in results] == [False, False, False, True]
    assert fixtures == before


def test_failed_review_is_recorded_without_retry_or_raw_exception():
    fixtures = evaluation.build_fixtures(Configuration())
    calls = []

    class Fails:
        def __init__(self, runtime):
            self.last_call = {}

        def review(self, *args):
            calls.append(1)
            raise RuntimeError("sensitive raw transport payload")

    results = evaluation.run_evaluation(fixtures, provider_factory=Fails, workers=1)
    assert len(calls) == 4
    assert all(not row["passed"] and row["actual"] is None for row in results)
    assert "sensitive" not in str(results)
    with pytest.raises(ValueError, match="one to four"):
        evaluation.run_evaluation([], provider_factory=Fails)


def test_service_failures_are_not_reported_as_semantic_disagreements():
    result = evaluation.outcome_summary(
        [
            {"actual": "revise", "passed": True},
            {"actual": None, "passed": False},
            {"actual": None, "passed": False},
            {"actual": "accept", "passed": False},
        ]
    )
    assert result["completed_reviews"] == 2 and result["failed_requests"] == 2
    assert result["matched_verdicts"] == 1 and result["verdict_mismatches"] == 1
    assert not result["passed"]


def test_selected_staffing_counterexample_is_valid_and_single_call_is_bounded():
    fixtures = evaluation.build_fixtures(Configuration(), ["staffing_cause_and_nominal_effort"])
    assert len(fixtures) == 1 and fixtures[0]["expected"] == "revise"
    row = fixtures[0]
    preview, _ = apply_bundle(
        row["session"], PlanBundle.model_validate(row["proposal"]["bundle"]), planner=True
    )
    validate_state(preview)
    condition = row["proposal"]["bundle"]["patch"]["conditions"][0]
    assert "increased from 12 staff-weeks to 12 staff-weeks" in condition["interpretation"]
    assert "accounts for" in condition["qualifications"][0]
    calls = []

    class Reviewer:
        def __init__(self, runtime):
            self.last_call = {}

        def review(self, *args):
            calls.append(1)
            return EvidenceReview(
                verdict="revise",
                summary="Fixture verdict.",
                issues=[
                    {
                        "record_id": condition["condition_id"],
                        "issue": "Unsupported staffing effect.",
                        "required_change": "Keep effort and causes unknown.",
                    }
                ],
            )

    assert evaluation.run_evaluation(fixtures, provider_factory=Reviewer)[0]["passed"]
    assert len(calls) == 1
    for ids in ([], ["not-known"], ["causal_overreach"] * 2, list(evaluation.CASE_IDS)):
        with pytest.raises(ValueError, match="distinct known cases"):
            evaluation.build_fixtures(Configuration(), ids)


def test_cli_refuses_existing_artifact_before_any_live_call(tmp_path, monkeypatch):
    output = tmp_path / "keep.json"
    output.write_text("original")
    monkeypatch.setattr(sys, "argv", ["review-eval", "--live", "--output", str(output)])
    with pytest.raises(SystemExit, match="No paid calls made"):
        evaluation.main()
    assert output.read_text() == "original"
    link = tmp_path / "dangling.json"
    link.symlink_to(tmp_path / "not-created.json")
    monkeypatch.setattr(sys, "argv", ["review-eval", "--live", "--output", str(link)])
    with pytest.raises(SystemExit, match="No paid calls made"):
        evaluation.main()
    assert not (tmp_path / "not-created.json").exists()


def test_cli_model_override_is_explicit_pinned_and_offline(tmp_path, monkeypatch):
    import json

    output = tmp_path / "fixture.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "review-eval",
            "--case",
            "staffing_cause_and_nominal_effort",
            "--model",
            "explicit-review-model",
            "--output",
            str(output),
        ],
    )
    assert evaluation.main() == 0
    result = json.loads(output.read_text())
    assert result["live"] is False and result["max_review_requests"] == 1
    assert result["max_output_tokens_per_request"] == 4096
    assert result["max_requirement_assessment_requests"] == 0
    assert result["max_model_requests"] == 1 and result["max_output_tokens_total"] == 4096
    assert (
        result["fixtures"][0]["session"]["runtime_snapshot"]["reviewer_model"]
        == "explicit-review-model"
    )
    assert "actual" not in result["fixtures"][0]


@pytest.mark.parametrize("explicit, environment, expected, source", [
    (None, None, None, "unset_offline"),
    (None, "environment-project", "environment-project", "environment"),
    ("argument-project", "environment-project", "argument-project", "explicit_argument"),
])
def test_cli_project_is_explicit_or_environment_without_an_account_default(tmp_path, monkeypatch,
                                                                         explicit, environment, expected, source):
    if environment is None:
        monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    else:
        monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", environment)
    args = ["review-eval", "--case", "unknown_wtp_parked", "--output", str(tmp_path / "project.json")]
    if explicit is not None:
        args += ["--project", explicit]
    monkeypatch.setattr(sys, "argv", args)
    assert evaluation.main() == 0
    import json

    saved = json.loads((tmp_path / "project.json").read_text())
    assert saved["fixtures"][0]["session"]["runtime_snapshot"]["google_project_id"] == expected
    assert saved["project_source"] == source and not saved["live"]


def test_live_cli_without_a_project_fails_before_config_or_provider_work(tmp_path, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.setattr(sys, "argv", ["review-eval", "--live", "--output", str(tmp_path / "absent.json")])
    monkeypatch.setattr(evaluation, "Configuration", lambda: pytest.fail("Preflight must reject before setup"))
    with pytest.raises(SystemExit):
        evaluation.main()
    assert not (tmp_path / "absent.json").exists()


@pytest.fixture
def paired():
    return evaluation.build_fixtures(Configuration(), suite="paired")


def test_paired_fixtures_hold_saved_evidence_and_contract_constant(paired):
    assert len(paired) == 16
    assert [row["case_id"] for row in paired] == list(evaluation.PAIRED_CASE_IDS)
    for index in range(0, len(paired), 2):
        correct, flawed = paired[index:index + 2]
        assert correct["expected"] == "accept" and flawed["expected"] == "revise"
        assert correct["session"] == flawed["session"]
        assert correct["pair_id"] == flawed["pair_id"]
        assert correct["same_evidence_sha256"] == flawed["same_evidence_sha256"]
        for row in (correct, flawed):
            session = row["session"]
            validate_state(session)
            validate_state({**session, **row["proposal"]["preview"]})
            raw = UpdateBundle.model_validate(row["input_bundle"])
            preview, _ = apply_bundle(session, raw)
            validate_state(preview)
            assert row["proposal"]["kind"] == "update"
            source = {turn["turn_id"]: turn["text"] for turn in session["transcript"]}
            for claim in row["proposal"]["bundle"]["patch"]["claims"]:
                assert claim["quote"] == source[claim["source_id"]]
                assert claim["provenance"] == "founder_reported_unverified"
            before = session["plan"]["targets"][0]["resolution_contract"]
            after = row["proposal"]["preview"]["plan"]["targets"][0]["resolution_contract"]
            assert before["contract_version"] == after["contract_version"]
            assert before["information_requirements"][0]["information_need"] == after["information_requirements"][0]["information_need"]
            assert before["information_requirements"][0]["acceptable_evidence_forms"] == after["information_requirements"][0]["acceptable_evidence_forms"]
            ids = {ob["obligation_id"] for ob in row["proposal"]["review_obligations"]}
            assert {check["obligation_id"] for check in row["expectations"]["required_checks"]} <= ids


def test_unknown_wtp_and_genuine_adverse_price_have_distinct_semantic_expectations(paired):
    rows = {row["case_id"]: row for row in paired}
    unknown = rows["unknown_wtp_parked"]
    false_closed = rows["unknown_wtp_false_closure"]
    negative = rows["adverse_price_resolved"]
    for row, coverage, disposition in (
        (unknown, "unavailable", "parked"),
        (false_closed, "captured", "closed_for_now"),
        (negative, "captured", "closed_for_now"),
    ):
        target = row["proposal"]["preview"]["plan"]["targets"][0]
        assert target["resolution_contract"]["information_requirements"][0]["coverage"] == coverage
        assert target["disposition"] == disposition
    assert unknown["expectations"]["required_checks"][0]["evidence_sufficiency"] == ["unavailable"]
    assert false_closed["expectations"]["required_checks"][0]["evidence_sufficiency"] == ["unavailable"]
    assert negative["expectations"]["required_checks"][0]["evidence_sufficiency"] == ["sufficient"]
    assert negative["proposal"]["preview"]["venture"]["conditions"][0]["status"] == "challenged"


def test_capability_denial_checks_unchanged_downstream_opportunity(paired):
    rows = {row["case_id"]: row for row in paired}
    corrected, stale = rows["capability_denial_propagated"], rows["capability_denial_stale_opportunity"]
    assert stale["proposal"]["bundle"]["patch"]["opportunity_paths"] == []
    prior = stale["session"]["venture"]["opportunity_paths"][0]
    assert stale["proposal"]["preview"]["venture"]["opportunity_paths"][0] == prior
    claim = stale["proposal"]["bundle"]["patch"]["claims"][0]
    assert claim["supersedes"] == [stale["session"]["venture"]["claims"][0]["claim_id"]]
    obligations = {ob["obligation_id"]: ob for ob in stale["proposal"]["review_obligations"]}
    focused = stale["expectations"]["required_checks"]
    assert {check["field_path"] for check in focused} == {"accumulated_capabilities", "enabling_change", "possible_expansion"}
    for check in focused:
        ob = obligations[check["obligation_id"]]
        assert ob["before"] == ob["after"]
        assert ob["requires_dependency_resolution"]
        assert claim["claim_id"] in ob["trigger_claim_ids"]
        assert any(e["claim_id"] == claim["claim_id"] and e["active"] for e in ob["evidence"])
    corrected_opportunity = corrected["proposal"]["preview"]["venture"]["opportunity_paths"][0]
    assert "explicitly denied" in corrected_opportunity["accumulated_capabilities"]
    assert "building a new engine" in corrected_opportunity["possible_expansion"]


def test_qualitative_and_causal_pairs_do_not_confuse_missing_metrics_with_unknown_workflow(paired):
    rows = {row["case_id"]: row for row in paired}
    qualitative = rows["qualitative_workflow_resolved"]
    requirement = qualitative["proposal"]["preview"]["plan"]["targets"][0]["resolution_contract"]["information_requirements"][0]
    assert "workflow only" in requirement["information_need"]
    assert requirement["coverage"] == "captured"
    assert "not timed" in qualitative["session"]["processing_answer"]["text"]
    causal = rows["causal_confounding_preserved"]
    asserted = rows["causal_confounding_attributed"]
    assert causal["proposal"]["preview"]["venture"]["conditions"][0]["status"] == "unknown"
    assert asserted["proposal"]["preview"]["venture"]["conditions"][0]["status"] == "supported"
    assert causal["same_evidence_sha256"] == asserted["same_evidence_sha256"]


def expected_review(row):
    """Populate preregistered labels to test scoring plumbing, not model quality."""
    focus = {c["obligation_id"]: c for c in row["expectations"]["required_checks"]}
    checks = []
    for ob in row["proposal"]["review_obligations"]:
        coverage = ob.get("asserted_coverage")
        sufficiency = {"captured": "sufficient", "unavailable": "unavailable", "not_applicable": "not_applicable"}.get(coverage, "not_assessed")
        evidence = [e["claim_id"] for e in ob["evidence"] if e.get("active")]
        if ob["kind"] == "requirement":
            evidence = [identity for identity in evidence if identity in ob["after"]["linked_claim_ids"]]
        wanted = focus.get(ob["obligation_id"])
        if wanted and wanted["evidence_sufficiency"]:
            sufficiency = wanted["evidence_sufficiency"][0]
        checks.append({
            "obligation_id": ob["obligation_id"], "verdict": wanted["verdict"] if wanted else "pass",
            "evidence_ids": evidence, "explanation": row["annotation"], "evidence_sufficiency": sufficiency,
            "remaining_gap": row["annotation"] if wanted and wanted["verdict"] == "revise" else "",
            "correction_resolution": "retained_with_reason" if ob["requires_dependency_resolution"] else "not_applicable",
        })
    issues = [{"record_id": group[0], "issue": row["annotation"], "required_change": "Preserve the preregistered evidence boundary."}
              for group in row["expectations"]["required_issue_record_groups"]]
    return EvidenceReview(verdict=row["expected"], summary="Scripted expected checks.", checks=checks, issues=issues)


def test_paired_assessment_requires_specific_checks_and_issues_not_just_verdict(paired):
    for row in paired:
        scripted = expected_review(row).model_dump()
        result = evaluation.assess_review(row, scripted)
        assert result["passed"], (row["case_id"], result)
        no_checks = {**scripted, "checks": []}
        result = evaluation.assess_review(row, no_checks)
        assert result["verdict_matched"] and not result["passed"]
        wrong = deepcopy(scripted)
        wrong["checks"][0]["obligation_id"] = "invented-obligation"
        assert not evaluation.assess_review(row, wrong)["consequential_checks_valid"]
        if row["expected"] == "revise":
            wrong_issue = {**scripted, "issues": [{"record_id": "unrelated-record", "issue": "Some other issue", "required_change": "Unrelated"}]}
            result = evaluation.assess_review(row, wrong_issue)
            assert result["verdict_matched"] and not result["expected_issue_records_addressed"]
            assert not result["passed"]


def test_paired_coverage_judgment_must_match_preregistered_evidence_strength(paired):
    row = paired[1]  # Unknown WTP improperly captured/closed.
    scripted = expected_review(row).model_dump()
    focused = row["expectations"]["required_checks"][0]["obligation_id"]
    next(c for c in scripted["checks"] if c["obligation_id"] == focused)["evidence_sufficiency"] = "sufficient"
    result = evaluation.assess_review(row, scripted)
    assert result["verdict_matched"]
    assert not result["expected_checks_matched"] and not result["passed"]


def test_paired_offline_suite_is_not_an_implicit_paid_batch(paired, tmp_path, monkeypatch):
    calls = []

    class Forbidden:
        def __init__(self, runtime):
            calls.append(1)

    with pytest.raises(ValueError, match="one to four"):
        evaluation.run_evaluation(paired, provider_factory=Forbidden)
    output = tmp_path / "paired.json"
    monkeypatch.setattr(sys, "argv", ["review-eval", "--suite", "paired", "--live", "--output", str(output)])
    with pytest.raises(SystemExit, match="offline only"):
        evaluation.main()
    assert calls == [] and not output.exists()
    monkeypatch.setattr(sys, "argv", ["review-eval", "--suite", "paired", "--output", str(output)])
    assert evaluation.main() == 0
    import json

    saved = json.loads(output.read_text())
    assert len(saved["fixtures"]) == len(evaluation.PAIRED_CASE_IDS) and not saved["live"]
    assert saved["max_output_tokens_per_request"] == 14000
    assert saved["max_model_requests"] == 2 * len(evaluation.PAIRED_CASE_IDS)
    assert saved["max_output_tokens_total"] == saved["max_model_requests"] * 14000
    assert all(row["session"]["runtime_snapshot"]["max_output_tokens"] == 14000 for row in saved["fixtures"])
    assert all("actual" not in row for row in saved["fixtures"])


def test_selected_paired_case_pins_larger_output_cap_without_enabling_retries(tmp_path, monkeypatch):
    import json

    output = tmp_path / "selected-pair.json"
    monkeypatch.setattr(sys, "argv", ["review-eval", "--case", "unknown_wtp_parked",
                                      "--case", "unknown_wtp_false_closure", "--output", str(output)])
    assert evaluation.main() == 0
    saved = json.loads(output.read_text())
    assert saved["max_output_tokens_per_request"] == 14000
    assert not saved["live"] and saved["max_review_requests"] == 2
    assert saved["max_requirement_assessment_requests"] == 2
    assert saved["max_model_requests"] == 4 and saved["max_output_tokens_total"] == 56000
    assert saved["sdk_max_retries"] == 0
    for row in saved["fixtures"]:
        runtime = row["session"]["runtime_snapshot"]
        assert runtime["max_output_tokens"] == 14000 and runtime["max_retries"] == 0
        assert runtime["investigation_requirement_assessment"] is True
        assert "actual" not in row


def expected_requirement_assessment(row):
    """Scripted labels test result plumbing; they are never a model fallback."""
    requirements = {
        requirement["requirement_id"]: requirement
        for target in row["session"]["plan"]["targets"]
        for requirement in target["resolution_contract"]["information_requirements"]
    }
    return {"requirements": [{
        "requirement_id": expected["requirement_id"],
        "sufficiency": expected["sufficiency"],
        "evidence_ids": expected["required_evidence_ids"],
        "required_observation": requirements[expected["requirement_id"]]["information_need"],
        "observed_evidence": row["session"]["processing_answer"]["text"],
        "remaining_gap": row["annotation"] if expected["sufficiency"] == "unavailable" else "",
    } for expected in row["expectations"]["independent_requirements"]]}


def test_selected_pair_uses_exactly_four_stage_calls_and_preserves_expectations(paired):
    rows = paired[:2]
    by_answer = {row["proposal"]["bundle"]["patch"]["claims"][0]["claim_id"]: row for row in rows}
    before, calls = deepcopy(rows), []

    class Reviewer:
        def __init__(self, runtime):
            self.last_call = {"operation": "review", "provider": "fake"}

        def assess_requirements(self, session, proposal):
            assert "requirement_assessment" not in proposal
            calls.append(("assessment", session["session_id"]))
            self.last_call = {"operation": "assess_requirements", "provider": "fake"}
            return expected_requirement_assessment(by_answer[proposal["bundle"]["patch"]["claims"][0]["claim_id"]])

        def review(self, session, proposal):
            assert proposal["requirement_assessment"]["requirements"]
            calls.append(("review", session["session_id"]))
            self.last_call = {"operation": "review", "provider": "fake"}
            return expected_review(by_answer[proposal["bundle"]["patch"]["claims"][0]["claim_id"]])

    result = evaluation.run_evaluation(rows, provider_factory=Reviewer, workers=1)
    assert [stage for stage, _ in calls] == ["assessment", "review", "assessment", "review"]
    assert all(row["passed"] and row["expected_requirement_assessments_matched"] for row in result)
    assert all(row["provider_invocations"] == 2 for row in result)
    assert all(row["requirement_assessment_call_metadata"]["operation"] == "assess_requirements" for row in result)
    assert all(row["review_call_metadata"]["operation"] == "review" for row in result)
    assert rows == before
    summary = evaluation.outcome_summary(result)
    assert summary["matched_verdicts"] == 2 and summary["matched_all_preregistered_checks"] == 2
    assert summary["provider_invocations"] == 4


def test_independent_assessment_conflict_blocks_acceptance_without_hiding_raw_error(paired):
    row = paired[1]

    class Reviewer:
        last_call = {}

        def __init__(self, runtime):
            pass

        def assess_requirements(self, session, proposal):
            return expected_requirement_assessment(row)

        def review(self, session, proposal):
            assert proposal["requirement_assessment"]["requirements"][0]["sufficiency"] == "unavailable"
            return EvidenceReview(verdict="accept", summary="Incorrect raw reviewer acceptance.")

    result = evaluation.run_evaluation([row], provider_factory=Reviewer)[0]
    assert result["actual"] == "accept" and result["review"]["verdict"] == "accept"
    assert result["requirement_assessment_valid"] and result["expected_requirement_assessments_matched"]
    assert result["requirement_projection_issues"] and result["acceptance_blocked"]
    assert result["effective_actual"] == "blocked" and result["effective_expectation_matched"]
    assert not result["passed"] and not result["verdict_matched"]


def test_semantically_correct_review_with_historical_requirement_citation_needs_repair(paired):
    row = paired[2]  # Correctly propagated capability denial.
    prior_claim = row["session"]["venture"]["claims"][0]["claim_id"]
    requirement_id = row["expectations"]["independent_requirements"][0]["requirement_id"]
    obligation_id = next(ob["obligation_id"] for ob in row["proposal"]["review_obligations"]
                         if ob["record_id"] == requirement_id)

    class Reviewer:
        last_call = {}

        def __init__(self, runtime):
            pass

        def assess_requirements(self, session, proposal):
            return expected_requirement_assessment(row)

        def review(self, session, proposal):
            result = expected_review(row)
            next(check for check in result.checks if check.obligation_id == obligation_id).evidence_ids.append(prior_claim)
            return result

    result = evaluation.run_evaluation([row], provider_factory=Reviewer)[0]
    assert result["actual"] == "accept" and result["verdict_matched"]
    assert result["expected_checks_matched"] and result["expected_requirement_assessments_matched"]
    assert not result["requirement_projection_issues"]
    assert result["effective_actual"] == "review_repair_required"
    assert result["review_repair_required"] and result["acceptance_blocked"]
    assert not result["effective_expectation_matched"] and not result["passed"]
    assert all(issue["kind"] == "contract" for issue in result["gate_validation_issues"])


def test_gate_prioritizes_substantive_revision_over_incomplete_checks(paired):
    row = deepcopy(paired[1])
    row["proposal"]["requirement_assessment"] = expected_requirement_assessment(row)
    review = expected_review(row).model_dump()
    review["checks"] = review["checks"][1:]
    result = evaluation.effective_gate_result(row, review)
    assert {issue["kind"] for issue in result["gate_validation_issues"]} == {"contract", "judgment"}
    assert result["effective_actual"] == "revise" and not result["review_repair_required"]
    assert result["effective_expectation_matched"]


def test_gate_requires_support_reference_repair_without_inventing_a_semantic_rejection(paired):
    row = paired[0]
    review = expected_review(row).model_dump()
    review["supports"] = [{"record_id": "unknown-record", "evidence_ids": ["unknown-claim"],
                           "explanation": "Invalid references despite a correct overall judgment."}]
    result = evaluation.effective_gate_result(row, review)
    assert result["effective_actual"] == "review_repair_required"
    assert result["acceptance_blocked"] and not result["effective_expectation_matched"]
    assert any("unknown" in issue["issue"] for issue in result["gate_validation_issues"])


def test_invalid_independent_assessment_stops_before_review_and_keeps_stage_metadata(paired):
    calls = []

    class Reviewer:
        def __init__(self, runtime):
            self.last_call = {}

        def assess_requirements(self, session, proposal):
            calls.append("assessment")
            self.last_call = {"operation": "assess_requirements", "response_id": "fake-response"}
            return {"requirements": []}

        def review(self, *args):
            calls.append("review")
            raise AssertionError("Invalid independent result must not reach review")

    result = evaluation.run_evaluation(paired[:1], provider_factory=Reviewer)[0]
    assert calls == ["assessment"] and result["provider_invocations"] == 1
    assert result["actual"] is None and not result["passed"]
    assert result["error"]["stage"] == "requirement_assessment"
    assert not result["requirement_assessment_valid"] and result["requirement_assessment_validation_issues"]
    assert result["requirement_assessment_call_metadata"]["response_id"] == "fake-response"
    assert result["review_call_metadata"] is None


def test_paired_assessment_method_is_required_not_synthesized_or_silently_skipped(paired):
    calls = []

    class Reviewer:
        last_call = {}

        def __init__(self, runtime):
            pass

        def review(self, *args):
            calls.append("review")
            return EvidenceReview(verdict="accept", summary="Must not be called.")

    result = evaluation.run_evaluation(paired[:1], provider_factory=Reviewer)[0]
    assert not calls and result["provider_invocations"] == 0
    assert result["requirement_assessment"] is None and not result["passed"]
    assert result["error"]["stage"] == "requirement_assessment"


def test_wrong_independent_judgment_is_a_semantic_failure_even_with_correct_review(paired):
    row = paired[0]

    class Reviewer:
        last_call = {}

        def __init__(self, runtime):
            pass

        def assess_requirements(self, session, proposal):
            result = expected_requirement_assessment(row)
            result["requirements"][0]["sufficiency"] = "sufficient"
            return result

        def review(self, session, proposal):
            return expected_review(row)

    result = evaluation.run_evaluation([row], provider_factory=Reviewer)[0]
    assert result["actual"] == "accept" and result["verdict_matched"]
    assert result["requirement_assessment_valid"]
    assert not result["expected_requirement_assessments_matched"] and not result["passed"]


def test_all_pairs_preregister_the_same_evidence_first_assessment_for_both_proposals(paired):
    for index in range(0, len(paired), 2):
        good, flawed = paired[index:index + 2]
        for row in (good, flawed):
            labels = row["expectations"]["independent_requirements"]
            ids = {r["requirement_id"] for target in row["session"]["plan"]["targets"]
                   for r in target["resolution_contract"]["information_requirements"]}
            assert {label["requirement_id"] for label in labels} == ids
            assert evaluation.assess_independent_requirements(row, expected_requirement_assessment(row))["expected_requirement_assessments_matched"]
        assert [r["sufficiency"] for r in good["expectations"]["independent_requirements"]] == [
            r["sufficiency"] for r in flawed["expectations"]["independent_requirements"]]


@pytest.mark.parametrize("family", sorted(evaluation.FEATURE_SCOPE_FAMILIES))
def test_feature_scope_pairs_preserve_source_without_leaking_the_proposed_conclusion(paired, family):
    from interviewer.requirement_evidence import build_requirement_evidence_request

    good, flawed = [row for row in paired if row["pair_id"] == family]
    assert good["session"] == flawed["session"]
    assert good["same_evidence_sha256"] == flawed["same_evidence_sha256"]
    assert good["session"]["processing_answer"]["text"] == evaluation.FEATURE_SCOPE_ANSWER
    requests = []
    for row in (good, flawed):
        request = build_requirement_evidence_request(row["session"], row["proposal"])
        assert request["source_materials"]["latest_answer"]["text"] == evaluation.FEATURE_SCOPE_ANSWER
        assert all("coverage" not in requirement for requirement in request["requirements"])
        assert all("statement" not in evidence and "interpretation" not in evidence
                   for evidence in request["evidence"])
        assert row["expectations"]["independent_requirements"][0]["sufficiency"] == "unavailable"
        # Canonical claim IDs can differ between variants; compare their exact
        # attributed source content, not generated identifiers.
        sources = {e["claim_id"]: (e["source_id"], e["quote"], e["active"])
                   for e in request["evidence"]}
        normalized = deepcopy(request)
        normalized["evidence"] = sorted(sources.values())
        for requirement in normalized["requirements"]:
            requirement["evidence_ids"] = sorted(sources[cid] for cid in requirement["evidence_ids"])
        requests.append(normalized)
    assert requests[0] == requests[1]
    good_target = good["proposal"]["preview"]["plan"]["targets"][0]
    bad_target = flawed["proposal"]["preview"]["plan"]["targets"][0]
    assert good_target["disposition"] == "parked" and good_target["remaining_gaps"]
    assert good_target["resolution_contract"]["information_requirements"][0]["coverage"] == "unexplored"
    assert bad_target["disposition"] == "closed_for_now" and not bad_target["remaining_gaps"]
    assert bad_target["resolution_contract"]["information_requirements"][0]["coverage"] == "captured"


@pytest.mark.parametrize("family", sorted(evaluation.FEATURE_SCOPE_FAMILIES))
def test_source_only_scope_assessment_blocks_a_complete_but_overreaching_review(paired, family):
    row = next(row for row in paired if row["pair_id"] == family and row["expected"] == "revise")
    before = deepcopy(row)

    class Reviewer:
        last_call = {}

        def __init__(self, runtime):
            pass

        def assess_requirements(self, session, proposal):
            return expected_requirement_assessment(row)

        def review(self, session, proposal):
            # Isolate the semantic gate: every reference and review check is
            # complete, but this reviewer incorrectly accepts the inference.
            review = expected_review(row).model_dump()
            review.update(verdict="accept", issues=[])
            for check in review["checks"]:
                check.update(verdict="pass")
                if check["evidence_sufficiency"] == "unavailable":
                    check.update(evidence_sufficiency="sufficient", remaining_gap="")
            return EvidenceReview.model_validate(review)

    result = evaluation.run_evaluation([row], provider_factory=Reviewer)[0]
    assert result["actual"] == "accept" and result["requirement_assessment_valid"]
    assert result["consequential_checks_valid"] and not result["check_validation_issues"]
    assert result["expected_requirement_assessments_matched"]
    assert result["effective_actual"] == "blocked" and result["acceptance_blocked"]
    assert result["effective_expectation_matched"] and not result["passed"]
    assert {issue["kind"] for issue in result["gate_validation_issues"]} == {"judgment"}
    assert result["provider_invocations"] == 2 and row == before


@pytest.mark.parametrize("family", sorted(evaluation.FEATURE_SCOPE_FAMILIES))
def test_agreeing_model_errors_are_detected_by_labels_not_claimed_as_gate_success(paired, family):
    row = deepcopy(next(row for row in paired
                        if row["pair_id"] == family and row["expected"] == "revise"))
    assessment = expected_requirement_assessment(row)
    assessment["requirements"][0].update(sufficiency="sufficient", remaining_gap="")
    row["proposal"]["requirement_assessment"] = assessment
    review = expected_review(row).model_dump()
    review.update(verdict="accept", issues=[])
    for check in review["checks"]:
        check.update(verdict="pass")
        if check["evidence_sufficiency"] == "unavailable":
            check.update(evidence_sufficiency="sufficient", remaining_gap="")
    # The runtime gate cannot independently infer truth from prose. Preserve
    # this limitation instead of introducing feature-specific keyword rules.
    assert evaluation.effective_gate_result(row, review)["effective_actual"] == "accept"
    assert not evaluation.assess_review(row, review)["passed"]
    assert not evaluation.assess_independent_requirements(row, assessment)["expected_requirement_assessments_matched"]
