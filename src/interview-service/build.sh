#!/usr/bin/env bash
# Build the deployed interview-service image locally.
#
# This is a two-stage image and the stages are not interchangeable:
#
#   Dockerfile          the service from tracked source. No corpus release, no
#                       embedding weights -- deliberately, so a clean clone can
#                       `docker compose up --build` and collect both at run
#                       time. This is the local demo image.
#
#   Dockerfile.preview  the image the cluster runs. Layers the frozen corpus
#                       release on top, verifies it, warms the embedding cache
#                       at the revision the release pins, and switches the
#                       libraries offline.
#
# Dockerfile.preview says it expects "a temporary context containing this file
# and the verified frozen data/ release tree". Assembling that context was the
# step nobody had automated: `data/` is gitignored and dockerignored, so it was
# done by hand, and nothing recorded how. The image ran and could not be
# rebuilt -- issue #50. The missing piece was a published home for the release.
#
#   CORPUS_SOURCE=bucket  (default) pull a named release and verify it
#   CORPUS_SOURCE=disk              use the snapshot already under ./data
#
# `bucket` is the default because `disk` is not reproducible: it puts whatever
# happens to be on this machine into the image, which is how we got here.
# `disk` stays available for working on a release before it is published.
#
#     ./build.sh                            # both stages, default release
#     CORPUS_RELEASE=ms2-local-v3 ./build.sh
#     CORPUS_SOURCE=disk ./build.sh
#
# For the image the cluster runs, build on Cloud Build instead -- the nodes are
# amd64 and this is usually an arm64 Mac, where the image pushes fine and then
# crash-loops with "exec format error":
#
#     gcloud builds submit src/interview-service \
#       --project=ac215-aaron --config=src/interview-service/cloudbuild.yaml \
#       --substitutions=_TAG=$(date -u +%Y%m%d-%H%M%S)
set -euo pipefail

TAG="${TAG:-interview-service:local}"
BASE_TAG="${BASE_TAG:-$TAG-base}"
CORPUS_SOURCE="${CORPUS_SOURCE:-bucket}"
CORPUS_RELEASE="${CORPUS_RELEASE:-ms2-local-v2}"
CORPUS_BUCKET="${CORPUS_BUCKET:-ac215-accelerator-data}"
PLATFORM="${PLATFORM:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
# The preview context holds Dockerfile.preview and the release tree, and
# nothing else. It cannot be the main context: `data/` is in .dockerignore, so
# a build from here would silently drop the release and produce an image that
# starts and then exits on a missing manifest.
CTX="$HERE/.preview-context"

rm -rf "$CTX"
mkdir -p "$CTX"

case "$CORPUS_SOURCE" in
  bucket)
    # fetch_corpus.py refuses to continue if the release does not verify, so a
    # build that cannot reach the bucket fails here rather than producing an
    # image that starts and then exits.
    uv run python "$HERE/fetch_corpus.py" \
      --release "$CORPUS_RELEASE" --bucket "$CORPUS_BUCKET" --dest "$CTX/data"
    ;;
  disk)
    LOCAL="$HERE/data"
    if [[ ! -f "$LOCAL/releases/$CORPUS_RELEASE.json" ]]; then
      echo "error: no release manifest at $LOCAL/releases/$CORPUS_RELEASE.json" >&2
      echo "       freeze one first:" >&2
      echo "         uv run python -m interviewer.corpus_release freeze --release-id $CORPUS_RELEASE" >&2
      echo "       or use the default CORPUS_SOURCE=bucket to pull a published release." >&2
      exit 1
    fi
    mkdir -p "$CTX/data/runtime/corpus-releases"
    cp -R "$LOCAL/releases" "$CTX/data/releases"
    cp -R "$LOCAL/runtime/corpus-releases/$CORPUS_RELEASE" \
          "$CTX/data/runtime/corpus-releases/$CORPUS_RELEASE"
    # Still verified, just not downloaded: a local snapshot is as capable of
    # being wrong as a remote one.
    uv run python "$HERE/fetch_corpus.py" \
      --release "$CORPUS_RELEASE" --dest "$CTX/data" --skip-download
    echo "note: built from the local snapshot, so nothing records which published"
    echo "      release this is. Publish it to the bucket before shipping the image."
    ;;
  *)
    echo "error: CORPUS_SOURCE must be 'bucket' or 'disk', not '$CORPUS_SOURCE'" >&2
    exit 2
    ;;
esac

cp "$HERE/Dockerfile.preview" "$CTX/Dockerfile"

echo
echo "stage 1/2: $BASE_TAG from tracked source"
docker build ${PLATFORM:+--platform "$PLATFORM"} \
  --build-arg WITH_GOOGLE=true -t "$BASE_TAG" "$HERE"

echo
echo "stage 2/2: $TAG -- corpus $CORPUS_RELEASE in, verified, weights warmed"
docker build ${PLATFORM:+--platform "$PLATFORM"} \
  --build-arg INTERVIEW_BASE_IMAGE="$BASE_TAG" \
  --build-arg CORPUS_RELEASE="$CORPUS_RELEASE" -t "$TAG" "$CTX"

rm -rf "$CTX"
echo
echo "run it:   docker run --rm -p 8000:8000 $TAG"
echo "check it: curl localhost:8000/health"
