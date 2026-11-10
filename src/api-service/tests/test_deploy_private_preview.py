"""Execute shell guards against a fake CLI; no cloud, credentials or models."""

import json
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/deploy_private_preview.sh"
REGISTRY = "us-east1-docker.pkg.dev/ac215-aaron/accelerator/"
INTERVIEW_IMAGE = REGISTRY + "interview-ms3-preview@sha256:" + "a" * 64
API_IMAGE = REGISTRY + "api-ms3-preview@sha256:" + "b" * 64

FAKE = '''#!/usr/bin/env python3
import json, os, pathlib, sys
a=sys.argv[1:]
log=pathlib.Path(os.environ['FAKE_LOG'])
prior=[json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
with log.open('a') as f: f.write(json.dumps(a)+'\\n')
mode=os.environ.get('FAKE_MODE','')
if a[:2]==['projects','get-iam-policy']:
    print(json.dumps({'bindings':[{'members':['allUsers']}]} if mode=='project_public' else {}))
elif a[:3]==['run','services','list']:
    print(json.dumps([{'metadata':{'name':n}} for n in ('interview-ms3-preview','api-ms3-preview','api-service') if mode!='api_absent' or n!='api-ms3-preview']))
elif a[:3]==['run','services','describe']:
    n=a[3]; deployed=any(row[:3]==['run','deploy',n] for row in prior)
    ready=deployed and mode!=('backend_not_ready' if n.startswith('interview') else 'api_not_ready')
    url='https://'+n+'-actual.us-east1.run.app'
    if mode=='invalid_url' and n.startswith('interview'): url='https://wrong.example'
    print(json.dumps({'metadata':{'name':n,'annotations':{'run.googleapis.com/invoker-iam-disabled':'true' if mode=='disabled_backend' and n.startswith('interview') else 'false'}},'status':{'conditions':[{'type':'Ready','status':str(ready)}],**({'url':url} if ready else {})}}))
elif a[:3]==['run','services','get-iam-policy']:
    if mode=='unreadable_policy': sys.exit(1)
    print(json.dumps({'bindings':[{'members':['allAuthenticatedUsers']}]} if mode=='public_api' and a[3]=='api-ms3-preview' else {}))
elif a[:2]==['run','deploy']:
    print('fake deployment only')
else:
    sys.exit('Unexpected command; fake refuses it: '+repr(a))
'''


def run(tmp_path, mode="", **overrides):
    fake = tmp_path / "gcloud"
    fake.write_text(FAKE)
    fake.chmod(0o700)
    log = tmp_path / "commands.jsonl"
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}",
           "INTERVIEW_IMAGE": INTERVIEW_IMAGE, "API_IMAGE": API_IMAGE, "FAKE_LOG": str(log),
           "FAKE_MODE": mode, "GOOGLE_CLOUD_PROJECT": "ac215-aaron",
           "CLOUDSDK_CORE_PROJECT": "ac215-aaron", **overrides}
    result = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True)
    calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return result, calls


@pytest.mark.parametrize("overrides", [
    {"INTERVIEW_IMAGE": "image:latest"}, {"API_IMAGE": ""},
    {"GOOGLE_CLOUD_PROJECT": "other-project"},
    {"CLOUDSDK_CORE_PROJECT": "other-project"},
    {"INTERVIEW_IMAGE": INTERVIEW_IMAGE.replace("ac215-aaron", "another-project")},
    {"API_IMAGE": INTERVIEW_IMAGE},
])
def test_invalid_images_or_project_stop_before_cli(tmp_path, overrides):
    result, calls = run(tmp_path, **overrides)
    assert result.returncode != 0
    assert calls == []


@pytest.mark.parametrize("mode", ["public_api", "disabled_backend", "project_public", "unreadable_policy"])
def test_unsafe_or_unknown_access_stops_before_any_deploy(tmp_path, mode):
    result, calls = run(tmp_path, mode)
    assert result.returncode != 0
    assert not any(row[:2] == ["run", "deploy"] for row in calls)


@pytest.mark.parametrize("mode", ["backend_not_ready", "invalid_url"])
def test_backend_must_be_ready_with_actual_url_before_api(tmp_path, mode):
    result, calls = run(tmp_path, mode)
    assert result.returncode != 0
    assert [row[2] for row in calls if row[:2] == ["run", "deploy"]] == ["interview-ms3-preview"]


def test_deploys_only_private_preview_and_forwards_actual_audience(tmp_path):
    result, calls = run(tmp_path)
    assert result.returncode == 0, result.stderr
    deployments = [row for row in calls if row[:2] == ["run", "deploy"]]
    assert [row[2] for row in deployments] == ["interview-ms3-preview", "api-ms3-preview"]
    first = calls.index(deployments[0])
    for name in ("interview-ms3-preview", "api-ms3-preview"):
        assert any(row[:4] == ["run", "services", "get-iam-policy", name] for row in calls[:first])
    for row in deployments:
        assert "--project=ac215-aaron" in row and "--region=us-east1" in row
        assert "--invoker-iam-check" in row
        assert "--set-secrets=DATABASE_URL=interview-ms3-preview-database-url:1" in row
        assert "--set-cloudsql-instances=ac215-aaron:us-east1:accelerator-db" in row
        assert "--max-instances=1" in row and "--min-instances=0" in row
        assert "--concurrency=2" in row and "--cpu=1" in row
        assert "--service-account=interview-ms3-preview@ac215-aaron.iam.gserviceaccount.com" in row
        assert not any(arg.startswith(("--allow-unauthenticated", "--no-invoker", "--command", "--args")) for arg in row)
    assert "--memory=2Gi" in deployments[0] and "--timeout=900" in deployments[0]
    assert "--memory=1Gi" in deployments[1] and "--timeout=360" in deployments[1]
    assert "INTERVIEW_MODE=demo" in next(arg for arg in deployments[0] if arg.startswith("--set-env-vars="))
    env = next(arg for arg in deployments[1] if arg.startswith("--set-env-vars="))
    actual = "https://interview-ms3-preview-actual.us-east1.run.app"
    assert f"INTERVIEW_TOKEN_AUDIENCE={actual}" in env
    assert f"INTERVIEW_SERVICE_URL={actual}" in env and "INTERVIEW_AUTH_MODE=iam" in env
    assert all("api-service" not in row for row in calls)
    assert not any("add-iam-policy-binding" in row or "set-iam-policy" in row or "access" in row for row in calls)


def test_api_ready_failure_is_not_reported_as_success(tmp_path):
    result, _ = run(tmp_path, "api_not_ready")
    assert result.returncode != 0
    assert "Private preview services are Ready" not in result.stdout


def test_absent_api_is_created_only_under_approved_name(tmp_path):
    result, calls = run(tmp_path, "api_absent")
    assert result.returncode == 0, result.stderr
    deployments = [row for row in calls if row[:2] == ["run", "deploy"]]
    assert [row[2] for row in deployments] == ["interview-ms3-preview", "api-ms3-preview"]
