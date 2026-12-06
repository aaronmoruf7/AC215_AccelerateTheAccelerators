#!/usr/bin/env bash
# One-time setup so GitHub Actions can deploy to GKE without a key file.
#
#     ./scripts/setup-cicd.sh
#
# Safe to rerun. Prints the two values to put in the workflow at the end.
#
# What this builds, and why it is not just a service account key:
#
# A service account JSON key is a password that never expires. Put one in a
# GitHub secret and it is one leaked log line away from being someone else's
# credential, with no way to tell it was used. Workload Identity Federation
# instead lets GitHub *prove* which workflow is running: Actions mints a
# short-lived OIDC token saying "this is repo X, ref Y", Google checks the
# signature against GitHub's public keys, and hands back an access token that
# lasts an hour. Nothing long-lived exists anywhere.
#
#   GitHub Actions ──OIDC token──▶ workload identity pool `github`
#                                        │  provider verifies the issuer
#                                        │  and the attribute condition
#                                        ▼
#                                  github-deploy@ac215-aaron
#                                        │  roles/container.developer
#                                        │  roles/artifactregistry.writer
#                                        ▼
#                                  GKE + Artifact Registry
#
# THE ATTRIBUTE CONDITION IS THE SECURITY BOUNDARY. Without it, any GitHub
# repository in the world can present a valid GitHub OIDC token and be let in
# as this service account. It is pinned to this one repository below.
set -euo pipefail

PROJECT="${AC215_PROJECT:-ac215-aaron}"
REPO_SLUG="${GITHUB_REPO:-aaronmoruf7/AC215_AccelerateTheAccelerators}"
POOL=github
PROVIDER=github-oidc
SA_NAME=github-deploy
SA="$SA_NAME@$PROJECT.iam.gserviceaccount.com"

g() { gcloud --project="$PROJECT" --quiet "$@"; }
PROJECT_NUMBER="$(g projects describe "$PROJECT" --format='value(projectNumber)')"

echo "== APIs"
g services enable iamcredentials.googleapis.com sts.googleapis.com \
  iam.googleapis.com container.googleapis.com

echo "== workload identity pool $POOL"
g iam workload-identity-pools describe "$POOL" --location=global >/dev/null 2>&1 \
  || g iam workload-identity-pools create "$POOL" --location=global \
       --display-name="GitHub Actions"

echo "== provider $PROVIDER"
# google.subject carries the full "repo:owner/name:ref:refs/heads/main" string,
# which is what shows up in audit logs. attribute.repository is extracted
# separately so the binding below can be scoped to the repository alone,
# independent of which branch ran.
if g iam workload-identity-pools providers describe "$PROVIDER" \
     --location=global --workload-identity-pool="$POOL" >/dev/null 2>&1; then
  ACTION=update-oidc
else
  ACTION=create-oidc
fi
g iam workload-identity-pools providers "$ACTION" "$PROVIDER" \
  --location=global --workload-identity-pool="$POOL" \
  --display-name="GitHub OIDC" \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
  --attribute-condition="assertion.repository == '$REPO_SLUG'"

echo "== service account $SA"
g iam service-accounts describe "$SA" >/dev/null 2>&1 \
  || g iam service-accounts create "$SA_NAME" \
       --display-name="GitHub Actions deployer"

echo "== roles"
# Deliberately narrow. container.developer can deploy workloads but cannot
# create or delete clusters; artifactregistry.writer can push images but cannot
# delete the repository; aiplatform.user can submit a pipeline run but cannot
# change the project's ML configuration. None of them reaches Cloud SQL,
# Secret Manager or IAM.
#
# serviceAccountUser is needed because submitting a Vertex pipeline means
# saying "run these steps as that service account", and Google treats that as
# using the account rather than merely naming it.
for role in roles/container.developer roles/artifactregistry.writer \
            roles/aiplatform.user roles/iam.serviceAccountUser; do
  g projects add-iam-policy-binding "$PROJECT" \
    --member="serviceAccount:$SA" --role="$role" --condition=None >/dev/null
  echo "   $role"
done

echo "== let only $REPO_SLUG impersonate it"
g iam service-accounts add-iam-policy-binding "$SA" \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/$POOL/attribute.repository/$REPO_SLUG" \
  >/dev/null

echo "== pipeline staging bucket"
# The pipeline writes its intermediate datasets and models here, so the
# retrain workflow has to be able to write to it.
BUCKET="${GCS_BUCKET_DATA:-ac215-accelerator-data}"
if gcloud storage buckets describe "gs://$BUCKET" --project="$PROJECT" >/dev/null 2>&1; then
  g storage buckets add-iam-policy-binding "gs://$BUCKET" \
    --member="serviceAccount:$SA" --role=roles/storage.objectAdmin >/dev/null
  echo "   storage.objectAdmin on gs://$BUCKET"
else
  echo "   gs://$BUCKET does not exist -- skipping (the retrain workflow will need it)"
fi

cat <<OUT

setup complete. These two values go in .github/workflows/deploy.yml.
Neither is a secret -- they are identifiers, not credentials, which is the
whole point of doing it this way.

  workload_identity_provider: projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/$POOL/providers/$PROVIDER
  service_account:            $SA
OUT
