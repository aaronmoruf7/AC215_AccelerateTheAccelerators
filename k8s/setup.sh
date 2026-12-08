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

# The reviewer password, as an htpasswd file.
#
# This is not a plain copy like the two above: the front end mounts an htpasswd
# file, and Secret Manager holds the password itself. Keeping the plaintext
# there rather than the hash is deliberate -- a hash cannot be read back out and
# given to a reviewer, and the whole point of this secret is that a person has
# to type it.
#
# Without this block the front-end deployment mounts a secret nothing creates,
# and the pod never starts: the manifest's volume is not optional. That is how
# the reviewer password came to exist only as something made by hand, which
# would have gone unnoticed until the next time the cluster was rebuilt.
#
# apr1 rather than bcrypt because every nginx build supports it and openssl can
# produce it without apache2-utils, which is not installed on a stock Mac.
make_reviewer_auth() {
  local user="${REVIEWER_USER:-reviewer}" password hash
  if ! password="$(g secrets versions access latest --secret=reviewer-password 2>/dev/null)"; then
    echo "   reviewer-auth SKIPPED -- no 'reviewer-password' secret in Secret Manager."
    echo "     The front end will start without a password on /review. To add one:"
    echo "       openssl rand -base64 18 | tr -d '\n' \\"
    echo "         | gcloud secrets create reviewer-password --data-file=- --project=$PROJECT"
    echo "     then rerun this script."
    return 0
  fi
  # Re-hashing with a fresh salt would change the secret on every run and force
  # a pointless restart, so first check whether what is already there matches.
  # apr1 carries its salt in the hash, between the second and third '$'.
  local existing salt
  existing="$(kubectl get secret reviewer-auth -n "$NS" \
                -o jsonpath='{.data.reviewer\.htpasswd}' 2>/dev/null | base64 -d 2>/dev/null || true)"
  if [[ "$existing" == "$user:"* ]]; then
    salt="$(printf '%s' "${existing#*:}" | cut -d'$' -f3)"
    if [[ -n "$salt" ]] \
       && [[ "$(printf '%s' "$password" | openssl passwd -apr1 -salt "$salt" -stdin)" == "${existing#*:}" ]]; then
      echo "   reviewer-auth already matches reviewer-password; left alone"
      return 0
    fi
  fi
  hash="$(printf '%s' "$password" | openssl passwd -apr1 -stdin)"
  printf '%s:%s\n' "$user" "$hash" \
    | kubectl create secret generic reviewer-auth -n "$NS" \
        --from-file=reviewer.htpasswd=/dev/stdin --dry-run=client -o yaml \
    | kubectl apply -f - >/dev/null
  echo "   reviewer-auth for user '$user' from reviewer-password"
  # subPath mounts do not update in place, so an existing pod keeps the old
  # file until it restarts. Only roll if the deployment is already there.
  if kubectl get deploy frontend-app -n "$NS" >/dev/null 2>&1; then
    kubectl rollout restart deploy/frontend-app -n "$NS" >/dev/null
    echo "   restarted frontend-app so it picks the file up"
  fi
}
make_reviewer_auth

# The reviewer sign-in secret: the password the API checks, and the opaque
# session token it issues and nginx recognises. One Kubernetes secret feeds
# both services so the two values cannot drift apart -- if they ever did,
# sign-in would appear to work and then every reviewer request would be refused.
#
# The token is generated here and kept in Secret Manager, because it must
# survive a cluster rebuild: regenerating it silently signs out every reviewer.
make_reviewer_session() {
  local password token
  if ! password="$(g secrets versions access latest --secret=reviewer-password 2>/dev/null)"; then
    echo "   reviewer-session SKIPPED -- no 'reviewer-password' secret; see above."
    return 0
  fi
  if ! token="$(g secrets versions access latest --secret=reviewer-session-token 2>/dev/null)"; then
    token="$(openssl rand -base64 36 | tr -d '\n/+=' | head -c 48)"
    printf '%s' "$token" | g secrets create reviewer-session-token --data-file=- >/dev/null
    echo "   generated a new reviewer session token"
  fi
  kubectl create secret generic reviewer-session -n "$NS" \
      --from-literal=password="$password" --from-literal=token="$token" \
      --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  echo "   reviewer-session from reviewer-password + reviewer-session-token"
}
make_reviewer_session

echo "== kube-dns address for the nginx resolver"
DNS_IP="$(kubectl get svc kube-dns -n kube-system -o jsonpath='{.spec.clusterIP}')"
[[ -n "$DNS_IP" ]] || { echo "could not find kube-dns" >&2; exit 1; }
kubectl create configmap frontend-config -n "$NS" \
  --from-literal="RESOLVER=$DNS_IP" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
echo "   RESOLVER=$DNS_IP"

echo
echo "setup complete. next: ./k8s/deploy.sh"
