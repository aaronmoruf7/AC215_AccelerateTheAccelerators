"""The training pipeline, as a Vertex AI pipeline.

`docker compose` already runs these steps in order -- but only while a person is
sitting at a machine typing `docker compose up`. A pipeline is the same sequence,
described once, that runs on its own. That is the difference MS3 is asking for,
and it is what MS5's automated retraining is built on.

Three steps: process -> train -> evaluate.

**Nothing here states an order.** Each step reads the previous step's `.output`,
and that reference is simultaneously the data handoff and the dependency -- the
platform works the sequence out from the wiring. Which also means independent
steps run at the same time without being told to.

    python pipeline.py                      # compile to pipeline.yaml
    python pipeline.py --submit             # compile, then submit it

Nothing runs until it is submitted. Compiling is offline and needs no credentials.
"""

# NOTE: no `from __future__ import annotations` here, deliberately. KFP reads these
# type annotations at runtime to work out what is a parameter and what is an
# artifact. With PEP 563 the annotations become strings, KFP sees "str" where it
# expects an artifact name, and compilation fails with a message about
# schema_title that says nothing about the real cause.

import argparse
import os
import re
import subprocess
import sys

from kfp import compiler, dsl

# The project is pinned, not read from GOOGLE_CLOUD_PROJECT.
#
# Why: that variable is a general-purpose Google setting. A machine that works on
# any other Google project exports it, and then these scripts would quietly create
# billable resources in that project instead of ours. That already happened once:
# a laptop had GOOGLE_CLOUD_PROJECT=harvard-gemini exported and the push script
# tried to create the Artifact Registry repository there.
#
# CLAUDE.md: "Project is ac215-aaron. Don't create resources in any other project."
# A default that any unrelated tool can overwrite is not a pin. To point these at
# a different project, set AC215_PROJECT, which nothing else sets by accident.
PROJECT = os.environ.get("AC215_PROJECT", "ac215-aaron")
REGION = os.environ.get("GOOGLE_CLOUD_REGION", "us-east1")
BUCKET = os.environ.get("GCS_BUCKET_DATA", "ac215-accelerator-data")

REGISTRY = f"{REGION}-docker.pkg.dev/{PROJECT}/accelerator"
# What "fit to deploy" means, in one place. src/api-service/fetch_model.py holds
# the same number and refuses to put a weaker model in an image; a test there
# reads this file and asserts the two still agree.
MINIMUM_AUC = 0.65

PROCESS_IMAGE = os.environ.get("PROCESS_IMAGE", f"{REGISTRY}/data-processor:latest")
TRAIN_IMAGE = os.environ.get("TRAIN_IMAGE", f"{REGISTRY}/model-training:latest")

DIGEST = re.compile(r"^(?P<repo>[^@]+)@(?P<digest>sha256:[0-9a-f]{64})$")


def resolve_digest(reference: str) -> str:
    """Turn `repo/name:tag` into `repo/name@sha256:...`, so a run is pinned.

    The Milestone 3 feedback asked us to make sure every pipeline run uses the
    exact version of the code we expect. A tag does not do that. `:latest`
    points at whatever was pushed last, so two runs a week apart can name the
    same image and execute different code, and nothing in the run record says
    which one it was.

    It is worse than ambiguous, because Vertex builds its cache key from the
    component definition -- the image *string* included. Push a new image under
    the same tag and the key does not move, so Vertex reports SUCCEEDED having
    skipped every step. That happened to us: we changed the label, pushed, and
    got back process=SKIPPED train=SKIPPED on a green pipeline.

    A digest fixes both. It names one immutable image, and because the string
    changes when the image changes, the cache key moves with it -- so caching
    becomes correct rather than dangerous, and `--no-cache` stops being
    something a human has to remember.
    """
    if DIGEST.match(reference):
        return reference
    repository, _, tag = reference.rpartition(":")
    if not repository or "/" not in repository:
        raise ValueError(
            f"{reference!r} is neither `repo/name:tag` nor `repo/name@sha256:...`."
        )
    probe = subprocess.run(
        ["gcloud", "artifacts", "docker", "images", "describe", reference,
         "--format=value(image_summary.digest)"],
        capture_output=True, text=True,
    )
    digest = probe.stdout.strip()
    if probe.returncode != 0 or not DIGEST.match(f"{repository}@{digest}"):
        raise RuntimeError(
            f"Could not resolve {reference!r} to a digest.\n"
            f"  gcloud said: {(probe.stderr or probe.stdout).strip()[:300]}\n"
            f"Push the image first, or name it by digest yourself:\n"
            f"  PROCESS_IMAGE={repository}@sha256:... python pipeline.py --submit\n"
            f"To compile without resolving -- which leaves the run unpinned and\n"
            f"is not how it should be submitted -- pass --allow-floating-tags."
        )
    print(f"pinned {reference}\n    -> {repository}@{digest}")
    return f"{repository}@{digest}"

