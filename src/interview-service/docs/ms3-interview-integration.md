# MS3 application-to-interview integration

Implemented locally on 9 November 2026 for MS3 steps 11b and 16. The application
API owns application records and the interview link; this component owns the
interview state, reasoning, retrieval, graph and qualitative evaluation. The
connection is HTTP, so neither container imports the other's implementation.

```mermaid
flowchart LR
    A[Application: six written answers] --> B[Application API]
    B --> C[(Durable application-interview link)]
    B -->|reserve once, then explicit actions| D[Interview API]
    D --> E[(Session revisions and evidence graph)]
    D --> F[Scripted demo or pinned Gemini runtime]
    F --> G[Frozen RAG corpus / optional live research]
    E -->|read saved state and report| B
```

The ranking score and structured model features stay out of the interview input.
All six written answers are forwarded verbatim with field labels. No truncation,
paraphrasing or synthetic favorable answers are introduced by the bridge. A
combined proposal longer than 30,000 characters is rejected explicitly, leaving
the application intact.

## Application API contract

These routes are in `src/api-service/interview_routes.py` in the team repository;
the transport is isolated in `interview_gateway.py`. OpenAPI is at `/openapi.json`
and the interactive API explorer is at `/docs` on the application API port.

| Route | Purpose and body |
| --- | --- |
| `POST /interviews` | `{"application_id":"…"}`; optional `profile_id`. Save a link and reserve a session, without inference. |
| `GET /interviews/{id}` | Read the link and latest saved interview; never starts or retries work. |
| `POST /interviews/{id}/prepare` | `{"expected_revision":0}`; explicitly start proposal analysis and first-question preparation. |
| `POST /interviews/{id}/start` | `{"expected_revision":N}`; release the prepared question and start the interview clock. |
| `POST /interviews/{id}/answers` | `{"expected_revision":N,"client_message_id":"unique-answer-id","answer":"exact founder words"}`; optional `skip:true`. |
| `POST /interviews/{id}/retry` | `{"expected_revision":N}`; explicitly resume a failed/interrupted saved step. |
| `POST /interviews/{id}/finish` | `{"expected_revision":N}`; finish and save the qualitative report. |
| `GET /interviews/{id}/report` | Read the saved report and pre/post evaluations; returns 409 until finished. |

`id` is the application's stable interview UUID. `session_id` is the upstream
interviewer identifier; they are deliberately separate. Normal responses include
`application_id`, `profile_id`, `reservation_status`, and `session`. The latter
contains the saved graph, transcript, question, status and revision. Use the
returned `session.revision` for the next mutation, not an increment guessed by
the client. `session.status == "error"` can appear in an HTTP 200 response when
the engine saved a provider failure; inspect status as well as HTTP success.

The default `generic_accelerator_demo` profile has a 20-minute target and a
12-question cap. Preparation does not start the clock. The alternative
`yc_public_guidance` profile retains its existing ten-minute target. This is a
text interview with a server clock, not a background timer that automatically
terminates a waiting HTTP connection at exactly 20 minutes.

One application currently has one interview. Repeating the same create request
returns its existing link (200 versus 201 for the first creation); changing its
profile returns 409. `INTERVIEW_ALLOWED_PROFILE_IDS` can explicitly enable new
profile IDs after they are installed on the interview service. Unsupported IDs
are rejected before creating a link.

## Recovery and persistence

The application API commits `application_interviews` before calling the interview
service. It stores the immutable reservation payload and key `application:<id>`.
The interviewer derives a deterministic session identity from that key and
checks the exact payload digest. Database uniqueness resolves concurrent creates;
a reused key with changed input conflicts. Replays preserve the original runtime,
profile, prompts and budgets, even after a process restart.

If reservation times out, the application API still returns the saved link with
`reservation_status: "pending"` and a sanitized `reservation_error`. Repeat
`POST /interviews` with the same application/profile to recover it. GET does not
perform this recovery. It is possible for the upstream reservation to have
succeeded despite a lost HTTP response; the next POST recovers that same session.

Preparation saves an intent before inference. It is synchronous and can exceed
the gateway's 300-second read timeout in live mode. After a timeout, read the saved
state; an ongoing server operation may still finish. Use `/retry` only as an
explicit recovery action. The gateway never automatically repeats a mutation,
switches provider or resets a budget. A failed preparation is not a reason to
create a replacement session. Existing session locks serialize concurrent actions.

