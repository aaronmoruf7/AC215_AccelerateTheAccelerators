# MS4 application-to-interviewer handoff

The application API owns application and interview-link identities. The interview
service owns saved sessions, questions, graph, evidence and evaluations. The
application frontend consumes the interview service's reviewer projection
through this API. It does not reach the interview service itself.

## Configuration

One address, used for backend HTTP requests only:

```sh
INTERVIEW_SERVICE_URL=http://app:8000
```

The browser never receives this address, and there is no second origin for it to
visit. `frontend-app` serves the pages and proxies `/api/` to this service and
`/interview-api/` to the interview service, so a single origin answers
everything and neither backend needs CORS. See `docs/application-design.md`
section 4.

## IDs and lifecycle contract

| API route | Request | Result / effect |
| --- | --- | --- |
| `POST /interviews` | `application_id`, optional `profile_id` | Reuse or reserve an application-owned link; returns `id`, `session_id` and the saved session. No inference. |
| `GET /interviews/{id}` | Application-owned interview ID | Read the current saved session and reservation state. No inference. |
| `POST /interviews/{id}/prepare` | `expected_revision` | Explicit preparation using the selected runtime. |
| `POST /interviews/{id}/start` | `expected_revision` | Release the prepared opening question. |
| `POST /interviews/{id}/answers` | `expected_revision`, `client_message_id`, exact `answer`, optional `skip` | Save answer before inference. A transport retry reuses the same exact payload and ID. |
| `POST /interviews/{id}/retry` | `expected_revision` | Resume a saved interrupted step; budgets remain pinned. |
| `POST /interviews/{id}/finish` | `expected_revision` | Explicitly finish and preserve evaluation/report. |
| `GET /interviews/{id}/reviewer` | Application-owned interview ID | Read versioned compact reviewer view before, during or after the interview. Provisional until finished. |
| `GET /interviews/{id}/report` | Application-owned interview ID | Read the complete finished report and pre/post evaluations. |

An application API `id` is not an upstream `session_id`. The front end uses the
former for every request it makes; the latter is the interview service's own
identifier and stays on the server side.

```json
{
  "id": "<application-owned interview ID>",
  "application_id": "<application ID>",
  "session_id": "<interview-service session ID>"
}
```

This is an abbreviated shape, not a captured production response. Reserving a
session does not prepare it automatically: `/prepare` is an explicit call.

## Context and provenance

The six written answers retain their original text in the existing labeled
application body. New reservations additionally pass:

- `sector`: the literal `info_sector` value, without inference.
- `team_context`: the venture name, additional-founder count and prior-calendar-year
  full-time/part-time employee counts, when present. The string explicitly labels
  them founder-reported and unverified. Zero is preserved; missing values are omitted.
- `stage`: empty, because this schema has no separately collected stage. The
  founder's written progress answer is available; employee count does not imply stage.

Ranking score, demographic/education fields and unrelated financial fields do
not enter this context adapter. Invalid or oversized context is rejected without
silent truncation. Existing reservations replay their saved payload exactly;
the addition does not retrofit context into old interviews or break idempotency.

## Reviewer response and compatibility

The wrapper returns `id`, `application_id`, `session_id`, `revision` and `reviewer`.
The nested object has `schema_version: "1.0.0"`, `summary`, `targets`, `criteria`,
`evidence`, `activity`, `evaluation_status`, `input_materials` and `limits`.
Summary interpretations link exact evidence; target evidence resolution,
business finding, attention and actual asked/answered/assessed activity remain
separate. Unsupported historical conclusions are withheld in this display and
retained as recorded history. This GET makes no provider or retrieval call.

The reviewer route is additive; the existing finished report contract remains
unchanged. The gateway validates identity, revision and schema.
Deploy the interview service exposing `/reviewer` before using that new facade;
an older backend fails visibly rather than fabricating a review.

## Verification and team integration

`tests/test_interview_context.py` checks the context allowlist.
`tests/test_interviews.py` checks route shape and saved-reservation compatibility.
`tests/test_interview_end_to_end.py` runs both real FastAPI applications through
an in-process HTTP transport, including reserved and finished reviewer reads,
exact answers, response loss and no inference during GET. It uses a synthetic
test ranker and scripted interview provider; it does not test ranking quality.

The independent browser/container tests and measured coverage are in the
[MS4 verification record](../../interview-service/docs/ms4-verification.md).
The API's dev dependency installs the sibling interview package for these tests;
production `uv sync --frozen --no-dev` still uses the HTTP boundary only.

The reviewer projection is read through `GET /interviews/{id}/reviewer`, like
every other interview call, so the front end has one backend to talk to and the
ranking model's behaviour is untouched.
