#!/usr/bin/env bash
# Build the training image and push it to Artifact Registry, so Vertex AI can
# pull it. A locally built image is invisible to Google.
#
# Needs: gcloud auth login (the token expires, and refreshing it needs a browser)
set -euo pipefail

PROJECT="${GOOGLE_CLOUD_PROJECT:-ac215-aaron}"
REGION="${GOOGLE_CLOUD_REGION:-us-east1}"
REPO="${ARTIFACT_REPO:-accelerator}"
IMAGE="$REGION-docker.pkg.dev/$PROJECT/$REPO/model-training:latest"
HERE="$(cd "$(dirname "$0")" && pwd)"

echo "creating the repository if it is not there"
gcloud artifacts repositories describe "$REPO" --location="$REGION" --project="$PROJECT" >/dev/null 2>&1 \
  || gcloud artifacts repositories create "$REPO" \
       --repository-format=docker --location="$REGION" --project="$PROJECT" \
       --description="Container images for the accelerator ranking tool"

gcloud auth configure-docker "$REGION-docker.pkg.dev" --quiet

# Vertex runs linux/amd64. Building on an Apple Silicon Mac without --platform
# produces an arm64 image that pulls fine and then fails to start.
echo "building $IMAGE for linux/amd64"
docker build --platform linux/amd64 -t "$IMAGE" "$HERE"

echo "pushing"
docker push "$IMAGE"

echo
echo "now submit:  python submit_vertex.py --variant form"
