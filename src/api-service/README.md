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

MS4 adds [allowlisted context, browser handoff links and a compact reviewer GET](docs/ms4-interview-handoff.md).
The standalone interview UI remains independently runnable; see the
[grader guide](../../docs/ms4-interviewer.md).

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
| `INTERVIEW_UI_BASE_URL` | unset | Optional browser-reachable HTTP(S) origin for links to the existing interview/reviewer session. Dedicated origin/root only; no subpath. Unset returns `ui_links: null`. This is separate from the private server-to-server address. |
| `INTERVIEW_ALLOWED_PROFILE_IDS` | `generic_accelerator_demo,yc_public_guidance` | Comma-separated installed profiles permitted for new links. Add a custom profile only after installing it upstream. |
| `INTERVIEW_AUTH_MODE` | `none` | `none` for trusted local/container networking; `iam` obtains a Google ID token for the private upstream service. Invalid modes fail configuration. |
| `INTERVIEW_TOKEN_AUDIENCE` | unset | Required in `iam` mode: the receiving Cloud Run service's HTTPS URL, without `/api`, credentials, query or fragment. It may differ from a tagged request URL. |
| `LOG_LEVEL` | `INFO` | |
| `PORT` | `8080` | Cloud Run sets this; it is not ours to choose |
| `PLATFORM` | this machine's | `build.sh` only. `linux/amd64` for Cloud Run |

## Deployment

On Cloud Run, with applications stored in Cloud SQL Postgres rather than the SQLite default — Cloud
Run discards containers, and a SQLite file inside one goes with it. `DATABASE_URL` comes from Secret
Manager in the Cloud SQL unix-socket form:

```
postgresql+psycopg://interviewer:<password>@/interviewer?host=/cloudsql/ac215-aaron:us-east1:accelerator-db
```

```bash
./scripts/deploy-api.sh deploy        # from the repo root: rebuild, push, redeploy
```

