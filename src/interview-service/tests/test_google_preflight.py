"""All cloud boundaries are fakes; never inspect real ADC or call Google."""

import importlib.util
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def preflight():
    path = Path(__file__).parents[1] / "scripts/google_preflight.py"
    spec = importlib.util.spec_from_file_location("google_preflight_test_module", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RUNTIME = {
    "provider": "google_vertex", "google_project_id": "course-test-project",
    "google_location": "global", "updater_model": "gemini-3.8-flash",
    "planner_model": "gemini-3.8-flash", "reasoning_effort": "medium", "include_thoughts": False,
}


def options(**overrides):
    return {
        "release": Path("synthetic-release.json"),
        "environ": {"DATABASE_URL": "postgresql://user:secret-password@example.invalid/db"},
        "which": lambda name: "/fake/bin/gcloud",
        "installed": lambda module: True,
        "verifier": lambda *a, **kw: {"manifest": {"release_id": "synthetic-v2"}},
        **overrides,
    }


def test_default_is_offline_without_credential_or_cloud_actions(preflight):
    def forbidden(*args, **kwargs):
        raise AssertionError("No process or cloud request is allowed by default")

    result = preflight.run_preflight(RUNTIME, **options(runner=forbidden))
    assert result["passed"] and result["offline_passed"]
    assert result["cloud_checks"] == {} and result["cloud_checks_passed"] is None
    assert result["generation_verified"] is result["credit_eligibility_verified"] is False
    assert "secret-password" not in json.dumps(result)


def test_missing_dependencies_project_and_cli_fail_without_network(preflight):
    result = preflight.run_preflight(
        {**RUNTIME, "google_project_id": "student@example.edu"},
        **options(which=lambda name: None, installed=lambda module: False, cloud_checks=True),
    )
    assert not result["passed"]
    assert not result["checks"]["project_id"]["passed"]
    assert not result["checks"]["gcloud_available"]["passed"]
    assert not result["checks"]["google_sdk"]["passed"]
    assert not result["cloud_checks"]["cloud_prerequisites"]["passed"]


def test_optional_cloud_checks_discard_tokens_and_only_read_metadata(preflight):
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        assert kwargs["stderr"] == subprocess.DEVNULL and kwargs["timeout"] == 60
        if "print-access-token" in command:
            assert kwargs["stdout"] == subprocess.DEVNULL
            return SimpleNamespace(returncode=0, stdout=None)
        assert kwargs["stdout"] == subprocess.PIPE
        if "billing" in command:
            return SimpleNamespace(returncode=0, stdout=json.dumps({
                "billingEnabled": True, "billingAccountName": "billingAccounts/COURSE-EXAMPLE",
                "unexpected_sensitive_field": "must-not-be-persisted",
            }))
        return SimpleNamespace(returncode=0, stdout="aiplatform.googleapis.com\n")

    result = preflight.run_preflight(RUNTIME, **options(cloud_checks=True, runner=run))
    assert result["passed"] and result["cloud_checks_passed"]
    assert result["billing_account"] == "billingAccounts/COURSE-EXAMPLE"
    assert len(calls) == 3
    assert all("generate" not in " ".join(command) and "enable" not in command for command in calls)
    assert "must-not-be-persisted" not in json.dumps(result)


@pytest.mark.parametrize("billing,services", [
    ({"billingEnabled": False, "billingAccountName": "billingAccounts/example"}, "aiplatform.googleapis.com"),
    ({"billingEnabled": True, "billingAccountName": "billingAccounts/example"}, ""),
])
def test_disabled_billing_or_api_cannot_pass(preflight, billing, services):
    def run(command, **kwargs):
        return SimpleNamespace(returncode=0, stdout=json.dumps(billing) if "billing" in command else services)

    result = preflight.run_preflight(RUNTIME, **options(cloud_checks=True, runner=run))
    assert not result["passed"] and not result["cloud_checks_passed"]


def test_errors_are_sanitized_and_release_failure_is_not_success(preflight):
    def fail(*args, **kwargs):
        raise ValueError("secret credentials or provider response")

    result = preflight.run_preflight(RUNTIME, **options(verifier=fail, cloud_checks=True, runner=fail))
    assert not result["passed"] and not result["checks"]["frozen_release"]["passed"]
    assert "secret credentials" not in json.dumps(result)
    assert all(row["error_type"] == "ValueError" for row in result["cloud_checks"].values())


def test_different_model_requires_separate_compatibility_review(preflight):
    result = preflight.run_preflight({**RUNTIME, "planner_model": "unreviewed-model"}, **options())
    assert not result["checks"]["documented_model_settings"]["passed"]


def test_current_35_baseline_is_recognized_without_claiming_generation(preflight):
    runtime = {**RUNTIME, "updater_model": "gemini-3.5-flash", "planner_model": "gemini-3.5-flash"}
    result = preflight.run_preflight(runtime, **options())
    assert result["checks"]["documented_model_settings"]["passed"]
    assert result["generation_verified"] is False
