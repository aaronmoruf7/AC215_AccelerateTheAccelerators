# Full stack from one command

Recorded 2026-10-20 20:23 EDT on macOS, Docker Desktop, from a clean milestone2 checkout.

## docker compose up --build

```
 89f0daa30241 Waiting 0B
 74d908e27d8d Waiting 0B
 Image accelerate-the-accelerators-data-processor Built 
 Image accelerate-the-accelerators-model-training Built 
 Image accelerate-the-accelerators-ingest Built 
 Image accelerate-the-accelerators-app Built 
 Volume accelerate-the-accelerators_source_raw Created 
 Volume accelerate-the-accelerators_source_raw Created 
 Volume accelerate-the-accelerators_embedding_cache Created 
 Volume accelerate-the-accelerators_embedding_cache Created 
 Volume accelerate-the-accelerators_source_normalized Created 
 Volume accelerate-the-accelerators_source_normalized Created 
 Volume accelerate-the-accelerators_database Created 
 Volume accelerate-the-accelerators_database Created 
 Container accelerate-the-accelerators-db-1 Created 
 Container accelerate-the-accelerators-ingest-1 Created 
 Container accelerate-the-accelerators-app-1 Created 
 Container accelerate-the-accelerators-db-1 Started 
 Container accelerate-the-accelerators-data-processor-1 Started 
 Container accelerate-the-accelerators-data-processor-1 Waiting 
 Container accelerate-the-accelerators-db-1 Waiting 
 Container accelerate-the-accelerators-db-1 Healthy 
 Container accelerate-the-accelerators-ingest-1 Started 
 Container accelerate-the-accelerators-ingest-1 Waiting 
 Container accelerate-the-accelerators-db-1 Waiting 
 Container accelerate-the-accelerators-db-1 Healthy 
 Container accelerate-the-accelerators-data-processor-1 Exited 
 Container accelerate-the-accelerators-model-training-1 Started 
 Container accelerate-the-accelerators-ingest-1 Exited 
 Container accelerate-the-accelerators-app-1 Started 
```

## Final state

```
SERVICE          STATE     STATUS
app              running   Up 43 seconds (healthy)
data-processor   exited    Exited (0) 54 seconds ago
db               running   Up About a minute (healthy)
ingest           exited    Exited (0) 44 seconds ago
model-training   running   Up 53 seconds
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
