"""Submit a training run to Vertex AI.

Why this exists: training currently needs one of our laptops awake. Retraining is
going to be routine -- new GALI data each year, and MS5 requires it to happen
automatically -- so it has to run somewhere that is not a person's machine.

We take the **custom container** route rather than the package route. Two reasons:

  1. We already build this container for `docker compose`, so there is one
     definition of the training environment instead of two.
  2. The package route uploads the training code and lets Vertex install
     dependencies -- and installing dependencies does not bring your own modules.
     Any team module the training imports has to be inside the submitted package,
     which is a footgun we avoid entirely by shipping the image.

What this does not do: hold the training. The job runs on Google's machines and
outlives this process, which is the whole point.

    python submit_vertex.py --variant form
    python submit_vertex.py --variant form --wait      # block until it finishes
"""

from __future__ import annotations

import argparse
import os
import sys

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

# Built and pushed by `scripts/push-images.sh`. Vertex pulls from Artifact Registry, so a
# locally built image is not enough -- it has to be somewhere Google can reach.
IMAGE = os.environ.get(
    "TRAIN_IMAGE",
    f"{REGION}-docker.pkg.dev/{PROJECT}/accelerator/model-training:latest",
)

# n1-standard-4 with no accelerator. The model is gradient-boosted trees on about
# 9,500 rows -- it trains in a couple of minutes on a CPU, and a GPU would sit
# idle while we paid for it. Quota is permission, not capacity, and we need
# neither here.
MACHINE = os.environ.get("TRAIN_MACHINE", "n1-standard-4")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--variant", default="form",
                    help="which variant to train; see train.py VARIANTS")
    ap.add_argument("--wait", action="store_true",
                    help="block until the job finishes, instead of returning once submitted")
    args = ap.parse_args()

    try:
        from google.cloud import aiplatform
    except ImportError:
        print("error: google-cloud-aiplatform is not installed.\n"
              "       uv pip install 'google-cloud-aiplatform>=1.70'", file=sys.stderr)
        return 1

    staging = f"gs://{BUCKET}/vertex-staging"
    aiplatform.init(project=PROJECT, location=REGION, staging_bucket=staging)

    job = aiplatform.CustomContainerTrainingJob(
        display_name=f"ranker-{args.variant}",
        container_uri=IMAGE,
    )

    print(f"project  {PROJECT}\nregion   {REGION}\nimage    {IMAGE}\n"
          f"machine  {MACHINE}\nvariant  {args.variant}\nstaging  {staging}\n")

    # The container's own ENTRYPOINT is `python train.py`, so these are its
    # arguments. DATA_DIR and OUTPUT_DIR point at GCS paths that Vertex mounts
    # for us, so the same image works locally against a volume and on Vertex
    # against a bucket, with no code change.
    # Vertex rejects an environment variable whose value is empty -- the request
    # comes back "env[2].value: Required field is not set", which does not name
    # the variable. So a variable we do not have is left out rather than passed
    # blank. train.py already treats a missing WANDB_API_KEY as "skip tracking and
    # keep training", which is the behaviour we want on a machine without one.
    environment = {
        "DATA_DIR": f"/gcs/{BUCKET}/processed",
        "OUTPUT_DIR": f"/gcs/{BUCKET}/models",
        "WANDB_PROJECT": os.environ.get("WANDB_PROJECT", "accelerate-the-accelerators"),
    }
    # W&B moved to a new host, and a key issued for one host is rejected by the
    # other. The container has no ~/.netrc to read the host from, so when we know
    # it locally we pass it along rather than letting the container guess.
    for optional in ("WANDB_API_KEY", "WANDB_BASE_URL", "WANDB_ENTITY"):
        value = os.environ.get(optional, "").strip()
        if value:
            environment[optional] = value
    if "WANDB_API_KEY" not in environment:
        print("note: WANDB_API_KEY is not set, so this run will not be tracked.\n"
              "      Run `wandb login`, then export the key for this one command.\n")

    job.run(
        args=["--variant", args.variant],
        environment_variables=environment,
        replica_count=1,
        machine_type=MACHINE,
        sync=args.wait,
    )

    # With sync=False, job.run() returns as soon as the request is away -- before
    # Vertex has created the resource. Reading resource_name at that moment raises
    # "resource has not been created", which reads like the submission failed when
    # it did not. Wait for the name to exist, then report it.
    if not args.wait:
        job.wait_for_resource_creation()
    print(f"\nsubmitted: {job.resource_name}")
    if not args.wait:
        print("the job keeps running after this process exits -- that is the point.\n"
              "watch it:  gcloud ai custom-jobs list --region=" + REGION)
    return 0


if __name__ == "__main__":
    sys.exit(main())
