#!/usr/bin/env bash
# Deploy only the two approved preview services. No IAM/resource provisioning.
set -euo pipefail
umask 077

die() { printf 'Preview deployment stopped: %s\n' "$*" >&2; exit 1; }
[[ $# -eq 0 ]] || die 'Configure INTERVIEW_IMAGE and API_IMAGE in the environment; no arguments are accepted.'
readonly project=ac215-aaron region=us-east1
readonly backend=interview-ms3-preview api=api-ms3-preview
readonly service_account=interview-ms3-preview@ac215-aaron.iam.gserviceaccount.com
readonly sql_instance=ac215-aaron:us-east1:accelerator-db
readonly database_secret=interview-ms3-preview-database-url:1

for configured_project in "${GOOGLE_CLOUD_PROJECT:-$project}" "${CLOUDSDK_CORE_PROJECT:-$project}"; do
  [[ "$configured_project" == "$project" ]] || die 'This script is restricted to project ac215-aaron.'
done
validate_image() {
  local image=$1 prefix="us-east1-docker.pkg.dev/ac215-aaron/accelerator/$2@sha256:"
  [[ "$image" == "$prefix"* && "${image#"$prefix"}" =~ ^[a-f0-9]{64}$ ]] || die 'Use the matching approved ac215-aaron preview repository with an explicit sha256 digest; tags and other registries/projects/repositories are refused.'
}
validate_image "${INTERVIEW_IMAGE:-}" "$backend"
validate_image "${API_IMAGE:-}" "$api"
command -v gcloud >/dev/null || die 'gcloud is required.'
command -v python3 >/dev/null || die 'Python 3 is required for policy validation.'
work_dir=$(mktemp -d)
trap 'rm -rf "$work_dir"' EXIT

check_policy() {
  python3 - "$1" <<'PY'
import json, sys
p = json.load(open(sys.argv[1]))
bindings = p.get('bindings', []) if isinstance(p, dict) else None
if not isinstance(bindings, list):
    raise SystemExit('Cannot validate IAM policy; no deployment authorized.')
for b in bindings:
    if not isinstance(b, dict) or not isinstance(b.get('members', []), list):
        raise SystemExit('Malformed IAM binding; no deployment authorized.')
    if any(m in {'allUsers', 'allAuthenticatedUsers'} for m in b.get('members', [])):
        raise SystemExit('Public IAM principal found; ask the owner to review access. No policy changes are made here.')
PY
}

check_service() {
  local name=$1
  gcloud run services describe "$name" --project="$project" --region="$region" --format=json > "$work_dir/$name.json"
  python3 - "$work_dir/$name.json" "$name" <<'PY'
import json, sys
s = json.load(open(sys.argv[1]))
if not isinstance(s, dict) or s.get('metadata', {}).get('name') != sys.argv[2]:
    raise SystemExit('Unexpected service metadata; refusing deployment.')
annotations = s.get('metadata', {}).get('annotations', {})
disabled = annotations.get('run.googleapis.com/invoker-iam-disabled', False)
if str(disabled).lower() not in {'false', '0'} or s.get('invokerIamDisabled', False):
    raise SystemExit('Invoker IAM check is disabled or unknown; owner action required.')
PY
  gcloud run services get-iam-policy "$name" --project="$project" --region="$region" --format=json > "$work_dir/$name-policy.json"
  check_policy "$work_dir/$name-policy.json"
}

ready_url() {
  python3 - "$work_dir/$1.json" <<'PY'
import json, sys
from urllib.parse import urlsplit
s = json.load(open(sys.argv[1]))
conditions = s.get('status', {}).get('conditions', [])
if not any(c.get('type') == 'Ready' and str(c.get('status')).lower() == 'true' for c in conditions):
    raise SystemExit('Service is not Ready; resolve its saved deployment error before continuing.')
url = s.get('status', {}).get('url', '')
u = urlsplit(url)
if (u.scheme != 'https' or not u.hostname or not u.hostname.endswith('.run.app')
        or u.username or u.password or u.port or u.path not in {'', '/'} or u.query or u.fragment):
    raise SystemExit('Ready service has no valid Cloud Run status.url; no audience will be guessed.')
print(url.rstrip('/'))
PY
}

# Inspect both existing preview services before the first mutation. Failed or
# unreadable metadata/policies stop the script; errors are never treated as absence.
gcloud projects get-iam-policy "$project" --format=json > "$work_dir/project-policy.json"
check_policy "$work_dir/project-policy.json"
gcloud run services list --project="$project" --region="$region" --format=json > "$work_dir/services.json"
python3 - "$work_dir/services.json" "$work_dir/existing" <<'PY'
import json, sys
services = json.load(open(sys.argv[1]))
if not isinstance(services, list) or any(not isinstance(s, dict) or not isinstance(s.get('metadata', {}).get('name'), str) for s in services):
    raise SystemExit('Cannot establish existing services; no deployment authorized.')
with open(sys.argv[2], 'w') as f:
    for s in services:
        if s['metadata']['name'] in {'interview-ms3-preview', 'api-ms3-preview'}:
            f.write(s['metadata']['name'] + '\n')
PY
while IFS= read -r existing; do check_service "$existing"; done < "$work_dir/existing"

common=(--project="$project" --region="$region" --platform=managed
  --service-account="$service_account" --set-cloudsql-instances="$sql_instance"
  --set-secrets="DATABASE_URL=$database_secret" --invoker-iam-check
  --cpu=1 --max-instances=1 --min-instances=0 --concurrency=2 --quiet)

printf 'Deploying private synthetic interview preview; no model calls are requested.\n'
gcloud run deploy "$backend" "${common[@]}" --image="$INTERVIEW_IMAGE" \
  --memory=2Gi --timeout=900 --port=8000 \
  --set-env-vars='INTERVIEW_MODE=demo,INTERVIEWER_ORCHESTRATION=legacy,EMBEDDING_BACKEND=sentence_transformers,CORPUS_RELEASE_MANIFEST=/app/data/releases/ms2-local-v2.json,HF_HUB_OFFLINE=1,OMP_NUM_THREADS=2,MKL_NUM_THREADS=2,OPENBLAS_NUM_THREADS=2,TOKENIZERS_PARALLELISM=false'
check_service "$backend"
backend_url=$(ready_url "$backend")

printf 'Deploying private API preview with the ready backend URL as IAM audience.\n'
gcloud run deploy "$api" "${common[@]}" --image="$API_IMAGE" \
  --memory=1Gi --timeout=360 --port=8080 \
  --set-env-vars="MODEL_DIR=/models,MODEL_VARIANT=form,INTERVIEW_AUTH_MODE=iam,INTERVIEW_SERVICE_URL=$backend_url,INTERVIEW_TOKEN_AUDIENCE=$backend_url,OMP_NUM_THREADS=2,MKL_NUM_THREADS=2,OPENBLAS_NUM_THREADS=2"
check_service "$api"
api_url=$(ready_url "$api")
printf 'Private preview services are Ready.\nInterview: %s\nAPI: %s\n' "$backend_url" "$api_url"
printf 'Deployment readiness is not lifecycle or access verification. Run the explicit synthetic verifier and anonymous-access checks separately.\n'
