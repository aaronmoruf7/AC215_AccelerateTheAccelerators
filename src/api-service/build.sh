#!/usr/bin/env bash
# Build the API image with a trained model inside it.
#
# The model is not in git -- `models/` is gitignored, and a model binary belongs
# in an artifact store, not a source tree. So the build has two steps: copy the
# trained model into the build context, then build. This script does both and
# fails loudly if the model is not there, rather than producing an image that
# starts up and then refuses every request.
#
# Get a model first:
#     cd ../model-training && docker compose run --rm model-training --variant form
#   or, from the repo root:
#     DATA_DIR=$PWD/data/processed OUTPUT_DIR=$PWD/data/models \
#       python src/model-training/train.py --variant form
#
# Where the model comes from is a choice, and the default is deliberate:
#
#   MODEL_SOURCE=wandb   (default) pull a named artifact version from W&B
#   MODEL_SOURCE=disk              copy data/models/$VARIANT off this machine
#
# `wandb` is the default because `disk` is not reproducible: it puts whichever
# model this machine trained last into the image, so the tag identifies the
# code and nothing identifies the model. Pulling a version makes the image say
# which model it holds, and lets CI build an API image at all -- a GitHub
# runner has no data/models directory.
#
# `disk` stays available because it is the fast path while training locally,
# and because it needs no credentials.
set -euo pipefail

VARIANT="${MODEL_VARIANT:-form}"
TAG="${TAG:-accelerator-api:local}"
MODEL_SOURCE="${MODEL_SOURCE:-wandb}"
MODEL_VERSION="${MODEL_VERSION:-latest}"
# Empty means "this machine's architecture", which is right for `docker run` on
# your laptop. scripts/deploy-api.sh sets linux/amd64, because that is what Cloud
# Run runs -- an arm64 image from an Apple Silicon Mac pushes fine and then fails
# to start, with an error that never mentions architecture.
PLATFORM="${PLATFORM:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
TRAINED="$HERE/../../data/models/$VARIANT"

rm -rf "$HERE/models"

case "$MODEL_SOURCE" in
  wandb)
    # fetch_model.py refuses a model below the AUC threshold, and refuses to
    # fall back to disk. A build that cannot reach the artifact store fails
    # rather than quietly shipping a different model than the one asked for.
    mkdir -p "$HERE/models"
    uv run --with wandb python "$HERE/fetch_model.py" \
      --variant "$VARIANT" --dest "$HERE/models" --version "$MODEL_VERSION"
    ;;
  disk)
    if [[ ! -f "$TRAINED/model.joblib" ]]; then
      echo "error: no trained model at $TRAINED/model.joblib" >&2
      echo "       train one first -- see the comment at the top of this script," >&2
      echo "       or use the default MODEL_SOURCE=wandb to pull a version." >&2
      exit 1
    fi
    mkdir -p "$HERE/models/$VARIANT"
    cp "$TRAINED/model.joblib" "$TRAINED/metrics.json" "$HERE/models/$VARIANT/"
    echo "model: $VARIANT from local disk  ($(python3 -c "
import json; m=json.load(open('$TRAINED/metrics.json'))
print(f\"{m['n_features']} features, test AUC {m['test_auc']}\")"))"
    echo "note: built from local disk, so the image does not name a model version."
    ;;
  *)
    echo "error: MODEL_SOURCE must be 'wandb' or 'disk', not '$MODEL_SOURCE'" >&2
    exit 2
    ;;
esac
echo "building $TAG${PLATFORM:+ for $PLATFORM}"
docker build ${PLATFORM:+--platform "$PLATFORM"} --build-arg MODEL_VARIANT="$VARIANT" -t "$TAG" "$HERE"
echo
echo "run it:   docker run --rm -p 8080:8080 $TAG"
echo "check it: curl localhost:8080/health"
