"""Stage a trained model into the build context from the W&B artifact store.

`build.sh` used to copy `data/models/$VARIANT` off whatever machine was doing
the build, which meant the image contained whichever model that laptop had
trained last. The tag identified the code; nothing identified the model. This
closes that: the image is built from a named artifact version, and the version
that went in is recorded inside the image.

Two things it will not do:

* It will not stage a model whose test AUC is below the threshold. MS5 asks for
  "validation checks to ensure only models meeting performance thresholds are
  deployed", and the pipeline's `evaluate()` step already enforces the same rule
  at training time. Enforcing it here as well means a model cannot reach a
  container by going around the pipeline -- the check lives at both ends.
* It will not silently fall back to local disk. A build that cannot reach the
  artifact store fails, rather than quietly producing an image with a different
  model in it than the one asked for.

Usage (normally through build.sh, not directly):

    python fetch_model.py --variant form --dest ./models --version latest

Needs W&B credentials: WANDB_API_KEY, or a `wandb login` on this machine.
`--version` takes anything W&B accepts: `latest`, `v3`, or an alias.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

# Matches `minimum_auc` in src/ml-workflow/pipeline.py. Kept in both places on
# purpose: the pipeline gate protects training, this one protects the image, and
# a single shared constant would mean the API service importing from the
# pipeline component. If one changes, change the other -- the test asserts they
# agree.
MINIMUM_AUC = 0.65


def _has_credentials(wandb) -> bool:
    """True if W&B can authenticate.

    Asks the library rather than looking for a key ourselves. The first version
    of this checked WANDB_API_KEY and then parsed ~/.netrc, and it was wrong on
    a machine that was genuinely logged in: Python's netrc parser returned only
    one unrelated host, so a working setup was told it had no credentials.
    wandb resolves its own key from the environment, its config and netrc, and
    `api_key` is the resolved answer.

    Checked up front anyway, so a build that cannot authenticate fails with a
    sentence someone can act on instead of an error from inside the library.
    """
    try:
        return bool(wandb.api.api_key)
    except Exception:
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--variant", default=os.environ.get("MODEL_VARIANT", "form"))
    ap.add_argument("--dest", required=True, help="build context directory to stage into")
    ap.add_argument("--version", default=os.environ.get("MODEL_VERSION", "latest"))
    ap.add_argument("--project", default=os.environ.get("WANDB_PROJECT", "accelerate-the-accelerators"))
    ap.add_argument("--entity", default=os.environ.get("WANDB_ENTITY"))
    ap.add_argument("--minimum-auc", type=float, default=float(os.environ.get("MINIMUM_AUC", MINIMUM_AUC)))
    args = ap.parse_args()

    try:
        import wandb
    except ImportError:
        print("error: wandb is not installed. Try: uv run --with wandb python fetch_model.py ...",
              file=sys.stderr)
        return 2

    if not _has_credentials(wandb):
        print("error: no W&B credentials found.", file=sys.stderr)
        print("       Set WANDB_API_KEY, or run `wandb login`,", file=sys.stderr)
        print("       or build from local disk with MODEL_SOURCE=disk.", file=sys.stderr)
        return 2

    name = f"model-{args.variant}:{args.version}"
    ref = f"{args.entity}/{args.project}/{name}" if args.entity else f"{args.project}/{name}"
    print(f"fetching {ref}")

    api = wandb.Api()
    try:
        art = api.artifact(ref, type="model")
    except Exception as exc:  # wandb raises several different types here
        print(f"error: could not fetch {ref}: {exc}", file=sys.stderr)
        return 1

    # The metrics travel with the artifact as metadata, so the gate can be
    # applied before anything is downloaded or copied.
    metrics = dict(art.metadata or {})
    auc = metrics.get("test_auc")
    if auc is None:
        print(f"error: {art.name} has no test_auc in its metadata; refusing to stage it.",
              file=sys.stderr)
        return 1
    if float(auc) < args.minimum_auc:
        print(f"error: {art.name} has test AUC {float(auc):.4f}, "
              f"below the {args.minimum_auc} threshold. Not staging it.", file=sys.stderr)
        return 1

    gap = metrics.get("gap")
    print(f"  {art.name}  test AUC {float(auc):.4f}"
          + (f", train/test gap {float(gap):.4f}" if gap is not None else ""))

    downloaded = Path(art.download())
    dest = Path(args.dest) / args.variant
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)

    for f in ("model.joblib", "metrics.json"):
        src = downloaded / f
        if not src.exists():
            print(f"error: {art.name} does not contain {f}", file=sys.stderr)
            return 1
        shutil.copy2(src, dest / f)

    # Recorded inside the image, so a running container can say which model
    # version it is serving rather than leaving it to be inferred from the tag.
    (dest / "model_source.json").write_text(json.dumps({
        "artifact": art.name,
        "version": art.version,
        "digest": art.digest,
        "project": args.project,
        "entity": args.entity or "(default)",
        "test_auc": float(auc),
        "minimum_auc": args.minimum_auc,
    }, indent=2) + "\n")

    print(f"  staged into {dest}")
    print(f"  version {art.version}  digest {art.digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
