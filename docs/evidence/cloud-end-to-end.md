# The whole system, in the cloud, in one request chain

MS3's premise is that the system runs somewhere that is not a laptop and has a front door. This is
that door being used: a founder's application scored by the model, then an interview opened on it —
two Cloud Run services and one Cloud SQL database, called from outside with no credentials.

Captured 2026-11-11 against `api-service` revision deployed from image tag `20261111-041053`.

## 1. Submit an application and get a score

```bash
curl -s -X POST https://api-service-117015234674.us-east1.run.app/applications \
  -H 'Content-Type: application/json' -d @docs/evidence/example-application.json
```

```json
{
  "id": "89888c22-2b5c-43bb-a78c-100d9475f2c1",
  "venture_name": "Solar Kiosk Collective",
  "score": 47,
  "model_version": "form",
  "created_at": "2026-11-11T04:13:..."
}
```

Scored inside the submit request, as `docs/user-flows.md` specifies. The score is 47 under the
corrected label; it was 43 under the one that waived profitability for nonprofits.

## 2. Open an interview on that application

```bash
curl -s -X POST https://api-service-117015234674.us-east1.run.app/interviews \
  -H 'Content-Type: application/json' \
  -d '{"application_id":"89888c22-2b5c-43bb-a78c-100d9475f2c1"}'
```

```json
{
  "id": "34b20a97-8732-4ef4-a472-eff928143547",
  "application_id": "89888c22-2b5c-43bb-a78c-100d9475f2c1",
  "profile_id": "generic_accelerator_demo",
  "reservation_status": "reserved",
  "session_id": "session_reserved_917a37f2...",
  "session": { "status": "preparing", "schema_version": "1.1.0", "revision": 0, ... }
}
```

The session carries all six written answers through to the interview, under their own question
headings. The ranking model never sees them — that separation is asserted by a test in
`src/api-service/tests/test_api.py`.

## What this proves about the architecture

Two Cloud Run services, one Cloud SQL instance:

| | |
|---|---|
| `api-service` | **public.** The front door. Scores applications, serves the reviewer's queue, and proxies interview calls. |
| `interview-ms3-preview` | **private.** Anonymous requests get 403. Only `api-service@` may call it. |

The interview backend is deliberately not public. The public API calls it with a Google identity
token minted from its own service account, which is why `scripts/deploy-api.sh` sets
`INTERVIEW_AUTH_MODE=iam` and an audience, and why `api-service@` holds `roles/run.invoker` on the
backend and nothing else does besides the backend's own account.

## Two failures on the way here, both worth recording

**`interview_unavailable`.** The deployed API had exactly one environment variable, `DATABASE_URL`.
`deploy-api.sh` was written before the interview integration merged, so it never set
`INTERVIEW_SERVICE_URL`; the gateway fell back to its default `http://localhost:8002` and reached
nothing. Note that the request still returned **201** and saved the interview link — the design
treats an unreachable backend as a recoverable state rather than a lost application.

**`interview_identity_rejected`.** With the URL set, the backend logged
`The IAM principal lacks {run.routes.invoke} permission` and returned 403. The invoker grant had
been made to `interview-ms3-preview@` — the backend's own account — rather than to `api-service@`,
the account actually making the call. After granting the right one, the first attempt still failed:
Cloud Run IAM took about a minute to propagate. Worth knowing before assuming a config is wrong.
