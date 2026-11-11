# ML Workflow

The training pipeline as a **Vertex AI pipeline**: the same sequence `docker compose` runs, described
once so it runs without anyone's laptop awake. This is Milestone 3's automated-pipeline deliverable,
and what Milestone 5's retraining is built on.

Three steps: **`process` → `train` → `evaluate`.**

| step | image | what it does |
|---|---|---|
| `process` | `data-processor:latest` | cleans the raw GALI workbook into labelled train/test parquet |
| `train` | `model-training:latest` | trains one variant, writes the model and its `metrics.json` |
| `evaluate` | `python:3.12-slim` | **a gate, not a report** — passes only if test AUC ≥ `minimum_auc` |

The first two steps run the same images compose runs, so the pipeline and a developer's laptop cannot
drift apart. `evaluate` returns a boolean rather than printing a verdict, because the deploy decision
is a rule set in advance, not a judgment made afterwards by whoever is looking.

## Run it

```bash
python pipeline.py              # compile to pipeline.yaml -- offline, needs no credentials
python pipeline.py --submit     # compile, then submit it to Vertex AI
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
| `minimum_auc` | `0.65` | the deploy gate. Below the 0.695 `form` currently reaches, well above 0.50 |

Project, region and bucket come from `AC215_PROJECT`, `GOOGLE_CLOUD_REGION` and `GCS_BUCKET_DATA`.
`AC215_PROJECT` defaults to `ac215-aaron` and is deliberately **not** read from
`GOOGLE_CLOUD_PROJECT` — see the comment at the top of `pipeline.py` for the time that variable
pointed at an unrelated project and nearly created billable resources there.

## Two things that will look like errors and are not

- **Nothing declares an order.** No step says "run after". Each one takes the previous step's
  `.output`, and that single reference is both the data handoff and the dependency, so the platform
  derives the sequence from the wiring.
- **`--submit` prints a "bucket squatting attack" traceback.** It is noise and it cannot be switched
  off: `PipelineJob.submit()` always tries to confirm the `pipeline_root` bucket belongs to this
  project by reading a field our credential cannot read, logs the failure, and carries on. The
  submission is unaffected.

## Evidence

A completed run — 3/3 steps green, `variant form`, `minimum_auc 0.65` — is at
[`docs/evidence/vertex-pipeline-run.jpg`](../../docs/evidence/vertex-pipeline-run.jpg).

Root README: [How to run the ML pipeline](../../README.md#how-to-run-the-ml-pipeline).
