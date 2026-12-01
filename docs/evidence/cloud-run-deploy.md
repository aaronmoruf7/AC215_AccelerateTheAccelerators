# Evidence: the API deployed on Cloud Run

> **Captured when these services were running.** They are offline since 1 December 2026 — the education credit ran out and the billing account closed — so the commands below will not answer today. This is a record of what did happen, left as it was written.


Captured 2026-11-09 21:15 EST, against the service deployed by `./scripts/deploy-api.sh`.

**URL: https://api-service-117015234674.us-east1.run.app** — public, no Google account needed.

The same three calls as [`api-container-run.md`](api-container-run.md), which ran the image on a
laptop. The requests are identical; only the host changed.

## The service in the console

![Cloud Run service details for api-service: revision 00003-j5m serving 100% of traffic](cloud-run-service.png)

Captured from the Cloud Run console after the restart below. Revision `00003-j5m` serves all
traffic. Its settings match the deploy command: max instances 2, memory 1 GiB, port 8080, and the
image from `us-east1-docker.pkg.dev/ac215-aaron/accelerator`. Revision `00001` is marked failed.
It was the first deploy, before a project owner had allowed the service account to read the
`DATABASE_URL` secret. It never served traffic. The browser tabs, address bar and the deploying
account's email were cropped or blanked out.

## The service

```
$ gcloud run services describe api-service --region=us-east1 --project=ac215-aaron
✔ Service api-service in region us-east1

URL:     https://api-service-117015234674.us-east1.run.app
Ingress: all
Traffic:
  100% LATEST (currently api-service-00003-j5m)

  Revision api-service-00003-j5m
    Image:           us-east1-docker.pkg.dev/ac215-aaron/accelerator/api-service:20261110-021506
    Port:            8080
    Memory:          1Gi
    CPU:             1000m
    Secrets:
      DATABASE_URL   api-database-url:latest
  Service account:   api-service@ac215-aaron.iam.gserviceaccount.com
  Concurrency:       80
  Scaling:
    Max instances:   2
  SQL connections:   ac215-aaron:us-east1:accelerator-db
  Timeout:           300s
```

Its identity holds two roles and nothing else — not the default compute account, not `roles/editor`:

```
$ gcloud projects get-iam-policy ac215-aaron --flatten='bindings[].members' \
    --filter='bindings.members:serviceAccount:api-service@ac215-aaron.iam.gserviceaccount.com' \
    --format='value(bindings.role)'
roles/cloudsql.client

$ gcloud secrets get-iam-policy api-database-url --project=ac215-aaron \
    --flatten='bindings[].members' --format='value(bindings.role,bindings.members)'
roles/secretmanager.secretAccessor  serviceAccount:api-service@ac215-aaron.iam.gserviceaccount.com

$ gcloud run services get-iam-policy api-service --region=us-east1 --project=ac215-aaron \
    --flatten='bindings[].members' --format='value(bindings.role,bindings.members)'
roles/run.invoker  allUsers
```

## `GET /health` — up, over HTTPS, with the model loaded

```
$ curl https://api-service-117015234674.us-east1.run.app/health
{"status":"ok","model_loaded":true,"model_variant":"form","n_features":25}
HTTP 200 in 0.233572s
```

## `POST /applications` — a founder submits, and is scored at once

```
$ curl -X POST https://api-service-117015234674.us-east1.run.app/applications \
    -H "content-type: application/json" -d @docs/evidence/example-application.json
{"id":"542636d1-6f09-4d94-b181-e838de95b135","venture_name":"Solar Kiosk Collective","score":43,"model_version":"form","created_at":"2026-11-10T02:15:55.746329+00:00"}
HTTP 201
```

## `GET /applications` — the reviewer's queue lists it

```
$ curl "https://api-service-117015234674.us-east1.run.app/applications?limit=5"
[{"rank":1,"id":"542636d1-6f09-4d94-b181-e838de95b135","venture_name":"Solar Kiosk Collective","score":43,"created_at":"2026-11-10T02:15:55.746329+00:00"}]
HTTP 200
```

## The application survives a restart

This is the check that tells Cloud SQL apart from the SQLite default. With SQLite the file lives
inside the container, so a new container starts with an empty queue.

Cloud Run has no restart button. Updating a label creates a new revision, which starts new
containers and moves all traffic to them:

```
$ gcloud run services update api-service --region=us-east1 --project=ac215-aaron \
    --update-labels=restarted-at=20261110-021607
Service [api-service] revision [api-service-00003-j5m] has been deployed and is serving 100 percent of traffic.

$ curl "https://api-service-117015234674.us-east1.run.app/applications?limit=5"
[{"rank":1,"id":"542636d1-6f09-4d94-b181-e838de95b135","venture_name":"Solar Kiosk Collective","score":43,"created_at":"2026-11-10T02:15:55.746329+00:00"}]
HTTP 200 in 0.198562s
```

Same id, same score. Cloud Logging shows the request was answered by a container that did not exist
when the application was submitted — revision `00003`, started at 02:16:11, against a submission
made to revision `00002` at 02:15:55:

```
$ gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.revision_name="api-service-00003-j5m"' \
    --project=ac215-aaron --format='value(timestamp,textPayload)'
02:16:11.831Z  Starting new instance. Reason: DEPLOYMENT_ROLLOUT - Instance started due to traffic shifting between revisions ...
02:16:20.958Z  INFO:     Started server process [2]
02:16:22.019Z  INFO api-service database ready url=/interviewer?host=/cloudsql/ac215-aaron:us-east1:accelerator-db
02:16:30.269Z  INFO scoring loaded model variant=form features=25 from /models/form/model.joblib
02:16:30.289Z  INFO:     Uvicorn running on http://0.0.0.0:8080 (Press CTRL+C to quit)
02:16:30.289Z  Default STARTUP TCP probe succeeded after 1 attempt for container "api-service-1" on port 8080.
02:16:35.611Z  INFO api-service GET /applications -> 200 in 16.1ms
```

The `database ready` line logs everything after the `@` in `DATABASE_URL`, so the password never
reaches the logs. A search of the service's logs for `interviewer:` — the start of the credentials
part of the URL — returns nothing.

## How long a cold start takes

Revision `00003` took 18.5 seconds from `Starting new instance` to serving: about 9 seconds before
the server process starts, then about 9 more connecting to Cloud SQL and loading scikit-learn and
the model. That is the wait on the first
request after an idle period, as the README says. `--min-instances=1` removes it and bills idle time.
