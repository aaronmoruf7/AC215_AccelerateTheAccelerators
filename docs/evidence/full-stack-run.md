# Full stack from one command

Recorded 2026-10-20 21:19 EDT, from an **empty** `data/` folder — the collector fetched
the dataset from the bucket itself. macOS, Docker Desktop, clean `milestone2` checkout.

## docker compose up --build

```
SERVICE          STATE     STATUS
app              running   Up About a minute (healthy)
data-collector   exited    Exited (0) 2 minutes ago
data-processor   exited    Exited (0) About a minute ago
db               running   Up 2 minutes (healthy)
ingest           exited    Exited (0) About a minute ago
model-training   exited    Exited (0) 40 seconds ago
```

## The collector, starting from nothing

```
data-collector-1  | downloading gs://ac215-accelerator-data/raw/gali/GALI_External_DataRelease_2020.xlsx (27.1 MB)
data-collector-1  | wrote /data/raw/GALI_External_DataRelease_2020.xlsx
```

## What the run produced

```
data/models/metrics.json
data/processed/test.parquet
data/processed/train.parquet
data/raw/GALI_External_DataRelease_2020.xlsx
```

## The interview service answering

```
$ curl http://127.0.0.1:8002/api/health
{
    "status": "ok",
    "mode": "demo",
    "reasoning_provider": "scripted_demo",
    "orchestration": "legacy",
    "storage": "postgresql",
    "retrieval": {
        "engine": "postgresql_pgvector",
        "mode": "sentence_transformers",
        "embedding_model": "sentence-transformers/all-MiniLM-L6-v2@c9745ed1d9f207416be6d2e6f8de32d1f16199bf",
        "dimension": 384
    },
    "api_key_configured": false,
    "authentication": {
        "method": "none",
        "credentials_verified": false,
        "google_project_configured": false
    },
    "decisions_experiment": "off",
    "source_snapshots_present": true,
    "contrast_demo_available": true
}
```
