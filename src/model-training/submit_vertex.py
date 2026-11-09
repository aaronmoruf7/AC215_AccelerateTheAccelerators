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

PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "ac215-aaron")
REGION = os.environ.get("GOOGLE_CLOUD_REGION", "us-east1")
BUCKET = os.environ.get("GCS_BUCKET_DATA", "ac215-accelerator-data")

# Built and pushed by `push_vertex.sh`. Vertex pulls from Artifact Registry, so a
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
    job.run(
        args=["--variant", args.variant],
        environment_variables={
            "DATA_DIR": f"/gcs/{BUCKET}/processed",
            "OUTPUT_DIR": f"/gcs/{BUCKET}/models",
            "WANDB_API_KEY": os.environ.get("WANDB_API_KEY", ""),
            "WANDB_PROJECT": os.environ.get("WANDB_PROJECT", "accelerate-the-accelerators"),
        },
        replica_count=1,
        machine_type=MACHINE,
        sync=args.wait,
    )

    print(f"\nsubmitted: {job.resource_name}")
    if not args.wait:
        print("the job keeps running after this process exits -- that is the point.\n"
              "watch it:  gcloud ai custom-jobs list --region=" + REGION)
    return 0


if __name__ == "__main__":
    sys.exit(main())
