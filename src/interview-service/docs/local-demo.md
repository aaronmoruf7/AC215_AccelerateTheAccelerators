# Local Milestone 2 demo and team handoff

This stage combines a frozen public corpus, real local semantic retrieval,
scripted interviews, saved graph changes and selection strategies, timeline
replay, contrasting-answer branches, and qualitative pre/post assessments.
The local demo commands below make no paid LLM calls.
Separate live Gemini execution is verified, with semantic limits documented in
[verification](verification.md). These local commands do not establish Gemini inference,
Docker execution, VM setup, or a Git operation.
The teammate owns course-repository setup and the container/VM execution.

For the opt-in live research → graph refinement → interview → answer-review loop,
use the [Gemini investigation guide](investigation.md). Its saved research,
strategy and review events appear in the same graph/replay interface. Each paid
stage is checkpointed; use untimed mode while demonstrating the full preparation
cycle. The scripted commands below remain useful for repeatable presentations
when cloud requests are slow or unavailable.

## Reproduce the local pipeline

Install Python 3.10–3.13 and uv, then `uv sync --frozen --extra embeddings`.
The first semantic run needs network access to download the pinned MiniLM
weights. With those weights cached, `HF_HUB_OFFLINE=1` prevents model downloads.
Public-source collection is a separate, explicit operation.

A fresh clone includes the tracked source inventory at
`resources/corpus/sources.yaml` and authored cards at
`resources/corpus/cards/operational.yaml`. After dependency setup, `make demo`
runs the scripted hash-vector/card demonstration without an inventory/card
handoff. The current-collection container path also builds from those tracked
inputs, then downloads originals and embedding weights as needed. Neither path
requires the old frozen snapshot merely to build or start the basic demo.

The default local release is `data/releases/ms2-local-v2.json`: 20 original
documents, 6 labeled team-authored cards, and 199 selected chunks. Its matching
snapshot is `data/runtime/corpus-releases/ms2-local-v2/`. The earlier v1 release
remains available for historical replay. Verify and run:

```sh
make verify-release
make local-stage
make demo-pinned
```

`make local-stage` is the one-command local pipeline after setup and snapshot
availability. It verifies all release files and settings, rebuilds a scoped
SQLite vector index, runs query-to-context checks, executes the original
synthetic interview traces through Finish, and creates four contrasting-answer
branches with their next questions still available for inspection. All use the
same replayed retrieval service and pinned model. Under the default
`evidence/local-stage-v2/` output directory it writes:

| Output | What it contains |
|---|---|
| `summary.json` | Release/model identity, explicit checks, overall `passed`, zero live LLM calls and zero source fetches. |
| `rag.json` | Complete query-to-context examples, scopes, original passages and provenance. |
| `corpus-checks.json` | Broad real-embedding development checks and actual ranked passages; omitted in explicit hash-only mode. |
| `interviews/run_summary.json` and adjacent session/graph JSON | The original synthetic scenarios, completed interviews, and pre/during/post graphs. |
| `contrast.json` | Shared baseline, four answer branches, actual next questions, session IDs, revisions and comparison checks. |
| `evolution/{positive,adverse,ambiguous,correction}-{before,after}.json` | Eight exact saved evolution views, each containing graph, changes, strategy and timeline. |

The ten broad corpus checks search without expected-source prefilters and
inspect original passages; they are transparent development checks, not a
held-out benchmark. Existing evidence directories are never overwritten; use
`make local-stage DEMO_OUT=evidence/local-stage-v2-run2`
for a fresh run. The UI is a separate foreground server on port 8000.

Start a new interview after changing the release. An existing interview retains
its saved retrieval version and cannot silently query the new corpus. Historical
graphs and assessments remain readable. To continue an old interview's public
retrieval, run the app with that interview's matching release.

A source-only export includes the durable inventory/cards but intentionally
omits downloaded documents and model weights. To run the semantic frozen-release
pipeline in a new checkout, choose either:

- Restore the reviewed matching snapshot subtree with its manifest, preserving
  their paths, to replay the same release. Verify before starting the app.
