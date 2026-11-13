# ML Workflow

The training pipeline as a **Vertex AI pipeline**: the same sequence `docker compose` runs, described
once so it runs without anyone's laptop awake. This is Milestone 3's automated-pipeline deliverable,
and what Milestone 5's retraining is built on.

Three steps: **`process` → `train` → `evaluate`.**

| step | image | what it does |
|---|---|---|
| `process` | `data-processor:latest` | cleans the raw GALI workbook into labelled train/test parquet |
| `train` | `model-training:latest` | trains one variant, writes the model and its `metrics.json` |
| `evaluate` | `python:3.12-slim` | returns whether test AUC ≥ `minimum_auc`; does not block deployment |

The first two steps package the same component implementations used by Compose. The pipeline
pulls registry images while Compose builds locally, so matching versions depends on publishing
the intended revision. `evaluate` returns a boolean against a threshold set in advance.
The current pipeline has no deployment step or conditional consumer of that boolean; returning
`False` does not fail the pipeline. The separate `scripts/deploy-api.sh` also does not read it.
The threshold is an evaluation result, not an enforced deployment gate; wiring enforcement remains
follow-up work.

## Run it

```bash
python pipeline.py                       # compile to pipeline.yaml -- offline, no credentials
python pipeline.py --submit              # compile, then submit it to Vertex AI
python pipeline.py --submit --no-cache   # ... and actually re-run every step
```

Compiling and submitting are separate on purpose: `pipeline.yaml` is a description, and nothing runs
until it is submitted. The compiled file is committed, so the graded repo holds the exact pipeline
that ran.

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
| `minimum_auc` | `0.65` | threshold for the returned boolean; below the 0.714 `form` currently reaches, above 0.50 |

Project, region and bucket come from `AC215_PROJECT`, `GOOGLE_CLOUD_REGION` and `GCS_BUCKET_DATA`.
`AC215_PROJECT` defaults to `ac215-aaron` and is deliberately **not** read from
`GOOGLE_CLOUD_PROJECT` — see the comment at the top of `pipeline.py` for the time that variable
pointed at an unrelated project and nearly created billable resources there.

## Caching will lie to you, and it did

**Pass `--no-cache` after changing any step's code.** This cost us a run and is worth knowing before
it costs you one.

Vertex caches a step by hashing its component definition and its inputs. Our components name their
images by the **`:latest` tag** — so rebuilding an image and pushing it leaves the tag string
unchanged, leaves the hash unchanged, and Vertex reuses the previous run's outputs.

We changed the label, rebuilt both images, pushed them, submitted, and got back:

```
process    SKIPPED
train      SKIPPED
evaluate   SUCCEEDED      <- and the pipeline reported SUCCEEDED
```

A green pipeline that ran nothing, and would have been filed as evidence for a label it never saw.
The same run with `--no-cache` took six minutes and all three steps actually ran.

The real fix is to name images by **digest** rather than by tag, so a rebuild changes the identifier
and the cache invalidates itself. That is Milestone 5 work; until then the flag is the honest way to
get a run that ran.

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
three steps genuinely executed rather than being served from cache. The
[13 November metadata read-check](../../docs/evidence/ms3-read-check-20261113.md#vertex-pipeline-metadata)
confirms their saved successful statuses and links the pipeline training artifact to the committed
metrics. Worker logs explicitly show W&B tracking was skipped for this run because its key was
absent; the existing W&B screenshot represents separate experiments. Exact source/image digest
and deployed-artifact identity remain unverified.

Root README: [How to run the ML pipeline](../../README.md#how-to-run-the-ml-pipeline).
