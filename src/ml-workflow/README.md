# ML Workflow

The training pipeline as a **Vertex AI pipeline**: the same sequence `docker compose` runs, described
once so it runs without anyone's laptop awake. This is Milestone 3's automated-pipeline deliverable,
and what Milestone 5's retraining is built on.

Three steps: **`process` → `train` → `evaluate`.**

| step | image | what it does |
|---|---|---|
| `process` | `data-processor@sha256:…` | cleans the raw GALI workbook into labelled train/test parquet |
| `train` | `model-training@sha256:…` | trains one variant, writes the model and its `metrics.json` |
| `evaluate` | `python:3.12-slim` | **a gate, not a report** — passes only if test AUC ≥ `minimum_auc` |

The first two steps run the same images compose runs, so the pipeline and a developer's laptop cannot
drift apart. `evaluate` returns a boolean rather than printing a verdict, because the deploy decision
is a rule set in advance, not a judgment made afterwards by whoever is looking.

## Run it

```bash
python pipeline.py                       # resolve the images to digests, then compile
python pipeline.py --submit              # ... and submit it to Vertex AI
python pipeline.py --no-cache --submit   # re-run steps whose code has not changed
python pipeline.py --allow-floating-tags # compile offline, unpinned -- for reading, not running
```

Compiling asks Artifact Registry which image each tag points at and writes the **digest** into the
pipeline, so it needs credentials. `--allow-floating-tags` skips that and works offline; it says so
loudly, because a pipeline compiled that way is not pinned to a known build.

Compiling and submitting are separate on purpose: `pipeline.yaml` is a description, and nothing runs
until it is submitted.

**The committed `pipeline.yaml` names its images by tag, and a submitted run does not.** It is
compiled with `--allow-floating-tags`, because resolving a digest needs Artifact Registry access
and this file has to be readable by anyone who clones the repo. So it shows the *shape* of the
pipeline — three steps, how they hand artifacts to each other, where the gate sits — and not the
exact build any particular run used.

A real submission resolves the digests first and prints what it pinned:

```
pinned us-east1-docker.pkg.dev/ac215-aaron/accelerator/data-processor:latest
    -> us-east1-docker.pkg.dev/ac215-aaron/accelerator/data-processor@sha256:…
```

That line, and the YAML Vertex receives, are what say which code ran. Do not read the committed
file as a record of a run.

**Recompile and commit `pipeline.yaml` whenever you change `pipeline.py`.** `evaluate` is a Python
component, so its source — docstring included — is embedded in the compiled YAML. Editing the
`.py` without recompiling leaves the two disagreeing with nothing to warn you:

```bash
python pipeline.py && git diff --stat pipeline.yaml   # empty diff means they agree
```

## Parameters

| parameter | default | notes |
|---|---|---|
| `raw_uri` | `/gcs/ac215-accelerator-data/raw/gali/GALI_External_DataRelease_2020.xlsx` | Vertex mounts the bucket at `/gcs`, so this is the object `data-collector` writes |
| `variant` | `form` | which training variant to build; `form` is what the API serves |
| `minimum_auc` | `0.65` | the deploy gate. Below the 0.714 `form` currently reaches, well above 0.50 |

Project, region and bucket come from `AC215_PROJECT`, `GOOGLE_CLOUD_REGION` and `GCS_BUCKET_DATA`.
`AC215_PROJECT` defaults to `ac215-aaron` and is deliberately **not** read from
`GOOGLE_CLOUD_PROJECT` — see the comment at the top of `pipeline.py` for the time that variable
pointed at an unrelated project and nearly created billable resources there.

## Caching lied to us once, and the fix is why the images are pinned

Vertex caches a step by hashing its component definition and its inputs — the image string
included. While the components named their images by the **`:latest` tag**, rebuilding and pushing
left that string unchanged, left the hash unchanged, and Vertex reused the previous run's outputs.

We changed the label, rebuilt both images, pushed them, submitted, and got back:

```
process    SKIPPED
train      SKIPPED
evaluate   SUCCEEDED      <- and the pipeline reported SUCCEEDED
```

A green pipeline that ran nothing, and would have been filed as evidence for a label it never saw.
The same run with `--no-cache` took six minutes and all three steps actually ran.

**This is now fixed.** `pipeline.py` resolves each tag to a digest before compiling, so the image
string moves whenever the image does and the cache key moves with it. Caching is safe to leave on,
and `--no-cache` means what it should: re-run a step whose code has not changed.

The Milestone 3 feedback asked us to *"make sure every pipeline run uses the exact version of your
code you expect"*. This is that. A digest names one immutable image; a tag names whatever was pushed
last, and a run record that says `:latest` cannot tell you afterwards which code it ran.

One trap worth knowing if you touch this file: kfp evaluates a `@dsl.container_component` when it is
**declared**, so the image string is read at import. Resolving a digest afterwards and reassigning
the module global changes nothing, and the compiled YAML still carries the tag — a failure that
looks like success. That is why the components are built inside `build_pipeline()`, after the images
are chosen, and why a test reads the compiled YAML back to prove the digest actually landed in it.

## Two things that will look like errors and are not

- **Nothing declares an order.** No step says "run after". Each one takes the previous step's
  `.output`, and that single reference is both the data handoff and the dependency, so the platform
  derives the sequence from the wiring.
- **`--submit` prints a "bucket squatting attack" traceback.** It is noise and it cannot be switched
  off: `PipelineJob.submit()` always tries to confirm the `pipeline_root` bucket belongs to this
  project by reading a field our credential cannot read, logs the failure, and carries on. The
  submission is unaffected.

## Evidence

A completed run — 3/3 steps green, `variant form`, `minimum_auc 0.65`, six minutes — is at
[`docs/evidence/vertex-pipeline-run.jpg`](../../docs/evidence/vertex-pipeline-run.jpg). That is run
`accelerator-ranker-20261111212709`, submitted with `--no-cache` after the label change, so all
three steps genuinely executed rather than being served from cache.

Root README: [How to run the ML pipeline](../../README.md#how-to-run-the-ml-pipeline).
