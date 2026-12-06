#!/usr/bin/env bash
# Apply the manifests and wait for the application to actually be serving.
#
#     ./k8s/deploy.sh                 # apply and wait
#     ./k8s/deploy.sh --build-frontend  # build and push the front end first
#
# Run ./k8s/setup.sh once before the first deploy.
#
# This waits on rollouts rather than returning as soon as kubectl accepts the
# YAML. "Applied" and "running" are different claims, and only the second one
# is worth printing.
set -euo pipefail

PROJECT="${AC215_PROJECT:-ac215-aaron}"
REGION="${GOOGLE_CLOUD_REGION:-us-east1}"
REPO="${ARTIFACT_REPO:-accelerator}"
NS=accelerator
HOST="$REGION-docker.pkg.dev"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"

if [[ "${1:-}" == "--build-frontend" ]]; then
  # Built by Cloud Build, not by local Docker, for two reasons. Docker Desktop
  # is not always running, and more importantly the cluster runs amd64 nodes
  # while this is often built on an arm64 Mac -- a local build without
  # --platform produces an image whose pods crash-loop with "exec format
  # error". Cloud Build is amd64, so the question does not arise.
  #
  # Only the front end can be built this way. api-service stages a trained
  # model from data/models/ on local disk (see src/api-service/build.sh), which
  # a Cloud Build worker does not have; that is the W&B pull still owed for MS5.
  TAG="$(date -u +%Y%m%d-%H%M%S)"
  IMAGE="$HOST/$PROJECT/$REPO/frontend-app"
  echo "== build and push $IMAGE:$TAG"
  gcloud builds submit "$ROOT/src/frontend-app" --project="$PROJECT" --tag="$IMAGE:$TAG"
  echo "== point the manifest at $TAG"
  # The manifest names an exact tag rather than :latest on purpose, so the
  # committed YAML says which image is running.
  sed -i'' -e "s|accelerator/frontend-app:[0-9A-Za-z._-]*|accelerator/frontend-app:$TAG|" \
    "$HERE/30-frontend-app.yaml"
fi

echo "== apply"
kubectl apply -f "$HERE/00-namespace.yaml"
kubectl apply -f "$HERE/01-serviceaccount.yaml"
kubectl apply -f "$HERE/10-api-service.yaml"
kubectl apply -f "$HERE/20-interview-service.yaml"
kubectl apply -f "$HERE/30-frontend-app.yaml"

echo "== wait for rollouts"
# The interview service loads an embedding model at start-up, so it is the slow
# one. 5 minutes is generous on purpose; a timeout here is a real failure.
kubectl rollout status deployment/api-service       -n "$NS" --timeout=5m
kubectl rollout status deployment/interview-service -n "$NS" --timeout=5m
kubectl rollout status deployment/frontend-app      -n "$NS" --timeout=5m

echo "== wait for the load balancer address"
# Google assigns this asynchronously; it is empty for the first minute or two.
for _ in $(seq 1 40); do
  IP="$(kubectl get svc frontend-app -n "$NS" -o jsonpath='{.status.loadBalancer.ingress[0].ip}' 2>/dev/null || true)"
  [[ -n "$IP" ]] && break
  sleep 15
done
[[ -n "${IP:-}" ]] || { echo "load balancer has no address yet; check: kubectl get svc -n $NS" >&2; exit 1; }

echo
echo "== check it end to end"
# Through the front end's proxy, which is the path a browser actually takes.
# Proving the pages are served is not the same as proving the API behind them
# answers, and model_loaded is the difference.
for _ in $(seq 1 20); do
  if curl -fsS --max-time 10 "http://$IP/api/health" 2>/dev/null | grep -q '"model_loaded":true'; then
    OK=1; break
  fi
  sleep 10
done

echo
if [[ -n "${OK:-}" ]]; then
  curl -fsS "http://$IP/api/health"; echo
  echo "  founder   http://$IP/apply"
  echo "  reviewer  http://$IP/review"
else
  echo "pages are up at http://$IP but /api/health did not report model_loaded:true"
  echo "look at:  kubectl logs -n $NS deployment/api-service -c api-service --tail=50"
  exit 1
fi
