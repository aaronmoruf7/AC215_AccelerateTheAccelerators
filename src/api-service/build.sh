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
# For MS5 this becomes a pull from the W&B artifact that train.py already logs,
# so the image names a model version rather than whatever was last on disk.
set -euo pipefail

VARIANT="${MODEL_VARIANT:-form}"
TAG="${TAG:-accelerator-api:local}"
# Empty means "this machine's architecture", which is right for `docker run` on
# your laptop. scripts/deploy-api.sh sets linux/amd64, because that is what Cloud
# Run runs -- an arm64 image from an Apple Silicon Mac pushes fine and then fails
# to start, with an error that never mentions architecture.
PLATFORM="${PLATFORM:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
TRAINED="$HERE/../../data/models/$VARIANT"

if [[ ! -f "$TRAINED/model.joblib" ]]; then
  echo "error: no trained model at $TRAINED/model.joblib" >&2
  echo "       train one first -- see the comment at the top of this script." >&2
  exit 1
fi

rm -rf "$HERE/models"
mkdir -p "$HERE/models/$VARIANT"
cp "$TRAINED/model.joblib" "$TRAINED/metrics.json" "$HERE/models/$VARIANT/"

echo "model: $VARIANT  ($(python3 -c "
import json; m=json.load(open('$TRAINED/metrics.json'))
print(f\"{m['n_features']} features, test AUC {m['test_auc']}\")"))"
echo "building $TAG${PLATFORM:+ for $PLATFORM}"
docker build ${PLATFORM:+--platform "$PLATFORM"} --build-arg MODEL_VARIANT="$VARIANT" -t "$TAG" "$HERE"
echo
echo "run it:   docker run --rm -p 8080:8080 $TAG"
echo "check it: curl localhost:8080/health"
