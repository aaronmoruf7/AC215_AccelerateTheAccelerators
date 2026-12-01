# MS4 interviewer: grader guide

This is Yicheng's independently runnable interview component. The application
system collects and ranks applications; the interviewer investigates the
application, records evidence, and presents a qualitative evaluation. Either
component can be developed and tested without the other's frontend.

The interviewer does not make admissions decisions or train Gemini. Model
inference, retrieval, accepted evidence and the human review interface are
separate layers.

For the requirement-to-contribution matrix and a suggested presentation, see
[Yicheng's MS4 briefing](ms4-yicheng-briefing.md).

## Start here

From a checkout of this branch, with Docker and Compose installed:

```sh
cd src/interview-service
make ms4-demo
```

Open **http://localhost:8002**. The same service serves the interface, API and
interactive API documentation at **http://localhost:8002/docs**. The command
builds its container, indexes the tracked project-authored cards, and keeps
SQLite state in a named volume. It needs no GCP account, model API key, licensed
ranking dataset, separately supplied corpus snapshot, or running application
frontend. Building the image initially needs access to the package registries.

This path is explicitly **scripted reasoning with hash retrieval**. It verifies
the application workflow and is not a demonstration of Gemini or semantic RAG
quality. `make ms4-stop` stops the service and retains saved sessions. Set
`MS4_PORT` if another process uses port 8002.

For development without Docker, use the component's frozen Python environment:
`uv sync --frozen`, then `make demo PORT=8002`.

## Five-minute walkthrough

Use a synthetic example from the setup form, or paste:

> We build quotation software for small CNC machine shops. Our prototype imports
> RFQ spreadsheets and matches past jobs for human review. It does not read CAD
> or set final prices. Two shops piloted it; neither has received a price offer
> and there are no paid contracts. Deployment fell from six weeks with two staff
> to two weeks with six staff. We have not measured total labor hours or separated
> staffing, reuse and scope effects. Our accelerator milestone is not yet defined.

1. Select **Generic accelerator demo**, prepare, inspect the materials-only
   evaluation, and start the interview. Preparation does not start the clock.
2. Answer the actual question. A valid unknown answer is: “We have not agreed
   that yet. We need to check our records.” Do not treat this fixture as a real
   company or a model-quality benchmark.
3. Refresh. The same session and saved answer should remain. An answer draft is
   tied to its question; a retry cannot become an answer to a later question.
4. Open **Reviewer**. Read the saved interpretations, concerns and information
   gaps, then expand the exact evidence. Asking a question, recording an answer
   and assessing its evidence are shown separately.
5. Open the evidence graph and a saved revision. The graph, strategy and changes
   describe that saved state. Reading them makes no inference call.
6. Finish. Inspect the post-interview evaluation and comparison with the frozen
   pre-interview assessment. An unresolved issue must stay unresolved even if
   the interview has moved on. Download the report/trace for inspection.

## How this addresses MS4

This mapping follows the course's [Milestone 4 requirements](https://harvard-iacs.github.io/2026-AC215/milestone4/).
The full team submission still needs to include the application/ranking side and
its CI evidence; this guide scopes the independently runnable interview side.

| Requirement | Component implementation and evidence to inspect |
| --- | --- |
| Application design | [Design and sequence](../src/interview-service/docs/ms4-design.md), existing graph/evaluation architecture, and the interface above |
| API-connected frontend | The original interviewer UI uses the component API through the full preparation, answer, recovery and report lifecycle |
| Containerized local application | `Dockerfile.ms4`, `compose.ms4.yaml`, and `make ms4-demo`; independent of the ranking pipeline |
| CI build, lint and tests | `.github/workflows/interviewer.yml`; component paths trigger an independent workflow, also callable by the team workflow |
| Unit, integration and system tests | [Test instructions and scope](../src/interview-service/docs/ms4-testing.md); credential-free Python tests, browser state tests and real-server browser flows |
| Backend coverage | CI runs coverage with a 50% failure threshold and publishes reports; the threshold is not a claim about model quality |
| Test documentation and running evidence | The testing guide, [verification record](../src/interview-service/docs/ms4-verification.md), and saved screenshots from the checked version |

The workflow validates this component and its application API adapter. It does
not replace the teammate-owned repository-wide CI work in issue #24. A green
local run is also not proof that GitHub Actions has run; the verification record
distinguishes those outcomes.

The reviewer/context work follows the team's
[interviewer flow issue #25](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/issues/25).
Repository-wide CI remains tracked in
[issue #24](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/issues/24).
At the inspected Aaron frontend/design snapshot `9fee97f`, none of its changed
files overlapped this component update. Recheck against the current team branch
before merging; this observation does not claim a future conflict-free merge.

## Independent modules and the handoff

The application UI can create an interview through the existing application API
and send the returned browser link. It can read the compact reviewer endpoint
afterwards. It does not need to reimplement the interview screen or graph.

For that optional connection, configure the application API with:

```sh
INTERVIEW_SERVICE_URL=http://localhost:8002
INTERVIEW_UI_BASE_URL=http://localhost:8002
```

These are different settings: the first is the server-to-server address, while
the second must be an address reachable by the user's browser. Container
service names and private Cloud Run backend URLs must not be used as browser
links. Omit `INTERVIEW_UI_BASE_URL` when no browser destination is configured;
the API returns `ui_links: null` rather than guessing.
The UI currently requires its own origin/root, such as a dedicated local port
or hostname. A subpath such as `/interviewer/` is rejected because its assets
and API use root-relative paths; no untested proxy-prefix support is implied.

See the [adapter contract](../src/api-service/docs/ms4-interview-handoff.md) for
request/response examples, provenance, compatibility and the two identity types.
Existing application and interview IDs are reused. Creating a handoff does not
prepare another interview, change a budget or make a model call.

## Live Gemini and honest demonstration boundaries

The separate live mode uses Vertex Gemini, the pinned semantic embedding model
and a provisioned frozen corpus. It needs local ADC access to `ac215-aaron` and
the relevant dependencies/assets. Credentials remain outside the repository.
The existing [live walkthrough](../src/interview-service/docs/live-walkthrough.md)
documents one explicit paid step at a time with immutable checkpoints.

Live preparation can take several minutes because it includes evidence
assessment, consequential review, research and bounded repair. A timeout does
not prove the work failed or never started. Check the saved state and use an
explicit recovery action; do not create a replacement session to hide a failure.

The verification record names which version, mode and steps actually ran. A
scripted browser test establishes UI and API behavior. A completed Gemini
request establishes provider completion. Neither by itself proves that a
business interpretation is correct.

The follow-up MS4 run completed the live lifecycle: preparation with one semantic
RAG lookup and one online research action, two founder answers accepted into the
graph, subsequent strategy/questions, and an explicit Finish with final evaluation.
Session `session_96a0fd96a7a54480` finished at revision 127 with **two assessed
answers and three released questions**; the third question was left unanswered
when the demonstration ended. The run made 33 recorded model calls: 30 succeeded
and three returned HTTP 429. Three explicit saved-stage retries continued the
same session; those failed calls and earlier checkpoints remain in its history.
Finish and the final read-only views made no additional model call.

This is a **functional live pass with recovery**, not an uninterrupted run or a
judgment-quality benchmark. Exact synthetic answers were submitted through the
checkpoint walkthrough using the same controller as the API; HTTP endpoints and
the live UI were inspected read-only afterwards. The [completed-run record](../src/interview-service/docs/ms4-verification.md#completed-live-interview-after-review-repair)
identifies the source/runtime and checkpoints. The live run used source
`f715b28`, runtime `1.1.6` and context `consequential_evidence_v8`; subsequent
checkpoint `2c84f40` added tests/documentation. Current local regression results
are 854 component tests, 101 API tests and 14 Node tests passing. Earlier
container/browser and remote CI results retain their original version labels;
they are not new runs on the repair commit.

The original run remains useful historical evidence: its first answer exhausted
review repair, and Finish at revision 111 correctly retained it as unassessed.
See that [failed-run record](../src/interview-service/docs/ms4-verification.md#new-live-gemini-run-preparation-passed-answer-review-blocked).
The repair exposes the actual per-obligation response rules and retains valid
checks only for an unchanged proposal, while preserving objections, budgets and
the full acceptance gate.

Human inspection still found judgment defects in the completed run. The alleged
existing decision-library capability was corrected after the founder clarified
the evidence boundary. However, a stale NLP-implementation clause survived in a
criterion concern, and one gap description incorrectly said no decision rules
exist where the answer only said they could not be substantiated. Show these as
remaining limitations; completed execution does not certify every interpretation.

## Scope retained for later milestones

This is a localhost demonstration with synthetic applications. Session IDs and
separate founder/reviewer views are not authentication. Production account
authorization, full cloud rollout and independent judgment evaluation remain
separate work. No new fine-tuning or ranking-model change is part of this MS4
interviewer update.
