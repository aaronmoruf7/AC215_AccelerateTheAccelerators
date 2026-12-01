# Cloud Logging: a real request, logged

> **Captured when these services were running.** They are offline since 1 December 2026 — the education credit ran out and the billing account closed — so the commands below will not answer today. This is a record of what did happen, left as it was written.


MS3 objective 4 asks for logging and for a written record of how to reach it. This is one real
request to the deployed service, as Cloud Logging received it.

## How to reach the logs

```bash
gcloud logging read \
  'resource.type=cloud_run_revision AND resource.labels.service_name=api-service' \
  --project=ac215-aaron --limit=20 \
  --format="value(timestamp,severity,textPayload)"
```

Console: **Logging → Logs Explorer**, project `ac215-aaron`, resource `Cloud Run Revision`,
service `api-service`.

No client library is involved. The container logs to stdout and Cloud Run collects it.

## The request

Submitted to the live service on 2026-11-11, against revision `api-service-00004-plj`:

```bash
curl -s -X POST https://api-service-117015234674.us-east1.run.app/applications \
  -H 'Content-Type: application/json' -d @docs/evidence/example-application.json
```

```json
{
  "id": "1b090868-7d32-4158-9bb9-7110c2ad8bf2",
  "venture_name": "Solar Kiosk Collective",
  "score": 47,
  "model_version": "form",
  "created_at": "2026-11-11T03:53:43.337357+00:00"
}
```

## What Cloud Logging received

```
2026-11-11T03:53:43.056746Z  INFO api-service GET /health -> 200 in 10.6ms
2026-11-11T03:53:43.151727Z  INFO scoring scoring with 1/25 features absent
2026-11-11T03:53:43.332837Z  INFO scoring scored probability=0.4665 variant=form
2026-11-11T03:53:43.359510Z  INFO api-service application stored id=1b090868-... score=47
2026-11-11T03:53:43.360487Z  INFO api-service POST /applications -> 201 in 221.8ms
```

## What is monitored, and what is deliberately not

Per request: the endpoint, the status, the duration, the score, and how many of the 25 model
features were absent from the submission.

**No application content is logged.** The six free-text questions are a founder's own words about
their own venture, and they never reach the log — the lines above carry an id and a score and
nothing else. `src/api-service/api.py` states this at the handler, and a test in
`tests/test_api.py` asserts the model never receives those answers.

The startup line logs only the part of the database URL after `@`, so the host and database are
visible and the credentials are not.

## What to check first if it breaks

1. `GET /health` — is the service up and is a model loaded
2. Cloud Logging, filtered to the failing route
3. Whether the model file is in the image: the deploy tags every image with a date, so the running
   revision names the exact model it serves
