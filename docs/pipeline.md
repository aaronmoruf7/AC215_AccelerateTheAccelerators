# The pipeline

How to run everything, what each stage does, and which version of the data it used.

## Run it

```bash
docker compose up --build
```

One command. It builds every container and runs the pipeline stages in order, each one
waiting for the previous to finish successfully.

Nothing has to be placed by hand. The first stage fetches the raw dataset from the bucket
itself. All you need is credentials, once:

```bash
gcloud auth application-default login
```

That is **not** the same as `gcloud auth login`. The first logs in the `gcloud` command; this one
writes the file that client libraries inside the containers read. You need both.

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
- `metrics.json` — the artifact the last stage produced
- `full-stack-run.md` — the same command bringing up all five services, ending with the
  interview service answering on its health endpoint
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

No key file is ever committed. On the VM, the machine supplies credentials through the metadata
server. Locally, run `gcloud auth application-default login` once; the resulting file is mounted
read-only into the container that needs it. See `docs/environment-setup.md`.
