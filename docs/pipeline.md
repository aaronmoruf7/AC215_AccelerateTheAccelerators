# The pipeline

How to run everything, what each stage does, and which version of the data it used.

## Run it

```bash
docker compose up --build
```

One command. It builds every container and runs the pipeline stages in order, each one
waiting for the previous to finish successfully.

Nothing has to be placed by hand. The first stage fetches the raw dataset from the bucket
itself. All it needs is credentials.

**On the VM, that is already true** and nothing is required — see Credentials below.

**On a laptop**, two one-off steps:

```bash
cp docker-compose.override.yml.example docker-compose.override.yml
gcloud auth application-default login
```

`gcloud auth application-default login` is **not** the same as `gcloud auth login`. The first logs
in the `gcloud` command; this one writes the file that client libraries inside the containers read.
You need both. If that file does not exist, Docker silently creates an empty *directory* in its
place and the container fails with `DefaultCredentialsError`. Check it is a file:

```bash
ls -l ~/.config/gcloud/application_default_credentials.json
```

`data/` is in `.gitignore`. Nothing the pipeline reads or writes is ever committed — the dataset
is licensed and lives in the bucket.

## What runs, in order

```
gs://ac215-accelerator-data/raw/gali/GALI_External_DataRelease_2020.xlsx
        │
        ▼  data-collector
data/raw/GALI_External_DataRelease_2020.xlsx
        │
        ▼  data-processor
data/processed/train.parquet   data/processed/test.parquet
        │
        ▼  model-training
data/models/metrics.json
```

| stage | reads | writes | what it does |
|---|---|---|---|
| **data-collector** | the bucket | `data/raw/` | fetches the raw file, skipping the download if an identical copy is already there |
| **data-processor** | `data/raw/` | `data/processed/` | builds the label, drops leakage and identifier columns, caps outliers at the 99th percentile, splits by year |
| **model-training** | `data/processed/` | `data/models/` | trains the ranker, writes AUC, feature importance and the staleness curve |

Each stage is a container that runs once and exits. They hand work to each other through the
shared `./data` folder, which is the only thing they have in common — no stage imports another.

The interview service (`src/interview-service`) is a long-running web app rather than a pipeline
stage, so it is pulled in with compose `include:` from its own compose file. That component stays
the owner of its own configuration. It brings its own three services — a pgvector database, a
one-shot `ingest` step that builds the corpus index, and the `app` itself on port 8002 — so
`docker compose up --build` really does start everything:

```
$ docker compose ps -a
SERVICE          STATE     STATUS
data-collector   exited    Exited (0)
data-processor   exited    Exited (0)
model-training   exited    Exited (0)
db               running   healthy
ingest           exited    Exited (0)
app              running   http://127.0.0.1:8002
```

## Which data version was used

The pipeline has no database and no hidden state, so a run is identified by the bytes that went
into it. These are the SHA-256 hashes from the recorded run in `docs/evidence/`:

| file | SHA-256 | size |
|---|---|---|
| `data/raw/GALI_External_DataRelease_2020.xlsx` | `e25356e8…4ca675` | 26 MB |
| `data/processed/train.parquet` | `d75b7675…798125` | 6,410 rows |
| `data/processed/test.parquet` | `4c01b080…001a0f` | 3,157 rows |
| `data/models/metrics.json` | `304c7872…0f9a1f` | 180 features |

Same input hash plus same image means the same output. Different numbers mean the input changed,
not the code.

This is not a claim, it is a check we ran: the pipeline was run twice, hours apart, the second
time from an **empty** `data/` folder with the collector pulling the dataset fresh from the
bucket. All four hashes came back identical.

DVC now does this properly as well: `gali.dvc` at the repo root pins the raw file by hash, with
`gs://ac215-accelerator-data/dvc-store` as the remote, so a fresh clone can `dvc pull` the exact
bytes a past run used. The table above stays because it covers the derived files too, which DVC
does not yet track.

## Evidence of a run

`docs/evidence/` holds a complete run from the raw file through to the trained model:

- `pipeline-run.log` — the full output of `docker compose up --build`, both pipeline stages
- `metrics.json` — the artifact that run's last stage produced. It is the **Milestone 2 `baseline`**:
  180 features, test AUC 0.679, and protected founder characteristics still among its top features.
  Kept as the record of that run, not as a description of what we ship
- `metrics-form.json` — the **shipped** model's metrics: the 25-feature `form` variant, test AUC
  0.714, precision@20% 63.9% at a 1.90× lift, and no protected characteristic anywhere in it. This
  is the one to read for current feature importances
- `full-stack-run.md` — the same command bringing up the interview half alongside the pipeline
  (`app`, `db`, `ingest` and the three batch stages), ending with the interview service answering
  on its health endpoint. Recorded on the Milestone 2 checkout, before `api-service` joined
  compose — the API's own evidence is `api-container-run.md` and, in the cloud,
  `cloud-end-to-end.md`
- `vm-running.png` — the Compute Engine instance running in the console

Results from that run:

```
train AUC 0.880   test AUC 0.679   6,410 train rows   3,157 test rows   180 features

how fast it goes stale (trained on 2013-2015 only)
  2016  +1y  n=1,881  AUC 0.666
  2017  +2y  n=2,228  AUC 0.658
  2018  +3y  n=2,003  AUC 0.666
  2019  +4y  n=1,154  AUC 0.673
```

Two things we would rather say ourselves than have asked:

- **The gap between train and test AUC is large**, so the model is overfitting. It is a baseline,
  and the next step is regularisation and dropping the dominant feature to see what is left.
- **`fins_profit_m1` carries seven times the importance of the next feature** and is partly
  circular, because being profitable is part of how the label is defined. The staleness curve was
  run to check a separate worry — that a model trained on old cohorts decays — and it came out
  flat, which is the useful result here.

## Credentials

`docker-compose.yml` names no credential path at all. That is the whole design: with nothing set,
the Google client library asks the machine it is running on. On a GCE VM that is the metadata
server at `169.254.169.254`, which returns a short-lived token for the VM's attached service
account. Nothing is stored, nothing expires into the repo, and there is no file to leak.

A laptop has no metadata server, so it is the exception, and the exception lives in
`docker-compose.override.yml` — a file Compose loads automatically when present and `.gitignore`
keeps untracked. `docker-compose.override.yml.example` shows its two lines. That way the committed
compose file contains no credential path, and the only machine that reads a key file is the one
sitting in front of you.

| where | how the container proves who it is |
|---|---|
| GCE VM | metadata server, short-lived token, nothing stored |
| laptop | ADC file, mounted read-only, named only in the untracked override |
| GitHub Actions | would use Workload Identity Federation — not wired up |

See `docs/environment-setup.md`.
