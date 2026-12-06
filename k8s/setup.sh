#!/usr/bin/env bash
# One-time setup for the Kubernetes deployment. Safe to rerun -- every step
# checks before it creates.
#
#     ./k8s/setup.sh
#
# What it does, and why each part cannot live in a manifest:
#
#   * fetches cluster credentials into kubectl
#   * creates the Google service account the pods borrow, and grants it
#     roles/cloudsql.client -- an IAM change, not a Kubernetes object
#   * binds the Kubernetes service account to it (Workload Identity), so the
#     Cloud SQL proxy needs no key file
#   * creates the two database secrets, rewriting the URLs from Cloud Run's
#     unix-socket form to the TCP form the proxy sidecar serves
#   * discovers kube-dns's address and writes it into a ConfigMap, because
#     nginx's resolver directive needs an address and it is assigned when the
#     cluster is built
#
# Secret values pass from gcloud to kubectl through a pipe. They are never
# written to disk, never printed, and never passed on a command line.
#
# Needs: gcloud auth login, and roles/owner or equivalent on the project.
set -euo pipefail

# Pinned, not read from GOOGLE_CLOUD_PROJECT -- that variable points at
# harvard-gemini on at least one machine. Override with AC215_PROJECT.
PROJECT="${AC215_PROJECT:-ac215-aaron}"
ZONE="${GKE_ZONE:-us-east1-b}"
CLUSTER="${GKE_CLUSTER:-accelerator}"
NS=accelerator
KSA=accelerator-app
GSA_NAME=gke-accelerator
GSA="$GSA_NAME@$PROJECT.iam.gserviceaccount.com"
HERE="$(cd "$(dirname "$0")" && pwd)"

g() { gcloud --project="$PROJECT" --quiet "$@"; }

echo "== cluster credentials"
g container clusters get-credentials "$CLUSTER" --zone="$ZONE"

echo "== namespace and service account"
kubectl apply -f "$HERE/00-namespace.yaml"
kubectl apply -f "$HERE/01-serviceaccount.yaml"

echo "== Google service account $GSA"
g iam service-accounts describe "$GSA" >/dev/null 2>&1 \
  || g iam service-accounts create "$GSA_NAME" \
       --display-name="Accelerator workloads on GKE"

echo "== roles/cloudsql.client"
g projects add-iam-policy-binding "$PROJECT" \
  --member="serviceAccount:$GSA" \
  --role=roles/cloudsql.client \
  --condition=None >/dev/null

echo "== Workload Identity binding"
# This is the line that replaces a key file: it says the Kubernetes service
# account accelerator/accelerator-app may act as this Google one.
g iam service-accounts add-iam-policy-binding "$GSA" \
  --role=roles/iam.workloadIdentityUser \
  --member="serviceAccount:$PROJECT.svc.id.goog[$NS/$KSA]" >/dev/null

echo "== database secrets"
# Cloud Run mounts the instance at /cloudsql/<connection name>, so the stored
# URLs end in ?host=/cloudsql/... and have no host or port. The proxy sidecar
# serves TCP on 127.0.0.1:5432 instead, so the two forms are not
# interchangeable and the rewrite below is the whole difference.
#
#   postgresql+psycopg://user:pass@/dbname?host=/cloudsql/conn
#     becomes
#   postgresql+psycopg://user:pass@127.0.0.1:5432/dbname
to_tcp() { sed -E 's|@/([^?]+)\?host=/cloudsql/.*|@127.0.0.1:5432/\1|'; }

make_secret() {
  local k8s_name="$1" gcp_secret="$2"
  # --dry-run=client | apply, so a rerun updates the secret in place rather
  # than failing on "already exists".
  g secrets versions access latest --secret="$gcp_secret" \
    | to_tcp \
    | kubectl create secret generic "$k8s_name" -n "$NS" \
        --from-file=url=/dev/stdin --dry-run=client -o yaml \
    | kubectl apply -f - >/dev/null
  echo "   $k8s_name from $gcp_secret"
}
make_secret api-database       api-database-url
make_secret interview-database interview-ms3-preview-database-url

echo "== kube-dns address for the nginx resolver"
DNS_IP="$(kubectl get svc kube-dns -n kube-system -o jsonpath='{.spec.clusterIP}')"
[[ -n "$DNS_IP" ]] || { echo "could not find kube-dns" >&2; exit 1; }
kubectl create configmap frontend-config -n "$NS" \
  --from-literal="RESOLVER=$DNS_IP" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
echo "   RESOLVER=$DNS_IP"

echo
echo "setup complete. next: ./k8s/deploy.sh"
