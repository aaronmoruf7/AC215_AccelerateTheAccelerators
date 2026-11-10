# API Service

Applications in, scores out. This is the only place in the system where the ranking model is
exposed.

Application endpoints, each one a step in [`docs/user-flows.md`](../../docs/user-flows.md):

| endpoint | flow step |
|---|---|
| `POST /applications` | founder step 2 — submits, and is scored immediately |
| `GET /applications?limit=X` | reviewer step 2 — opens the queue, ranked by score |
| `GET /applications/{id}` | reviewer step 3 — opens one to read it |
| `GET /health` | the first thing to check when something has stopped working |

The interview gateway adds an explicit application-to-interview handoff; see the
contract below. It does not change scoring or queue order.

Interactive documentation is generated from the Pydantic models and served at `/docs`;
the OpenAPI definition is at `/openapi.json`.

## Run it

```bash
# 1. train a model first -- the API will not invent one
cd ../.. && DATA_DIR=$PWD/data/processed OUTPUT_DIR=$PWD/data/models \
  python src/model-training/train.py --variant form

# 2. build the image (copies the model in, fails if there is none)
cd src/api-service && ./build.sh

# 3. run it
docker run --rm -p 8080:8080 accelerator-api:local
curl localhost:8080/health
```

Without Docker:

```bash
MODEL_DIR=../../data/models MODEL_VARIANT=form \
  uvicorn api:app --port 8080
```

## Configuration

| variable | default | what it does |
|---|---|---|
| `MODEL_DIR` | `/models` | where the trained model bundles live |
| `MODEL_VARIANT` | `form` | which trained variant to serve |
| `DATABASE_URL` | `sqlite:///./applications.db` | SQLite locally; Postgres in deployment |
| `INTERVIEW_SERVICE_URL` | `http://localhost:8002` | Interview HTTP service base URL. The component image sets `http://app:8000` for the included interview service; override for another deployment. No startup connection is made. |
| `INTERVIEW_ALLOWED_PROFILE_IDS` | `generic_accelerator_demo,yc_public_guidance` | Comma-separated installed profiles permitted for new links. Add a custom profile only after installing it upstream. |
| `LOG_LEVEL` | `INFO` | |
| `PORT` | `8080` | Cloud Run sets this; it is not ours to choose |

## Which model it serves, and why `form`

`src/model-training/train.py` trains six variants. The API serves **`form`** — trained on exactly
the 25 fields the application form collects.

That matters more than it sounds. The other variants train on 160–180 GALI columns, but the form
only ever asks 25 of them. Serving one of those would mean scoring a row with 135+ values missing on
every single request — training-serving skew built in on purpose. It is also the best model:

| variant | features | train AUC | test AUC | gap |
|---|---|---|---|---|
| `baseline` (what MS2 shipped) | 180 | 0.880 | 0.679 | 0.201 |
| `fair` — minus 19 protected characteristics | 161 | 0.873 | 0.676 | 0.197 |
| `tuned` — fair, regularized harder | 161 | 0.797 | 0.682 | 0.114 |
| `noprofit` — tuned, without `fins_profit_m1` | 160 | 0.807 | 0.667 | 0.140 |
| **`form` — only what the form asks** | **25** | 0.801 | **0.688** | **0.112** |
| `form_noprofit` | 24 | 0.766 | 0.673 | 0.093 |

Twenty-five questions beat 180 columns, with half the overfitting gap.

## What this service does not do

**It does not decide.** It ranks what is in front of a reviewer and records the decision the
reviewer makes. The score says where an expensive interview is worth spending; it is not an
admission recommendation, and nothing here gates anything. The cutoff in `GET /applications` is the
reviewer's own, set from the cohort capacity, and they can ask for more and scroll past it.

**It does not show the founder their score.** `POST /applications` returns the record so the
submitting client can confirm it was received. What a founder learns is whether they are invited to
an interview.

**It does not read the written answers into the model.** The six free-text answers are stored and
passed to the interview service, which picks each question from what the application leaves
unresolved. The ranking model has never seen free text and is not given any.

## Application-to-interview contract

The gateway uses the same application database and adds an `application_interviews`
table. One application has one durable interview link. The link's `id` is the public
interview ID; `session_id` is the separate interview-service identity. Existing
application rows and ranking behavior are unchanged.

| Public endpoint | Request | Effect |
|---|---|---|
| `POST /interviews` | `application_id`, optional `profile_id` | Commit the local link, then reserve an upstream session. No inference. |
| `GET /interviews/{id}` | None | Read the saved link and current upstream session. Never reserve, prepare or retry. |
| `POST /interviews/{id}/prepare` | `expected_revision` | Explicitly prepare the initial graph and opening question. |
| `POST /interviews/{id}/start` | `expected_revision` | Start a ready interview and release its prepared question. |
| `POST /interviews/{id}/answers` | `expected_revision`, `client_message_id`, `answer`, optional `skip` | Save and process one founder answer. |
| `POST /interviews/{id}/retry` | `expected_revision` | Explicitly continue a saved failed/interrupted step. |
| `POST /interviews/{id}/finish` | `expected_revision` | Finish with the recorded evidence and remaining gaps. |
| `GET /interviews/{id}/report` | None | Read the completed report and pre/post evaluations; unfinished interviews return 409. No inference. |

`POST /interviews` defaults to `generic_accelerator_demo`, the team-authored
20-minute/12-question profile. `yc_public_guidance` is optional public guidance,
not an official admissions rubric. No ranking cutoff automatically creates an
interview; a client must explicitly request one.

Example sequence, after receiving an application ID from `POST /applications`:

