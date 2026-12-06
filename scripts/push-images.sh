#!/usr/bin/env bash
# Build the pipeline's container images and push them to Artifact Registry, so
# Vertex AI can pull them. A locally built image is invisible to Google: `docker
# images` on your laptop is not a place Google can reach.
#
# Two components go to the cloud. The pipeline runs both:
#
#     data-processor   raw spreadsheet  ->  labelled train/test parquet
#     model-training   parquet          ->  model + metrics
#
# data-collector is not here on purpose: the raw file is already in the bucket and
# the pipeline reads it from there, so there is nothing for that step to do in the
# cloud. The interview service and the API deploy as services, not pipeline steps.
#
# Needs: gcloud auth login (the token expires, and refreshing it needs a browser)
#
#     ./scripts/push-images.sh                    # both
#     ./scripts/push-images.sh model-training     # just one
set -euo pipefail

# The project is pinned, not read from GOOGLE_CLOUD_PROJECT. That variable is a
# general-purpose Google setting: any machine that also works on another Google
# project exports it, and this script would then create billable resources there.
# It happened -- a laptop had GOOGLE_CLOUD_PROJECT=harvard-gemini exported and an
# earlier version of this script tried to create the registry in that project.
# CLAUDE.md pins us to ac215-aaron. Override with AC215_PROJECT, which nothing
# else sets by accident.
PROJECT="${AC215_PROJECT:-ac215-aaron}"
REGION="${GOOGLE_CLOUD_REGION:-us-east1}"
REPO="${ARTIFACT_REPO:-accelerator}"
HOST="$REGION-docker.pkg.dev"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

COMPONENTS=("$@")
if [ ${#COMPONENTS[@]} -eq 0 ]; then
  COMPONENTS=(data-processor model-training)
fi

echo "project $PROJECT   region $REGION   repo $REPO"

echo "creating the repository if it is not there"
gcloud artifacts repositories describe "$REPO" --location="$REGION" --project="$PROJECT" >/dev/null 2>&1 \
  || gcloud artifacts repositories create "$REPO" \
       --repository-format=docker --location="$REGION" --project="$PROJECT" \
       --description="Container images for the accelerator ranking tool"

gcloud auth configure-docker "$HOST" --quiet

for component in "${COMPONENTS[@]}"; do
  context="$ROOT/src/$component"
  [ -f "$context/Dockerfile" ] || { echo "no Dockerfile in $context" >&2; exit 1; }
  image="$HOST/$PROJECT/$REPO/$component:latest"

  # Vertex runs linux/amd64. Building on an Apple Silicon Mac without --platform
  # produces an arm64 image that pushes fine and then fails to start, with an
  # error that does not mention architecture.
  echo
  echo "building $image for linux/amd64"
  docker build --platform linux/amd64 -t "$image" "$context"
  echo "pushing $component"
  docker push "$image"
done

echo
echo "both images are in the registry. Now either:"
echo "  cd src/model-training && python submit_vertex.py --variant form   # one training run"
echo "  cd src/ml-workflow    && python pipeline.py --submit              # the whole pipeline"