Answers use the existing `client_message_id` contract. Retrying an uncertain
answer submission must reuse its original ID **and exact text**; a fresh answer
needs a fresh ID. Reusing an ID with changed content or submitting a new answer
against a stale revision returns 409. Founder text is saved before inference.

The new database table is additive; `create_all` creates it on startup. Existing
application and interview tables are preserved. SQLite is used in isolated local
tests. The isolated VM test also passed the real HTTP lifecycle against PostgreSQL
17.6/pgvector 0.8.0, then confirmed unchanged records after restarting both application
services. Private Cloud Run lifecycle verification remains a separate check; see
the [current cloud record](ms3-cloud-verification.md).

## Local demo and verification

Start the interview service on its own port in a terminal:

```sh
cd src/interview-service
make demo PORT=8002
```

In another terminal, start the application API using the team's real trained
`form` model. A missing model keeps application submission unavailable; this path
does not silently invent a ranking model.

```sh
cd src/api-service
uv sync --frozen --group dev
INTERVIEW_SERVICE_URL=http://127.0.0.1:8002 \
  MODEL_DIR=../../data/models MODEL_VARIANT=form \
  uv run --frozen uvicorn api:app --host 127.0.0.1 --port 8080
```

Open `http://127.0.0.1:8080/docs`. Submit a synthetic `/applications` request using
the documented schema, then copy its ID into `/interviews`. Prepare, read the
pre-interview evaluation, start, answer the actual returned question, and finish.
Show the final report and both evaluations. Inspect the graph and replay in the
interview UI at `http://127.0.0.1:8002/?session=<session_id>`; its read-only views
use the same persisted state. The application interview endpoint also exposes
the raw graph in `session`. The team's founder/reviewer frontend is a separate
integration step; these backend routes do not implement invitation emails or
reviewer admission decisions.

For automated verification without a trained model, credentials or network:

```sh
cd src/api-service
uv sync --frozen --group dev
uv pip install -e ../interview-service
uv run --no-sync pytest tests/ -q
```

The optional cross-service module skips if `interviewer` is not installed. With
both components installed it runs both actual FastAPI routers and isolated
database stores through an injected HTTP transport. It checks the complete
application → reserve → prepare → start → answer → finish → report flow, exact
text preservation, revision conflicts, response loss after commit, reconnection,
and model-free GET/report reads. The ranking stand-in, scripted interviewer and
hash vectors make this a contract/recovery check, not a real-model quality score.

The separate [RAG evaluation](ms3-rag-evaluation.md) uses real cached MiniLM
embeddings and a verified frozen corpus. Its tracked report records a real query,
retrieved passages, relevance labels, metrics and limitations.

## Container and deployment handoff

The application Dockerfile installs locked runtime dependencies (including
HTTPX), copies the gateway modules, and defaults `INTERVIEW_SERVICE_URL` to
`http://app:8000`, matching the existing included interview Compose service.
For a bare Python process the default is `http://localhost:8002`; set it
explicitly when ports differ. The shared root Compose file has not been changed.
The component Compose Gemini default now matches the preserved runtime's
`gemini-3.5-flash`; already-saved sessions keep their own pinned model metadata.
Frozen installation follows the [uv Docker guidance](https://docs.astral.sh/uv/guides/integration/docker/).

Cloud Run needs the actual reachable interview-service URL, persistent database
and corpus provisioning, appropriate request timeouts, and the team's access
control/service identity configuration. The gateway supports explicit Cloud Run IAM mode and a receiving-service audience.
The Owner has granted the preview's Cloud SQL and secret-access permissions. Both
private previews are Ready: anonymous health requests returned 403, authorized
health requests returned 200, and anonymous application submission returned 403.
The API service identity still needs its scoped backend invoker grant before the
cloud lifecycle can be verified. The first cloud attempt saved the synthetic
application but left its reservation pending; an explicit same-application retry
retained the link and reported `interview_identity_rejected`. See
[cloud verification and owner handoff](ms3-cloud-verification.md). The current
API exposes reviewer state and has no founder/reviewer authorization layer; use
synthetic examples in this local demonstration. Deployment/access validation
belongs with the team's infrastructure work.

The first local checkpoint did not claim a cloud build or paid Gemini pass.
The subsequent [container, cloud and live verification record](ms3-cloud-verification.md)
tracks the actual follow-up runs and remaining blockers. The October full-loop 429/504 failures and
remaining judgment limitations are retained in [verification.md](verification.md).
