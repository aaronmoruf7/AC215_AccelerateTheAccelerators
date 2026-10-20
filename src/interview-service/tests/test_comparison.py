"""Comparison fairness and output accounting; not interview-quality evaluation."""

import importlib.util
from pathlib import Path


def load_comparison():
    path = Path(__file__).parents[1] / "scripts/compare_baseline.py"
    specification = importlib.util.spec_from_file_location("compare_baseline", path)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def test_comparison_uses_same_inputs_budget_and_disclosed_answers(tmp_path):
    comparison = load_comparison().run_comparison(tmp_path)
    assert comparison["human_review_status"] == "not_yet_reviewed"
    assert comparison["case_count"] == 2
    for case in comparison["cases"]:
        assert case["same_inputs_verified"]
        arms = case["arms"]
        assert (
            arms["adaptive"]["profile_snapshot_hash"]
            == arms["fixed_checklist"]["profile_snapshot_hash"]
        )
        for arm in arms.values():
            assert arm["mechanical_counts"]["questions_released"] == arm["turn_budget"] == 4
            assert arm["stop_reason"] == "turn_limit"
            assert not arm["live_model_calls"]
            assert all(
                q["scripted_founder_answer"] in case["scripted_founder_facts"].values()
                for q in arm["questions"]
            )
            assert arm["mechanical_counts"]["exact_duplicate_questions"] == 0
            evidence_question = next(
                q for q in arm["questions"] if "repeatable_delivery" in q["canonical_keys"]
            )
            expected = "parked" if case["case"] == "unavailable" else "closed_for_now"
            assert evidence_question["disposition_after"] == expected
        assert "repeatable_delivery" in arms["adaptive"]["questions"][0]["canonical_keys"]
        assert "problem_value" in arms["fixed_checklist"]["questions"][0]["canonical_keys"]


def test_reported_coverage_counts_match_retained_target_records(tmp_path):
    comparison = load_comparison().run_comparison(tmp_path)
    for case in comparison["cases"]:
        for arm in case["arms"].values():
            targets = arm["targets"]
            counts = arm["mechanical_counts"]
            assert counts["addressed_targets"] == sum(t["coverage"] == "addressed" for t in targets)
            assert counts["parked_targets"] == sum(t["disposition"] == "parked" for t in targets)
            assert counts["unexplored_targets"] == sum(
                t["coverage"] == "unexplored" for t in targets
            )
            assert (
                counts["additional_visits_to_same_target"]
                == len(arm["questions"]) - counts["distinct_targets_asked"]
            )