```bash
curl -X POST localhost:8080/interviews -H 'Content-Type: application/json' \
  -d '{"application_id":"<application UUID>"}'
curl 'localhost:8080/interviews/<interview UUID>'
curl -X POST 'localhost:8080/interviews/<interview UUID>/prepare' \
  -H 'Content-Type: application/json' -d '{"expected_revision":0}'
# Read the returned session.revision; use that value for the next explicit action.
curl -X POST 'localhost:8080/interviews/<interview UUID>/start' \
  -H 'Content-Type: application/json' -d '{"expected_revision":<ready revision>}'
curl -X POST 'localhost:8080/interviews/<interview UUID>/answers' \
  -H 'Content-Type: application/json' \
  -d '{"expected_revision":<current revision>,"client_message_id":"answer-unique-001","answer":"The founder’s exact answer."}'
```

Creation returns **201** for a new local link or **200** for an existing link:

```json
{
  "id": "<stable local interview UUID>",
  "application_id": "<application UUID>",
  "profile_id": "generic_accelerator_demo",
  "created_at": "<timestamp>",
  "reservation_status": "reserved",
  "session_id": "<upstream session ID>",
  "session": {"session_id": "<upstream session ID>", "revision": 0, "status": "preparing"},
  "reservation_error": null
}
```

`session`, when present, is the full upstream saved state. Its status, revision,
pending question, exact transcript, graph and errors remain available. A 200
response from preparation or answer processing can contain `session.status=error`:
that is a saved failed step, not successful preparation. Inspect the saved status.

If reservation times out or the interview service is unavailable, the local link
still returns with `reservation_status=pending`, `session_id=null`, and a sanitized
`reservation_error`. Repeating **POST /interviews** with the same application and
profile explicitly retries reservation using the stored request and stable
`application:<application UUID>` key. Concurrent requests and lost responses
converge on the same link and upstream reservation. GET never performs this retry.
The gateway verifies the returned reservation's original input fields before
binding its session ID; mismatches remain pending and expose no conflicting text.
Changing a linked application's profile returns **409**. A profile outside the
configured allowlist is rejected before creating a link; missing upstream profile
installation must be corrected by the operator, not by rewriting a saved request.

Each action makes at most one upstream HTTP request. The gateway never blindly
retries a mutation. Connect and pool timeouts are 5 seconds, writes 15 seconds,
read-only requests 30 seconds, and explicit mutation responses 300 seconds. A
timeout returns **504** with the stable interview ID; upstream work may still be
running. Read the current state before deciding what to do next. Keep the same
`client_message_id` and exact answer when recovering the same submission; use a new
ID for a genuinely new answer. Revisions and message IDs are forwarded unchanged.
Upstream revision/report conflicts remain **409**, invalid requests **422**,
connection failures **503**, and other upstream failures **502**. Error bodies and
transport exceptions are not copied into public error messages. There is no
alternative-provider fallback. Reservation failures are represented in the saved
link envelope described above rather than discarding the newly created local ID.

Only the **six exact written answers**, each preceded by its field name and question
label, are encoded into the upstream application. Their whitespace, quotes and
Unicode are preserved. No score, ranking, structured model features or rewritten
proposal is forwarded. Combined labeled text above the upstream 30,000-character
limit is rejected without truncation; the original application remains saved.
The create request rejects extra fields, including an application-text override.
The immutable reservation payload is stored with the link for recovery.

The current prototype has **no authentication or per-applicant authorization**.
UUIDs are identifiers, not access tokens. Keep it within the existing trusted local
or explicitly access-controlled deployment boundary. This change adds no invitation
emails, reviewer decisions, admission recommendations or new authentication scope.

## Tests

```bash
uv run --group dev pytest tests/
```

The application and gateway tests use no network and no real model. Application tests use a stand-in that returns a
fixed probability, so they assert the response's **shape** — a score comes back, it is in range, bad
input is refused, the queue is ordered, the model is handed exactly the columns it was fitted on and
never the founder's words. They never assert that a score is *correct*: a stand-in establishes
nothing about answer quality. That is measured offline, against a real model, by the ablation in
`src/model-training`.

Gateway tests use injected HTTPX transports and temporary SQLite databases. They
verify exact source transfer, the link commit before reservation, lost-response and
restart recovery, concurrent creation, safe errors, revision/message forwarding,
and read-only reports. `api.state["interview_gateway"]` is the injection seam;
construct `InterviewGateway(base_url=..., client=httpx.Client(transport=...))` in
tests. An injected client's lifecycle belongs to its caller. These tests establish
HTTP and persistence behavior, not interview judgment quality or deployment readiness.

For the three optional tests using both actual API implementations, install the
sibling component with `uv pip install -e ../interview-service`, then run
`uv run --no-sync pytest tests/ -q`. See the
[integration runbook](../interview-service/docs/ms3-interview-integration.md)
for the complete demo and deployment boundary. These tests skip explicitly when
the sibling package is absent; the application runtime still talks to it over
HTTP and does not require an `interviewer` import.

## Known issues

**Cold start is about 20 seconds**, almost all of it importing scikit-learn and pandas and
unpickling the model. On Cloud Run that is what the first request after an idle period will wait.
Setting minimum instances to 1 removes it and starts billing idle time — a deliberate trade, and one
to document rather than discover.

**The label makes nonprofits easier to rank highly.** See
[`docs/model-findings.md`](../../docs/model-findings.md). This is a property of the label, not of
this service, but it is visible here: submit a $0-revenue nonprofit and a $320k for-profit and the
nonprofit can score higher. Read that document before showing the queue to anyone.