- Run `make collect`, then `make freeze-release RELEASE_ID=team-ms2-v1`, then
  `make local-stage RELEASE_ID=team-ms2-v1`. Fetching today's web content creates
  a new release; it must not be presented as the old release.

For a separate writable data directory, use the Python CLI's `--data-dir` and
explicit `--release` paths. Start the app with `INTERVIEWER_DATA_DIR` and
`CORPUS_RELEASE_MANIFEST`. A manifest alone identifies old bytes but cannot
recreate them. Full snapshots remain outside Git and source ZIPs by default.
Default-root inventory/card resolution prefers `resources/corpus/`; existing
inputs in a configured external data directory and explicit input paths remain
supported. Legacy default `data/sources.yaml`/`data/cards/` are fallbacks when
canonical resources are absent. See [the exact precedence](integration.md#keep-assets-and-generated-data-separate).

The credential-free fallback `make demo` uses hash vectors and must be labeled
as a wiring demonstration. `scripts/local_demo.py --demo` likewise does not
count as semantic retrieval verification. The semantic path never silently
falls back to hash vectors.

## Recover preparation or an interrupted answer

Preparation and answer processing show the latest saved stage, such as checking
evidence, reviewing a proposed update, searching public sources or preparing a
question. The browser reads saved progress while its request is pending. This
does not launch another model call. Stage names describe work in progress, not
accepted findings, and the process can revisit a stage during a bounded repair.

An in-flight request has a neutral progress notice. A recorded failure has a red
error notice. After reopening a processing session, the UI labels its last saved
stage and offers recovery without claiming the original worker has stopped.
Polling is read-only; it never automatically retries a saved step.

The browser first saves the application with
`POST /api/sessions?defer_prepare=true`. The server returns its generated session
ID and revision `0` with status `preparing`, before calling a reasoning model.
The browser stores that ID in the URL/local storage, then prepares the saved
session through `POST /api/sessions/{id}/retry`. Default API creation without
`defer_prepare=true` still performs preparation synchronously.

If preparation or answer processing is interrupted, reopen the saved session
and use **Continue saved step**. For a recorded error, use **Retry this step**.
The same retry route resumes the saved recovery stage; it does not create a new
interview. A host client should GET the session first and submit its current
`expected_revision`. The explicit Start action still begins the interview
clock. This flow saves a recoverable reference before a slow model request; it
does not add a background worker or automatically repair failed proposals.

In a trace, a successful provider response and an accepted proposal are
different facts. `model_calls[].status` records provider completion;
`proposal_status` records `pending_validation`, `accepted`, or `rejected`.
A stopped step leaves a visible error and bounded safe `validation_feedback` for
the next explicit retry. Rejected proposals remain recorded; the investigation
engine may attempt bounded repairs within an explicitly requested step. Browser
progress reads neither launch those repairs nor reset their limits. A live retry
can incur another model call.

The isolated UI regression suite uses synthetic responses in a separate browser:
with Node, Playwright and Chromium installed, run
`node tests/ui_progress_browser.cjs`. Optional `PLAYWRIGHT_MODULE` and
`CHROME_PATH` select existing local installations; `UI_PROGRESS_OUTPUT_DIR`
selects a new evidence directory. The harness does not connect to the running
app or call a provider. It checks progress, recovery, actual errors and responses
arriving out of order while preserving answer drafts.

## Compare answers from one starting point

With `make demo-pinned` running, open the setup panel and choose **Compare answer
branches**. The launcher supplies its own synthetic industrial-software
application; it does not submit the user's application or draft. One prepared
state and opening are copied into separate session histories, retaining the
same evidence, hypothesis and target IDs with distinct session owners. Private
fixture materials are indexed separately for each branch. The branches use an
untimed clock and the same profile and turn budget.

| Branch | Answer difference | Actual scripted investigation change |
|---|---|---|
| Concrete reuse and measured effort | A reused connector and comparable logged hours | The target becomes addressed and closed for now; the next question investigates another target. |
| Explicit bespoke work | No components transferred between customers | The target also becomes addressed and closed for now, while the reuse condition is challenged; the interview moves on. |
| Calendar and staffing only | Shorter elapsed weeks with more staff | The target remains partial and active; the next question requests a concrete reused component and logged effort. |
| Later correction | Positive answer first, then a correction that the connector was rebuilt | A new claim supersedes the earlier report without deleting it; the closed target reopens and a question asks what changed. |

This contrast separates **answer adequacy** from **favorable evidence**. Both
positive and adverse concrete answers can resolve an information need. The
correction branch contains two answers: its exported `before_revision` is after
the positive answer, while `baseline_revision` still identifies the common
opening. Each branch link opens its saved session and graph in a new tab; choose
**Play replay** to watch its history. The comparison can also be downloaded.

For a standalone artifact using real local MiniLM retrieval:

```sh
make contrast-demo
# Default output: evidence/contrast-demo-ms2-local-v2.json

# A second run with a new output filename:
SENTENCE_TRANSFORMERS_HOME=data/cache/embeddings HF_HOME=data/cache/huggingface \
  uv run --frozen --extra embeddings python scripts/contrast_demo.py \
  --release data/releases/ms2-local-v2.json \
  --output evidence/contrast-demo-run2.json
```

`RELEASE_ID` or `RELEASE` can select another matching release for the Make
target. The script refuses an existing output unless `--overwrite` is explicit;
`--demo` explicitly chooses hash embeddings for a wiring-only run. These
commands invoke the scripted reasoning provider even with real embeddings and
never call a paid LLM. They do not collect new web sources.

The standalone comparison saves sessions in the configured database; use the
same `DATABASE_URL` in the app to inspect them there. `make local-stage` instead
creates a separate `data/runtime/local-stage-<id>.sqlite` database and exports
self-contained evidence JSON. Its sessions are not automatically loaded into
the default app database. The UI launcher creates inspectable branches directly
in the running app's database.

The launcher is optional and demo-only. The default headless app omits
`POST /api/demos/contrasting-answers`; a host can explicitly enable demo routes
or mount `create_demo_router(controller)`. A live controller rejects fixture
creation. `GET /api/sessions/{id}/evolution` remains a read-only core route and
can be mounted under the host API's prefix independently of the UI.

## Four-to-five-minute presentation

1. **Inputs and preparation.** Open `http://127.0.0.1:8000/?new=1`, choose the
   industrial sample and untimed clock, then Prepare. Show the materials-only
   evaluation. Its gaps are questions to investigate, not unfavorable findings.
2. **Graph before the interview.** Open the graph. Select a key question, inspect
   its hypotheses, conditions, information requirements, and attributed
   proposal evidence. The inspector shows exact records. External context has
   separate styling and does not prove company claims.
3. **RAG explicitly.** Expand the graph's RAG trail. Show an actual query, scope
   and profile/session filters, returned passage, original source URL, chunk ID,
   and hashes. Use `evidence/local-stage-v2/rag.json` to show the independent
   retrieval examples and release identity. Describe the flow as collection →
   normalization → chunking → embedding → scoped vector query → source context.
4. **Question and response.** Start; open “Why this question?” Submit: “We reused
   the same connector on three comparable projects. Logged engineering work
   fell from 80 hours to 20 hours. Scope was comparable; these are
   founder-reported observations.” Inspect the answer and graph. A characterized
   answer can close a question while verification remains outstanding. In the
   graph, expand **What changed** for exact before/after fields and inspect
   **Recorded interview strategy** for the actual next question, information
   needs, recorded rationale and ordered alternatives.
5. **Correction and history.** Submit: “Correction: the supposedly reused
   connector was rebuilt for each customer; the original reuse claim was
   wrong.” Open the graph again. The original claim remains visible as
   superseded. Choose the earlier revision to recover what was known then.
   The targeted question reopens in the scripted example. Use previous/next or
   **Play replay** to step through saved milestones. Enable **Include processing
   stages** to distinguish receipt of an answer, its accepted update, and the
   later selection of a strategy; a retained earlier question is not presented
   as a new selection.
6. **Finish and compare.** Finish, show the post-interview assessment and changes
   against the frozen pre-interview assessment, then download evaluations and
   the graph. Missing answers remain gaps. There is no numeric venture score
   or automatic admission decision.

The graph is available on demand before, during, and after the interview, from
both Interview and Reviewer. Opening it does not change state or make an LLM
request. **Follow latest saved state** refreshes it while visible; selecting a
historical milestone pins the view. Playback only reads saved states and never
generates an answer or decision. The displayed comparison names its baseline,
and a focused view compares membership within that target's graph. With a timed
interview, the clock continues; use untimed for teaching. For a shorter
presentation, use the four saved comparison branches instead of typing answers,
then return to a normal session to show Finish and the pre/post assessments.

The UI remains a scripted demo until the live provider is explicitly selected.
The scripted branch rules are designed for these fixtures; successful checks
do not establish live reasoning quality, causal benefits from retrieval, or
accurate judgments on arbitrary ventures. Real local MiniLM/SQLite retrieval
does not verify PostgreSQL/pgvector, Docker, or paid provider integration.

## Acceptance evidence and assignment mapping

| Assignment requirement | Local evidence / remaining handoff |
|---|---|
| Data collection, chunking, vector retrieval | Frozen release manifest, semantic RAG output and release-filter tests; SQLite exact cosine locally |
| Query-to-retrieved-context example | `rag.json` includes queries, filters, original passages, source IDs/URLs, chunk identity and release digest |
| Working UI and backend / wireframe | Existing app, `docs/wireframe.md`, graph changes/strategy/replay, four-branch comparison, pre/post evaluations; browser smoke is a separate check |
| Reproducible data versions per component | Release file hashes, chunk settings and embedding commit; pass the same release to ingest and app |
| End-to-end container execution / VM | Teammate runs the reviewed service topology and records actual logs/screenshots; not verified locally here |
| Refine M1 design | Modular providers, preserved provenance, conditional inquiry targets, separate qualitative evaluation and graph projections are implemented design changes; add the team's actual M1 feedback and response rather than inventing feedback |
| Live Gemini and semantic judgment | Real provider/RAG/research/review traces and read-only UI checks exist. The latest full interview has an unassessed second answer; its fresh retest stopped during preparation. A complete latest-loop pass remains outstanding. Show these as labeled replays; fixes are deferred in `docs/post-ms2-backlog.md`, with evidence in `docs/verification.md`. |
| Presentation and submission | Use this runbook and reviewed artifacts in the team's slides; team supplies final branch, commit hash, and submission |

For the teammate's container integration, record this data contract:

| Component | Inputs that must be pinned / mounted | Output |
|---|---|---|
| Ingest/replay job | Release manifest + matching snapshot, pinned model and lockfile | Release-scoped vectors in the shared database |
| App | Same release manifest/snapshot and embedding model; versioned config/prompts; provider settings | Session revisions, retrieved evidence, evaluations and graphs |
| Database | Preserve volumes; retain release ID/digest and embedding model on chunk records | Auditable index and session history |

The current default Compose collector fetches current sources; it is **not**
automatically a frozen-release replay. The teammate should explicitly set its
ingest command to `python -m interviewer.corpus_release replay --release ...
--database-url ...`, pass `CORPUS_RELEASE_MANIFEST` to the app, and mount the
matching data subtree in both containers. The app verifies/replays that release
idempotently at startup. Share an embedding cache to avoid repeated downloads.
Do not present this adaptation as tested until it runs on the team's setup.
The default image's inventory and cards come from tracked `resources/corpus/`;
no manual two-file asset copy is needed to build it. The manifest and matching
snapshot mounts above are additional inputs only for exact frozen replay.

## Gemini/GCP stage: inputs and execution

We need the course project ID linked to the intended billing credits, the team's
allowed model and location, and an operator with permission to enable/use the
Google AI service. The operator logs in locally with ADC or attaches the team's
service account on the VM; no credential files should be sent in chat or copied
into Git. We also need the agreed small test budget and the teammate's repo
layout/database endpoint when moving beyond local SQLite.

The app calls Gemini through the Google provider adapter. GCP supplies the
project, billing, identity and optional hosting; it need not host the app for
the first inference test. Retrieval can remain local for that test. Follow
[the Google setup guide](gcp.md), point `DATABASE_URL` at the prepared index, and
pin the same corpus release before running:

```sh
PYTHONPATH=src .venv/bin/python scripts/live_smoke.py \
  --release data/releases/ms2-local-v2.json \
  --output evidence/live_smoke-run1.json
```

Choose a new output filename for each attempt. The script refuses an existing
file before setup unless `--overwrite` is explicit, and never writes through an
output symlink. It invokes the selected live provider and can incur charges;
the earlier local-demo and contrast commands remain scripted.

This test must reach Prepare → Start → Answer → Finish, retrieve an original
source passage with real embeddings, and save both evaluations plus their
comparison. It exits nonzero for incomplete flow, failed model stages, wrong
provider metadata, rejected or pending proposals, or missing evidence. It also
checks complete saved history, exact graph/replay boundaries and saved
question/answer/finish explanations. Opening views captured before the answer
must remain historically consistent after Finish. Graph, evolution,
explanation and evaluation reads must preserve state, revision, history and
model-call records. Their explicit results are under `read_verification`.

Inspect `interaction` alongside the saved session: it includes the actual
opening question, target, resolution contract and reported responsiveness.
The smoke submits a fixed synthetic answer; it does not generate an answer
adapted to the live opening, and `answer_alignment` remains `not_evaluated`.
Reported responsiveness is the updater's judgment, not independent validation.
A public original in a lookup proves retrieval ran, not relevance or faithful
use. A legitimate `no_lookup` decision does not satisfy this particular smoke's
RAG exercise check.

A pass establishes integration and saved-view consistency only. The team must
still review answer alignment, groundedness, question usefulness and
qualitative judgments on a small varied set. Compare adequate favorable and
adverse answers, ambiguous evidence and corrections against the same contract;
do not expect a negative finding to mean an inadequate answer. Actual live
execution is verified with remaining semantic issues; recorded attempts and
their limits are in [verification](verification.md). Then repeat against the container
database on the teammate's VM and capture the final demo there.

## Focused questions and evidence map

For a proposal-based question list and graph without running the full interview
research/review loop, start the optional live view with `make question-map PORT=8004`
and open `http://127.0.0.1:8004/question-map`. Configure ADC and
`GOOGLE_CLOUD_PROJECT` first as described in `gcp.md`. The command explicitly
defaults to `gemini-3.5-flash`; an exported `GEMINI_MODEL` overrides that choice.

This view makes one bounded Vertex Gemini request with low thinking effort,
a 6,000-token output cap, a 120-second request timeout and no automatic retry.
It produces linked proposal quotes, provisional hypotheses and interview
questions. Exact quotes and reference integrity are checked before display.
It does not perform RAG, online research, independent evidence review, interview
updates or evaluations. General model knowledge is not treated as company proof.
The full interview retains its existing review gates and runtime snapshots.

The independently reusable service is `src/interviewer/question_map.py`.
POST `/api/question-maps` takes `application`, optional `team_context`, and an
optional `profile_name` contextual label. GET `/api/question-maps/{id}` only
reads a saved draft. Records, including failures and actual model metadata,
live under the configured data directory's `runtime/question-maps/`; they are
excluded from source exports. Use `/question-map?map=ID` to reopen a saved map
without another model call, or `?from_session=ID` to copy a saved interview's
proposal into the form without changing the interview. Download JSON preserves
the quotes, links and provenance for team integration. Download graph SVG exports
a self-contained, zoomable diagram with draft/provenance labels. Fit all columns
shows the complete diagram; the inspector retains exact quotes and uncertainty.