The configuration, the service account, and how to roll back are in the root README under
[How the service is deployed](../../README.md#how-the-service-is-deployed).

## Which model it serves, and why `form`

`src/model-training/train.py` trains six variants. The API serves **`form`** — trained on exactly
the 25 fields the application form collects.

That matters more than it sounds. The other variants train on 160–180 GALI columns, but the form
only ever asks 25 of them. Serving one of those would mean scoring a row with 135+ values missing on
every single request — training-serving skew built in on purpose. It is also the best model:

| variant | features | train AUC | test AUC | gap | p@20% |
|---|---|---|---|---|---|
| `baseline` — everything available | 180 | 0.918 | **0.742** | 0.176 | 65.1% |
| `fair` — minus 19 protected characteristics | 161 | 0.916 | 0.739 | 0.177 | 65.6% |
| `tuned` — fair, regularized harder | 161 | 0.857 | 0.738 | 0.119 | 64.6% |
| `noprofit` — tuned, without `fins_profit_m1` | 160 | 0.840 | 0.738 | 0.103 | 65.1% |
| **`form` — only what the form asks** | **25** | 0.793 | 0.714 | **0.079** | 63.9% |
| `form_noprofit` | 24 | 0.793 | 0.715 | 0.078 | 63.4% |

**`form` is not the best variant and ships anyway.** `baseline` reaches 0.742; serving it would
mean scoring every live application with 135+ of its columns missing, because the form asks 25. The
0.028 of AUC buys a model whose inputs exist in production. It does have the lowest overfitting gap
of the six, at 0.079.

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

The application has **no in-app authentication or per-applicant authorization**.
UUIDs are identifiers, not access tokens. Local mode is for trusted local/container
networking. The private MS3 deployment uses Cloud Run IAM as described below; an
authorized caller can access all applications in that deployment. It is a staff
integration preview, not a public founder portal. This change adds no invitation
emails, reviewer decisions, admission recommendations or founder account system.

## Private Cloud Run preview and service identity

Protect the API preview **at the Cloud Run boundary**, before any application or
interview route runs. Deploy a separate private preview instead of changing a
teammate's existing public service. Keep the Invoker IAM check enabled, require
authentication, and do not grant `roles/run.invoker` to `allUsers` or
`allAuthenticatedUsers`. Grant it only to the intended staff/test identities.
Apply the same private-service policy to the interview service; give the API
preview's attached service account `roles/run.invoker` on that interview service.
IAM protects `/applications`, `/interviews`, their reports, `/docs` and `/health`
at the service boundary. Network ingress can remain reachable by authorized
staff outside the VPC; reachability is not permission to invoke. See Google's
[Cloud Run IAM access control](https://docs.cloud.google.com/run/docs/securing/managing-access)
and [service-to-service authentication](https://docs.cloud.google.com/run/docs/authenticating/service-to-service).

**Data isolation is part of this boundary.** Do not point a private preview at an
applications database/table readable by an existing public API. Its public GET
routes would expose the same submissions regardless of the preview's IAM policy.
Use a dedicated database or isolated schema and credentials inaccessible to the
public service. Keep input synthetic until both access and storage separation are
verified. Configure a persistent interview store as well; Cloud Run's container
filesystem is not durable session storage.

The cloud image includes the optional dependency extra:

```bash
uv sync --frozen --no-dev --no-install-project --extra cloud
```

For the private API preview, set the following deployment environment variables
(substitute the actual receiving service URL):

```text
INTERVIEW_SERVICE_URL=https://PRIVATE-INTERVIEW-SERVICE.run.app
INTERVIEW_AUTH_MODE=iam
INTERVIEW_TOKEN_AUDIENCE=https://PRIVATE-INTERVIEW-SERVICE.run.app
```

`interview_auth.py` calls `google.oauth2.id_token.fetch_id_token` lazily using the
attached workload identity/ID-token-capable ADC. No credential file or token is
baked into the image. Ordinary end-user ADC is not a promise that ID-token minting
is supported; the intended Cloud Run path uses its attached service account and
metadata server. Each outgoing request obtains a token for its configured
audience. Tokens are never stored in the application database or logged, and
caller-supplied authorization headers are not forwarded. Credential transport
requests are bounded to at most five seconds each (shorter SDK timeouts remain
shorter); the authentication library may make multiple discovery requests.

IAM mode requires HTTPS and an explicit service audience. Credential acquisition
or a missing cloud extra fails safely with `interview_identity_unavailable` and
**no upstream HTTP request**. An upstream 401/403 becomes the sanitized
`interview_identity_rejected` error. Neither failure triggers an unauthenticated
fallback, a second mutation, or automatic token-refresh retry. Redirects are not
followed, so tokens are not forwarded to a different destination. Startup and
`GET /health` do not fetch credentials or contact the interview service.

These settings do **not** verify or install inbound IAM policy. The deployment
owner must capture separate access evidence before using non-synthetic data:

1. Both services require authentication with the Invoker IAM check enabled; their
   policies contain no public invoker principals.
2. Anonymous requests to the preview's application routes and to the interview
   service return 401/403 and reveal no application/session content.
3. An intended staff identity can invoke the API preview; its attached service
   account can invoke the private interview service with the configured audience.
4. An unauthorized identity cannot invoke either service. The existing public
   service cannot read the preview's application data.
5. A synthetic reservation/prepare/answer/report sequence works, and read-only
   views leave revisions and model-call counts unchanged.

Local credential-free tests prove token routing and failure handling only. They
do not prove deployed IAM permissions, Cloud SQL isolation, or cloud readiness.

### Deploy the approved private preview

`scripts/deploy_private_preview.sh` is restricted to project `ac215-aaron`, region
`us-east1`, and services `interview-ms3-preview` and `api-ms3-preview`. It deploys
these services only; it does not provision or alter IAM, service accounts,
databases, secrets, registries or the existing public `api-service`. Prerequisites
already provisioned for this preview are:

- Service account `interview-ms3-preview@ac215-aaron.iam.gserviceaccount.com`.
- Cloud SQL connection `ac215-aaron:us-east1:accelerator-db`, with dedicated
  database and database user `interview_ms3_preview`.
- Secret `interview-ms3-preview-database-url`, pinned version **1**, containing
  the preview connection URL. The script references its name; it never accesses
  or prints the secret value. Both services accept its `postgresql+psycopg://`
  scheme; the interview adapters normalize it for their direct driver.
- Published digest-pinned images in the corresponding `interview-ms3-preview`
  and `api-ms3-preview` repositories under
  `us-east1-docker.pkg.dev/ac215-aaron/accelerator/`. The backend image must contain
  the frozen release and pinned MiniLM weights with cache paths
  `/cache/embeddings` and `/cache/huggingface`. The API image includes the trusted
  form model and cloud identity dependency extra.

At the first 2026-11-09 checkpoint, the backend resource was created privately but was
**not Ready**: `SecretsAccessCheckFailed`. The deploying Editor could not grant
the missing IAM permissions. An allocated service URL or an anonymous 404 while
the service is unready does not establish that the application works or that its
ready-state access boundary has passed verification. Do not make it public or
bypass IAM to resolve this failure.

At the completed checkpoint that night (10 November UTC), all three grants below
were confirmed, including the workload's backend `roles/run.invoker`. Both private
services passed **nine real-HTTP lifecycle checks** and **five GET-only persistence
checks after replacement with new revisions**. The graph, exact answer, pre/post
evaluations and saved report survived; duplicate answers were idempotent and
stale revisions were rejected. Anonymous access still returns 403; intended
staff/workload access succeeds. The existing public API remains unchanged.

The first failed cloud attempt remains retained. Its original pending reservation
later recovered using the same application/link and zero model calls, and the
recovered reservation also survived the service replacements. See the
[current cloud record](../interview-service/docs/ms3-cloud-verification.md) for
IDs, image/revision provenance, hashes, timings and preserved failure history.
The cloud check uses **scripted reasoning with real frozen-corpus MiniLM RAG**;
the two-answer direct Gemini walkthrough is a separate test.

Reviewers can use the [private-cloud walkthrough](../interview-service/docs/ms3-interview-integration.md#review-the-private-cloud-preview)
with an approved caller identity. Grader/user access must be arranged separately;
the working service-to-service grant does not give every user access.

A project/secret/service IAM owner must verify these three scoped prerequisites
when reproducing the deployment. All three are now confirmed for this preview.
They are deliberately outside the deployment script:

```bash
# Cloud SQL connection permission for the preview's attached workload identity.
gcloud projects add-iam-policy-binding ac215-aaron \
  --member=serviceAccount:interview-ms3-preview@ac215-aaron.iam.gserviceaccount.com \
  --role=roles/cloudsql.client --condition=None

# Read only this preview database secret, not every secret in the project.
gcloud secrets add-iam-policy-binding interview-ms3-preview-database-url \
  --project=ac215-aaron \
  --member=serviceAccount:interview-ms3-preview@ac215-aaron.iam.gserviceaccount.com \
  --role=roles/secretmanager.secretAccessor --condition=None

# Let the API's attached identity invoke only the private interview service.
gcloud run services add-iam-policy-binding interview-ms3-preview \
  --project=ac215-aaron --region=us-east1 \
  --member=serviceAccount:interview-ms3-preview@ac215-aaron.iam.gserviceaccount.com \
  --role=roles/run.invoker --condition=None
```

With those prerequisites satisfied, a deployment operator with the existing service
deployment and service-account-use permissions can rerun the command below from
this component directory. Use reviewed immutable image digests; tags, other
projects and other repository names are rejected before any CLI call.

```bash
export INTERVIEW_IMAGE='us-east1-docker.pkg.dev/ac215-aaron/accelerator/interview-ms3-preview@sha256:517378185454a934c681dabcc761bd52c391e3f49fb085b473f32b3af0ea6cc3'
export API_IMAGE='us-east1-docker.pkg.dev/ac215-aaron/accelerator/api-ms3-preview@sha256:26bd2d53bcab0ab1f22498478617f1276f38bd2680e3f70fe746113beb4e1d16'
bash scripts/deploy_private_preview.sh
```

The script reads project policy and both existing preview services before its
first deployment, refusing public principals, an explicitly disabled Invoker IAM
check or unreadable access metadata. It neither removes public bindings nor
repairs IAM itself. Each deployment explicitly keeps the Invoker IAM check
enabled, attaches the preview identity and Cloud SQL instance, and pins secret
version 1. Both use one CPU, maximum one instance per revision, minimum zero and concurrency
two; the backend has 2 GiB/900 seconds and the API 1 GiB/360 seconds. Original
image startup commands remain intact.

The backend is fixed to **scripted demo reasoning and real frozen-corpus
embeddings**, with Hugging Face offline mode. The script performs no interview
actions or model calls. It requires backend `Ready=True` and reads the actual
`status.url`; only then does it deploy the API with that URL as both the upstream
endpoint and explicit IAM audience. It does not infer an audience from a resource
name or allocated URL. It checks readiness and private service policy again after
each deployment. Any failure stops; saved resources remain available for diagnosis
and an explicit rerun after correction.

These policy reads are point-in-time checks, not a complete inherited-organization
permission audit or an authentication smoke test. After deployment, still perform
the anonymous/authorized access checks and explicit synthetic lifecycle verifier
listed above. Neither a successful deploy nor the local fake-CLI guard tests
establishes end-to-end Cloud Run readiness.

## Tests

### Isolated HTTP, PostgreSQL and frozen-RAG verification

`compose.verification.yaml` runs three separate containers with a project-specific
PostgreSQL volume. It does not include or modify the team's root Compose file,
training pipeline, existing database or public API deployment. The interview uses
**scripted reasoning with real pinned MiniLM embeddings** and the verified
`ms2-local-v2` corpus. This checks HTTP/storage/RAG wiring, not live Gemini behavior
or interview judgment quality. No LLM calls or source collection run in this stack.

Before starting, provide:

- Docker with the Compose v2 plugin and the two built images:
  `yicheng-api-ms3:preview` (including a trusted trained **form** model and the
  gateway modules) and `yicheng-interview-ms3:47b2dc7` (PostgreSQL and embeddings
  extras). Override with `MS3_API_IMAGE` and `MS3_INTERVIEW_IMAGE` if needed.
  Loading a ranking model deserializes an artifact; use only your trusted build.
- An absolute `MS3_FROZEN_DATA_DIR` containing
  `releases/ms2-local-v2.json` and its matching
  `runtime/corpus-releases/ms2-local-v2/` snapshot tree. Preserve the frozen bytes
  and layout, with regular files rather than symlinks. These external artifacts
  are not included in a Git clone. The whole directory mounts read-only.
- A new hexadecimal `MS3_POSTGRES_PASSWORD`, used only for this isolated stack.
  There is no default password. Hex avoids URL-encoding ambiguities in the two
  driver connection strings. Keep it unchanged when reusing this database volume.
- The pinned MiniLM weights, either already in the stack's named cache volume or
  downloadable on first startup. Only embedding weights may download; the corpus
  is replayed locally. The separate cache volume survives container restarts.
- A synthetic application JSON matching `ApplicationIn`, and a host Python
  environment with `httpx` for `scripts/verify_interview_bridge.py`.

From the team repository root, use a distinct project name and fresh evidence
directories. Set the paths below to the actual local assets; do not print the
expanded Compose configuration because it contains the database password.

```bash
export MS3_POSTGRES_PASSWORD="$(openssl rand -hex 32)"
export MS3_FROZEN_DATA_DIR=/absolute/path/to/frozen-data
export SYNTHETIC_APPLICATION_FILE=/absolute/path/to/synthetic-application.json
export MS3_VERIFY_EVIDENCE_DIR=/absolute/path/to/new-verification-evidence

docker compose -p yicheng-ms3-20261109 \
  -f src/api-service/compose.verification.yaml config --quiet
docker compose -p yicheng-ms3-20261109 \
  -f src/api-service/compose.verification.yaml up -d --wait --wait-timeout 600
python src/api-service/scripts/verify_interview_bridge.py \
  --api-url http://127.0.0.1:18080 --execute --expected-mode demo \
  --application-file "$SYNTHETIC_APPLICATION_FILE" \
  --output-dir "$MS3_VERIFY_EVIDENCE_DIR/lifecycle"

# Restart application processes while preserving the database and cache volumes.
docker compose -p yicheng-ms3-20261109 \
  -f src/api-service/compose.verification.yaml restart interviewer api
docker compose -p yicheng-ms3-20261109 \
  -f src/api-service/compose.verification.yaml up -d --wait --wait-timeout 600
python src/api-service/scripts/verify_interview_bridge.py \
  --api-url http://127.0.0.1:18080 \
  --verify-saved "$MS3_VERIFY_EVIDENCE_DIR/lifecycle/verification.json" \
  --output-dir "$MS3_VERIFY_EVIDENCE_DIR/after-restart"

# Independently validate the team's unchanged shared Compose without starting it.
docker compose -f docker-compose.yml config --quiet
```

The first verifier explicitly creates synthetic records, runs preparation, one
answer and finish, and checks idempotency, pre/post evaluations and report reads.
The second performs **GET only**, requiring the saved application, interview and
report to match the pre-restart evidence. Each output directory must be new;
failed evidence is retained. Check both resulting `verification.json` files.
The interviewer health endpoint at `http://127.0.0.1:18081/api/health` reports the
actual embedding backend, PostgreSQL storage and frozen release identity; inspect
these before claiming real RAG was tested. A lifecycle pass alone does not grade
retrieval relevance or model judgment.

Only loopback ports 18080 (API) and 18081 (interviewer) are exposed; PostgreSQL has
no host port. `INTERVIEW_AUTH_MODE=none` is intentional for this isolated local
network, not a cloud access-control setting. CPU thread pools are limited to two.
Stop this stack with the same project/file arguments and `down`; omit `--volumes`
to retain its database and cache. Never point this verification file at a live
database or combine it with the shared root Compose configuration.

### Credential-free unit and integration tests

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

`tests/test_interview_auth.py` injects token providers and HTTP transports. It checks
audience separation, no credentials in local mode/health, bounded credential
transport, safe token failures, and no redirect/retry leakage. No test obtains a
real token or makes a Google API request.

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
