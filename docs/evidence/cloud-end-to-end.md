# The whole system, in the cloud, in one request chain

> **Captured when these services were running.** They are offline since 1 December 2026 — the education credit ran out and the billing account closed — so the commands below will not answer today. This is a record of what did happen, left as it was written.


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

## 3. Actually conduct the interview

Captured 2026-11-11 23:44 UTC. `reserved` only proves the handoff; this is the interview running.
Every call below goes to the **public** API, which forwards to the private backend.

```bash
API=https://api-service-117015234674.us-east1.run.app
IV=c9722194-6c50-42e4-a1a5-3ce13a14660b    # from POST /interviews

curl -s -X POST $API/interviews/$IV/prepare -H 'Content-Type: application/json' \
  -d '{"expected_revision":0}'
# -> status "ready", revision 3, plan_id plan_d6f5ed405bdf46e1

curl -s -X POST $API/interviews/$IV/start -H 'Content-Type: application/json' \
  -d '{"expected_revision":3}'
# -> status "active", revision 4, turn 1 of 12
```

The first question, chosen from the plan rather than a fixed script:

> What observable milestone would you aim to reach during an illustrative three-month program?

```bash
curl -s -X POST $API/interviews/$IV/answers -H 'Content-Type: application/json' -d '{
  "expected_revision": 4,
  "client_message_id": "review-check-0001",
  "answer": "Go from three boutiques to ten, and from forty pieces a month to a hundred and fifty. We would know by the reorder rate: right now two of the three reorder every month."
}'
# -> status "active", revision 7, turn 2 of 12
```

The transcript after that call, which is the loop working:

| | |
|---|---|
| interviewer | What observable milestone would you aim to reach during an illustrative three-month program? |
| founder | Go from three boutiques to ten… we would know by the reorder rate: right now two of the three reorder every month. |
| interviewer | **What observable result would tell you that this milestone was achieved?** |

The follow-up is the point: the founder gave a target and a proxy, and the interview pressed for the
observable that would settle it. `turn_count` of 12 is the cap `docs/user-flows.md` specifies.

Two things a reader should notice in the request shapes above. **`expected_revision`** must match the
session's current revision, so a stale client cannot overwrite a newer state — the revision jumped
0 → 3 → 4 → 7 because a single call can advance it several times. **`client_message_id`** is an
idempotency key on answers, so a retried submission cannot be recorded as a second answer.

**Timing.** `POST /interviews` took **61s** on the first call of the session and under a second
after. Both services run at `min-instances=0`, and the interview backend loads a sentence-embedding
model at startup. Everything after the cold start was sub-second. Worth knowing before a live demo:
send one throwaway request first.

## 4. The label change, live

The label was rebuilt on 12 November (see `docs/model-findings.md` section 4) and the API redeployed
with the retrained model: revision **api-service-00006-2f9**, image tag **20261112-014727**.

The same application, submitted before and after:

```bash
curl -s -X POST $API/applications -H 'Content-Type: application/json' \
  -d @- <<'JSON'
{ "venture_name": "Clinic Records Co", ... $320k revenue, 19 staff, >20% margin ... }
JSON
```

| | score |
|---|---|
| old label (multiple-based growth) | 49 |
| **new label (regional bars, three routes)** | **63** |

That is the inversion closing on the deployed service, not just in a notebook. Under the old label
a $1,200 hand-weaving business scored 70 and this $320k venture scored 49.

### The queue, after

`POST /applications` stores the score computed at submission time and there is no re-scoring
endpoint, by design: this is an append-only application log, and a row records what the model said
when that founder applied. The consequence is that a redeploy leaves older rows carrying older
scores, and a queue holding both vintages is not ranked by any single model. The rows from before
the label change were all our own smoke tests from deploys and debugging, so they were deleted and
the eight synthetic applications in `scripts/seed-demo-applications.py` resubmitted. The live queue
now reads:

| rank | score | venture | revenue at application |
|---|---|---|---|
| 1 | 64 | Cold Chain Collective | $145,000 |
| 2 | 63 | Clinic Records Co | $320,000 |
| 3 | 56 | Solar Kiosk Collective | $48,000 |
| 4 | 34 | Tabia Learning | $26,000 |
| 5 | 32 | Maji Works | $3,000 |
| 6 | 26 | Seed Share Trust | $0, nonprofit |
| 7 | 20 | Anwa Crafts | $1,200 |
| 8 | 18 | Mazao Agritech | $9,000, negative ROI |

**Anwa Crafts was ranked 1st at 70 under the old label and is 7th at 20 under the new one.** That is
the same $1,200 hand-weaving business, scored by the same code path, before and after the label was
rebuilt — and it is the clearest single piece of evidence that the inversion described in
`docs/model-findings.md` section 4 is actually closed on the deployed service.

The ventures are synthetic. No GALI respondent appears in them: the real data is licensed and
describes identifiable ventures.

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
