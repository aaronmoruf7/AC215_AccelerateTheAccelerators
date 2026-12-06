"""Inspect Google demo prerequisites without generation or default credential reads.

Default: local configuration, installed modules/CLI and frozen corpus files only.
--cloud-checks explicitly permits ADC refresh and read-only billing/API requests.
Tokens, credential files and raw cloud error bodies are never displayed.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from interviewer.configuration import ROOT, Configuration
from interviewer.corpus_release import verify_release


def _installed(module):
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def run_preflight(
    runtime, *, release, data_dir=None, environ=None, cloud_checks=False,
    runner=subprocess.run, which=shutil.which, installed=_installed, verifier=verify_release,
):
    """Return non-secret check results; inject boundaries for credential-free tests."""
    env = os.environ if environ is None else environ
    checks = {}

    def check(name, passed, detail):
        checks[name] = {"passed": bool(passed), "detail": detail}

    project = runtime.get("google_project_id") or ""
    gcloud = which("gcloud")
    check("google_provider", runtime.get("provider") == "google_vertex",
          "Set INTERVIEWER_LLM_PROVIDER=google_vertex before loading configuration.")
    check("project_id", bool(re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project)),
          "Use the actual project ID from the console, not a name, account email or billing ID.")
    check("gcloud_available", bool(gcloud),
          "Local ADC setup needs gcloud on PATH; macOS: brew install --cask gcloud-cli.")
    check("google_sdk", installed("google.genai"), "Install uv sync --frozen --extra google --extra embeddings.")
    check("embedding_dependency", installed("sentence_transformers"),
          "Real embeddings require the embeddings extra; model weights are not loaded by this check.")
    check("documented_model_settings", all(
        runtime.get(key) in {"gemini-3.5-flash", "gemini-3.8-flash"} for key in ("updater_model", "planner_model")
    ) and runtime.get("reasoning_effort") in {"low", "medium", "high"}
          and runtime.get("google_location") in {"global", "us", "eu"}
          and not runtime.get("include_thoughts", False),
          "This checker recognizes the locally exercised 3.5/3.8 Flash configurations; it does not establish model access, reliability or judgment quality.")
    database = env.get("DATABASE_URL", "")
    check("database_configured", database.startswith(
        ("sqlite:///", "postgresql://", "postgres://", "postgresql+psycopg://")
    ), "Set DATABASE_URL explicitly. This check does not connect to the database or inspect its index.")
    release_id = None
    try:
        verified = verifier(release, data_dir=data_dir or env.get("INTERVIEWER_DATA_DIR"))
        release_id = verified["manifest"]["release_id"]
        check("frozen_release", True, "Manifest, matching snapshot files and settings verified locally.")
    except Exception as exc:
        check("frozen_release", False,
              f"Release verification failed ({type(exc).__name__}); restore the matching manifest/snapshot or select a reviewed release.")
    offline_passed = all(item["passed"] for item in checks.values())
    cloud, billing_account = {}, None
    if cloud_checks:
        prerequisites = all(checks[key]["passed"] for key in ("google_provider", "project_id", "gcloud_available"))
        if not prerequisites:
            cloud["cloud_prerequisites"] = {"passed": False, "detail": "Cloud checks skipped until provider, project and gcloud are configured."}
        else:
            commands = {
                "adc_refresh": [gcloud, "auth", "application-default", "print-access-token", "--quiet"],
                "project_billing": [gcloud, "billing", "projects", "describe", project, "--format=json", "--quiet"],
                "ai_api_enabled": [gcloud, "services", "list", "--enabled", f"--project={project}",
                                   "--filter=config.name=aiplatform.googleapis.com", "--format=value(config.name)", "--quiet"],
            }
            for name, command in commands.items():
                try:
                    result = runner(
                        command, stdout=subprocess.DEVNULL if name == "adc_refresh" else subprocess.PIPE,
                        stderr=subprocess.DEVNULL, text=True, timeout=60, check=False,
                    )
                    passed = result.returncode == 0
                    if passed and name == "project_billing":
                        billing = json.loads(result.stdout)
                        billing_account = billing.get("billingAccountName") or None
                        passed = billing.get("billingEnabled") is True and bool(billing_account)
                    if passed and name == "ai_api_enabled":
                        passed = "aiplatform.googleapis.com" in result.stdout.splitlines()
                    cloud[name] = {"passed": passed}
                except Exception as exc:
                    cloud[name] = {"passed": False, "error_type": type(exc).__name__}
    cloud_passed = all(item["passed"] for item in cloud.values()) if cloud_checks else None
    return {
        "schema_version": 1,
        "passed": offline_passed and (cloud_passed if cloud_checks else True),
        "offline_passed": offline_passed,
        "checks": checks,
        "cloud_checks_requested": cloud_checks,
        "cloud_checks_passed": cloud_passed,
        "cloud_checks": cloud,
        "project_id": project or None,
        "billing_account": billing_account,
        "release_id": release_id,
        "generation_verified": False,
        "credit_eligibility_verified": False,
        "limits": [
            "No model generation is performed. A pass is prerequisite evidence, not proof of live execution or model access.",
            "Default checks do not read credential files, refresh tokens, contact Google, open a database, or load embedding weights.",
            "Optional cloud checks refresh ADC with token output discarded; billing/API reads use the separate gcloud CLI identity.",
            "Compare the linked billing account with the course grant in Console; these checks do not verify credit balance, eligibility or inference IAM.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--cloud-checks", action="store_true",
                        help="Explicitly allow ADC refresh and read-only Google billing/API checks; no generation")
    args = parser.parse_args(argv)
    try:
        result = run_preflight(
            Configuration().runtime,
            release=args.release or os.getenv("CORPUS_RELEASE_MANIFEST") or ROOT / "data/releases/ms2-local-v2.json",
            data_dir=args.data_dir, cloud_checks=args.cloud_checks,
        )
    except Exception as exc:
        result = {"passed": False, "error_type": type(exc).__name__,
                  "detail": "Could not inspect configuration; check provider and local config files.",
                  "generation_verified": False, "credit_eligibility_verified": False}
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