PIPELINE_ROOT = f"gs://{BUCKET}/pipeline-root"


def build_pipeline(process_image: str, train_image: str):
    """Build the pipeline against two specific images.

    This is a factory rather than three module-level definitions because kfp
    evaluates a `@dsl.container_component` when it is *declared*: the image
    string is read once, at import, and baked into the component. Resolving a
    digest afterwards and reassigning the module global changes nothing -- the
    compiled YAML still carries whatever was there at import time.

    That is a silent failure, which is the worst kind here: the run looks
    pinned and is not. So the components are declared inside this function,
    after the caller has decided which images to use, and the test
    `test_compiling_without_submitting_pins_the_images` reads the compiled YAML
    back to prove the digest actually landed in it.
    """
    @dsl.container_component
    def process(raw_uri: str, processed: dsl.Output[dsl.Dataset]):
        """Clean the raw GALI spreadsheet into labelled train and test parquet.

        The same `data-processor` image compose runs. One definition of the step, so
        the pipeline and a developer's laptop cannot drift apart.
        """
        # The step's inputs and outputs are passed as shell arguments and turned into
        # the environment variables process.py reads. kfp's ContainerSpec has no `env`
        # parameter, and the pipeline-level set_env_variable() only takes static
        # strings -- it cannot carry an artifact path, which is exactly what we need
        # here. `sh -c SCRIPT a b` makes a into $0 and b into $1.
        return dsl.ContainerSpec(
                image=process_image,
            command=["sh", "-c", 'INPUT_PATH="$0" OUTPUT_DIR="$1" python process.py'],
            args=[raw_uri, processed.path],
        )


    @dsl.container_component
    def train(processed: dsl.Input[dsl.Dataset], variant: str, model: dsl.Output[dsl.Model]):
        """Train one variant and write the model plus its metrics.

        `processed` is the previous step's output. Taking it as an input is what makes
        this step wait -- no ordering is declared anywhere.
        """
        return dsl.ContainerSpec(
                image=train_image,
            command=["sh", "-c",
                     'DATA_DIR="$0" OUTPUT_DIR="$1" python train.py --variant "$2"'],
            args=[processed.path, model.path, variant],
        )


    @dsl.component(base_image="python:3.12-slim")
    def evaluate(model: dsl.Input[dsl.Model], variant: str, minimum_auc: float) -> bool:
        """Decide whether this model is fit to deploy.

        A gate, not a report. MS5 requires that only models meeting a performance
        threshold get deployed, and this is where that rule lives -- stated in
        advance, as a retraining policy should be, rather than judged after the fact
        by whoever is looking.

        The threshold is ours to set and ours to defend. 0.65 sits below the 0.714 the
        `form` variant currently reaches and well above 0.50, which is a coin flip.
        """
        import json
        from pathlib import Path

        metrics = json.loads((Path(model.path) / variant / "metrics.json").read_text())
        test_auc = metrics["test_auc"]
        gap = metrics["gap"]

        print(f"variant {variant}: test AUC {test_auc:.4f}, train/test gap {gap:.4f}")
        print(f"threshold: test AUC >= {minimum_auc}")

        passed = test_auc >= minimum_auc
        print("PASS -- fit to deploy" if passed else "FAIL -- not deploying this model")
        if gap > 0.25:
            print(f"warning: gap of {gap:.3f} is wide. It is memorising more than it is learning.")
        return passed


    @dsl.pipeline(
        name="accelerator-ranker",
        description="Process the GALI release, train the ranker, and gate it on test AUC.",
        pipeline_root=PIPELINE_ROOT,
    )
    def ranker_pipeline(
        # The bucket keeps the release under raw/gali/, not raw/. Vertex mounts the
        # bucket at /gcs, so this is the same object the data-collector writes.
        raw_uri: str = f"/gcs/{BUCKET}/raw/gali/GALI_External_DataRelease_2020.xlsx",
        variant: str = "form",
        minimum_auc: float = MINIMUM_AUC,
    ):
        processing = process(raw_uri=raw_uri)

        # `.output` is the whole mechanism. It hands over the data and declares the
        # dependency in one reference; there is no separate "run this after that".
        training = train(processed=processing.outputs["processed"], variant=variant)

        evaluate(model=training.outputs["model"], variant=variant, minimum_auc=minimum_auc)

    return ranker_pipeline


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="pipeline.yaml", help="where to write the compiled pipeline")
    ap.add_argument("--submit", action="store_true", help="submit it after compiling")
    ap.add_argument("--variant", default="form")
    # The gate, settable at submit time. It defaults to the pipeline's own
    # default rather than repeating the number here, so there is one place that
    # decides what "fit to deploy" means.
    ap.add_argument("--minimum-auc", type=float, default=None,
                    help="test AUC below which the model is not fit to deploy "
                         f"(default {MINIMUM_AUC})")
    ap.add_argument("--no-cache", action="store_true",
                    help="re-run every step even if Vertex thinks it can reuse one")
    ap.add_argument("--allow-floating-tags", action="store_true",
                    help="compile without pinning images to a digest. The run is then not "
                         "reproducible: use it to inspect the compiled YAML, not to submit.")
    args = ap.parse_args()

    process_image, train_image = PROCESS_IMAGE, TRAIN_IMAGE
    if args.allow_floating_tags:
        print("WARNING: images are named by tag. This run is not pinned to a known build.")
    else:
        try:
            process_image = resolve_digest(process_image)
            train_image = resolve_digest(train_image)
        except (RuntimeError, ValueError) as problem:
            print(f"error: {problem}", file=sys.stderr)
            return 1

    compiler.Compiler().compile(pipeline_func=build_pipeline(process_image, train_image),
                                package_path=args.out)
    print(f"compiled -> {args.out}")
    print("this is a description. Nothing has run.")

    if not args.submit:
        print("\nsubmit it with:  python pipeline.py --submit")
        return 0

    try:
        from google.cloud import aiplatform
    except ImportError:
        print("error: google-cloud-aiplatform is not installed.\n"
              "       uv pip install 'google-cloud-aiplatform>=1.70'", file=sys.stderr)
        return 1

    # Expect a "bucket squatting attack" traceback in the output here. It is
    # noise, and it cannot be turned off. PipelineJob.submit() always tries to
    # confirm the pipeline_root bucket belongs to this project by reading the
    # bucket's project number -- a field our credential cannot read -- and wraps
    # the attempt in a bare `except:` that logs the failure and carries on. So
    # the check cannot succeed, cannot be skipped by any parameter, and does not
    # stop the submission. The bucket is ours: it is the only bucket
    # `gcloud storage buckets list --project=ac215-aaron` returns.
    aiplatform.init(project=PROJECT, location=REGION)

    job = aiplatform.PipelineJob(
        display_name="accelerator-ranker",
        template_path=args.out,
        pipeline_root=PIPELINE_ROOT,
        parameter_values={
            "variant": args.variant,
            "minimum_auc": args.minimum_auc if args.minimum_auc is not None else MINIMUM_AUC,
        },
        # Vertex reads and writes every step's artifacts here, so the service
        # account running the pipeline needs object access to this bucket.
        #
        # Caching used to be a trap, and it caught us once. The cache key is
        # built from the component definition, the image string included. While
        # the components named their images by the `:latest` tag, pushing a new
        # image left that string unchanged, so the key was unchanged, so Vertex
        # reused the previous run's outputs and reported SUCCEEDED having run
        # nothing: we changed the label, pushed, and got back process=SKIPPED
        # train=SKIPPED on a green pipeline.
        #
        # Images are now resolved to a digest before compiling, so the string
        # moves whenever the image does and the cache key moves with it. Caching
        # is safe to leave on; --no-cache is for forcing a re-run of unchanged
        # code, not for working around an unpinned image.
        enable_caching=not args.no_cache,
    )
    job.submit()
    print(f"\nsubmitted: {job.resource_name}")
    print(f"watch it:  https://console.cloud.google.com/vertex-ai/pipelines?project={PROJECT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
