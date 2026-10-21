# Integrating the interviewer into a larger workflow

Keep this directory as a small subproject first. The controller, reasoning
providers, retrieval, persistence, HTTP API and static UI have separate entry
points, so the team can replace one layer without rewriting interview state.
Configuration and prompts remain ordinary versioned files. Runtime data can live
outside the source tree.

## Choose the integration boundary

| Layer | Keep when | Trim or replace through |
|---|---|---|
| `models.py`, `state.py`, `controller.py`, `ports.py` | Using the interview/state workflow | Core contracts and `InterviewController`; preserve provenance, revision, timing and validation behavior |
| `configuration.py`, `paths.py`, `config/`, `prompts/` | Using the supplied profiles and policies | Explicit asset `root`; add validated profiles or change prompts for new sessions |
| `demo_provider.py` | A credential-free demonstration is useful | Separate from `live_provider.py`; remove its fixtures/scripts when the team no longer needs the demo |
| `live_provider.py` | Calling OpenAI for reasoning | Inject a factory implementing `ReasoningProvider`; `providers.py` is a lazy compatibility factory |
| `google_provider.py`, `config/runtimes/google_vertex.yaml` | Calling Gemini through Google Cloud | Optional `google` dependency extra and explicit provider selection; same shared reasoning contract |
| `explanations.py` | Explaining historical questions, answers, target status and completion | Read-only projection through `controller.explain`; keep full storage revision history |
| `graph_view.py`, `evolution.py`, `static/graph.js`, `static/evolution.js` | Displaying hypothesis/evidence relationships and changes at saved stages | Read-only `controller.graph` / `controller.evolution` and corresponding APIs; drop the UI while retaining JSON, preserve complete revision history |
| `evaluation.py`, `evaluation_history.py` | Keeping qualitative pre/post venture assessments and comparison | Pure `build_evaluation` / `compare_evaluations` and read-only legacy reconstruction; preserve prepared and completed snapshot boundaries |
| `storage.py` | Using SQLite or PostgreSQL persistence | Inject the `Storage` interface; retain compare-and-swap revisions and per-session serialization |
| `retrieval.py`, `ingest.py`, `resources/corpus/sources.yaml`, `resources/corpus/cards/` | Using this corpus pipeline | Inject `RetrievalPort` for a team index; preserve program/session filters, source IDs and provenance |
| `corpus_release.py`, `scripts/rag_demo.py` | Replaying exact source bytes and demonstrating retrieval | Explicit release manifest + matching ignored snapshot; same release on ingestion and app |
| `bootstrap.py` | Using the default adapter wiring | `build_controller(...)`; construct `InterviewController` directly for custom adapters |
| `investigation.py`, `investigation_models.py`, `investigation_provider.py` | Using Gemini to choose research, graph refinement and questions | Opt in with `investigation_v1`; retain durable stages, pending proposal isolation and review gates; see [investigation guide](investigation.md) |
| `requirement_evidence.py` | Separating evidence sufficiency from whether to move on | Pure source-only request projection, assessment schema/validation, reuse of unchanged inputs and coverage gate; provider and durable engine own I/O. New snapshots pin the assessment flag; older snapshots lacking it retain their saved path |
| `consequential_review.py` | Reviewing each material judgment and propagating correction checks | Pure before/after obligation builder and review-completeness validator; extend record indexing/dependency rules when adding graph layers. New sessions pin `consequential_v1`; earlier runtime snapshots preserve their original contract |
| `structural_diagnostics.py` | Avoiding serial structural repair failures | Pure bounded diagnostics for IDs, contracts and dispositions; preserve the final `state.apply_bundle` validator and existing repair limits |
| `web_research.py` | Adding grounded online context | Inject `researcher_factory(runtime)` into the controller/bootstrap for a team adapter; preserve session ownership, grounding metadata and public-context boundaries |
| `api.py` | Exposing HTTP endpoints | Mount `create_router(controller)` in the host API, or use `create_app(..., include_ui=False)` |
| `demo_api.py`, `contrast_demo.py` | Demonstrating contrasting synthetic answers | Optional `create_demo_router`; omit it from the host API or set `include_demo_routes=False` |
| `static/`, browser smoke script, wireframe | Keeping the demonstration UI | `--headless` export omits `static/`; the host supplies its own interface |
| Docker/Compose | Running the supplied service topology | Optional when the team already provides its own app/database deployment |
| System-evaluation scripts and tests | Reviewing behavior or changing adapters | Retain the relevant invariants; local evidence is generated separately |

Disable or inject a layer before deleting its implementation. For example, a
custom `InterviewController` can use a team retrieval adapter without importing
`bootstrap.py`, while the default bootstrap still needs the bundled retrieval
module. After changing dependencies, update `pyproject.toml`, regenerate `uv.lock`,
and run the remaining tests. A headless export omits UI assets; it retains the
demo provider, tests, dependencies and deployment files for deliberate trimming.

## Keep assets and generated data separate

The asset root contains tracked `config/`, `prompts/`, and `resources/corpus/`.
The durable corpus inputs are `resources/corpus/sources.yaml` and
`resources/corpus/cards/operational.yaml`; a fresh clone includes both. The
writable data directory holds normalized/raw downloads, reports, frozen release
assets and default local state. Model weight caches use
`SENTENCE_TRANSFORMERS_HOME` and `HF_HOME` separately.
Pass the asset and writable-data roots explicitly when embedding:

```python
from pathlib import Path

from interviewer.bootstrap import build_controller

controller = build_controller(
    root=Path("/srv/team/components/accelerator-interviewer"),
    data_dir=Path("/srv/team/var/interviewer"),
    mode="demo",
    embedding_backend="hash",
)
```

`database_url` can select an existing PostgreSQL database. With no explicit URL,
the default SQLite file is `data_dir/runtime/demo.sqlite`. The equivalent
environment settings are `INTERVIEWER_ROOT`, `INTERVIEWER_DATA_DIR`, and
`DATABASE_URL`; explicit arguments take precedence. Live mode requires its API
credentials and real embeddings. The default factory does not fetch public
sources or call an LLM during construction.

`source_inventory_path(inventory_path=None, *, data_dir=None, root=None)` and
`corpus_cards_path(cards_dir=None, *, data_dir=None, root=None)` share this
precedence:

1. An explicit inventory or cards path.
2. Existing `sources.yaml` or `cards/` inputs in a configured nondefault external
   data directory.
3. The asset root's tracked `resources/corpus/sources.yaml` or
   `resources/corpus/cards/`.
4. Legacy default `data/sources.yaml` or `data/cards/` when canonical resources
   are absent.

Thus stale copies in the default writable directory do not override tracked
resources, while explicit inputs and older/custom asset layouts remain usable.
Changing `data_dir` still directs generated outputs there. These helpers do not
replace the exact inventory/cards saved inside a frozen release snapshot.

An editable subproject installation preserves this layout:

```sh
# From the team's existing Python project, after copying this subproject there:
uv add --editable ./components/accelerator-interviewer
```

A Python wheel alone does not include the external configuration/corpus asset
tree. If the team builds a wheel, deploy the assets separately and set their
explicit root. Do not rely on the host process's working directory.

## Embed the API or call the controller directly

The router has no fixed URL prefix and uses its own domain-error translation, so
it can be added without replacing the host application's error handlers:

```python
from fastapi import FastAPI
from interviewer.api import create_router

host_app = FastAPI()
host_app.include_router(create_router(controller), prefix="/interviews")
# GET /interviews/health; POST /interviews/sessions; etc.
```

The host owns the injected controller's initialization and lifecycle. Add the
team's authentication/authorization at this boundary before exposing applicant
data beyond a local demo. Session IDs isolate records but are not authorization.
`create_router` contains the reusable interview and read-only inspection routes;
it does not mount synthetic-demo creation routes.

For a standalone API without UI assets:

```sh
uv run --frozen uvicorn interviewer.api:create_headless_app --factory \
  --host 127.0.0.1 --port 8000
```

For a Python job, use `controller.create(CreateSession(...))`, `start`, `answer`,
`retry`, and `finish`. Their request models are in `models.py`. Preserve returned
session revisions, stable client message IDs and the explicit Start action; these
provide concurrency/retry protection and start the interview clock. Custom
adapters implement the contracts in `ports.py` and `storage.py` and are passed to
`InterviewController` directly. The supplied UI is optional in either mode.

### Reserve a session before model preparation

Existing callers retain synchronous preparation: `POST /sessions` and
`controller.create(CreateSession(...))` prepare the interview before returning.
For clients that need a recoverable session reference before a slow model call,
use the additive `defer_prepare` option:

```python
from interviewer.models import CreateSession

saved = controller.create(
    CreateSession(application="We build quotation software for machine shops."),
    defer_prepare=True,
)
# Persist saved["session_id"] and saved["revision"] in the host workflow first.
prepared = controller.retry(saved["session_id"], saved["revision"])
```

On the mounted router, the equivalent first request is
`POST /interviews/sessions?defer_prepare=true`. It returns a server-generated
session ID, revision `0`, and status `preparing`, with the original materials and
pinned configuration saved before any reasoning-model call. The bundled browser
uses this flow, saves the returned ID in its URL/local storage, then sends
`POST /api/sessions/{id}/retry` with `{"expected_revision": 0}` to prepare it.
This is a two-request flow, not a background job or a new preparation endpoint.
The interview clock still starts only through Start.

The same existing `/retry` route resumes `preparing`, `processing`, and `error`
sessions from their saved recovery stage. After an interrupted response, GET
the known session first and use its current revision; a stale revision is
rejected rather than replayed blindly. A ready session can proceed to Start.
The browser labels an interrupted preparation/processing action **Continue
saved step**, and a recorded failure **Retry this step**.

### Distinguish provider completion from accepted state

Each completed model call records its provider/transport result in `status`
and its state-proposal result separately in `proposal_status`:
`pending_validation`, `accepted`, or `rejected`. A response with
`status: succeeded` can still contain an invalid proposal. Downstream reports
and checks must not treat it as an accepted update merely because the provider
returned successfully. Older saved calls may lack `proposal_status`.

A rejected domain proposal preserves saved state and records bounded
`validation_feedback` with a stage, code, and safe diagnostic message. An
explicit retry includes that feedback in the provider's task context; an
accepted proposal clears it. This supplies a correction constraint without
passing raw provider responses or credentials back to the model. The
controller does not automatically issue a paid repair call after rejection.
This paragraph describes the **legacy** updater/planner engine. The operator or
host workflow chooses whether to retry it and incurs any live model cost for that
attempt. The opt-in **investigation_v1** engine automatically attempts bounded
proposal/reviewer repairs within the pinned cycle limits, saving each rejection
and correction; see [investigation recovery](investigation.md). Transport failures still retain their own error
and recovery stage; they need not contain domain-validation feedback.

### Saved graph and evolution views

On the example mounted router, use
`GET /interviews/sessions/{id}/graph?revision=N&target_id=...` for one graph or
`GET /interviews/sessions/{id}/evolution?revision=N&baseline_revision=M&target_id=...`
for the graph, timeline, changes and saved strategy. Omit query parameters for
the latest full graph and default answer-cycle comparison. Their Python entry
points are `controller.graph(session_id, revision=None, target_id=None)` and
`controller.evolution(session_id, revision=None, baseline_revision=None,
target_id=None)`.

`graph_view.build_graph` and `evolution.build_evolution` also accept saved history
and current state directly for reporting jobs. They return independent JSON
dictionaries without models, retrieval or writes. Preserve complete revision
history: snapshots must be exact, a baseline cannot be newer than the selected
revision, and an unavailable baseline cannot be replaced with fabricated
changes. Default differences span the latest answer cycle, including its
internal saves. `timeline.answer_count` counts founder answers; `turn_count`
counts released questions. Graph focus changes membership, not session ownership
or strategy selection.

The strategy projection uses saved candidates and the original selection
snapshot. It explicitly distinguishes prepared, selected, pending, error,
finished and unavailable states. Historical rankings are unavailable when the
origin or selector is unknown; processing views do not recycle the previous
question as a new decision. See [graph and evolution](graph.md) for the response
fields, provenance boundaries and optional UI replay.

### Optional synthetic demo routes

`create_app` accepts `include_demo_routes`. When omitted, it follows the resolved
`include_ui` setting: the bundled UI normally includes demo routes; a headless
app, `create_headless_app`, or UI disabled through `INTERVIEWER_UI=off` omits them.
An explicit value overrides that default:

```python
from interviewer.api import create_app

# UI with only the reusable interview routes:
app = create_app(controller, include_ui=True, include_demo_routes=False)

# Explicit opt-in for an API-only local demonstration:
demo_app = create_app(controller, include_ui=False, include_demo_routes=True)
```

For a host application, separately mount
`demo_api.create_demo_router(controller)` under the desired prefix. If the host
also uses the bundled health capability flag, set
`host_app.state.demo_routes_enabled = True` after mounting. `create_router` itself
does not load the demo router. The API module also creates the default standalone
`app` on import: before physically removing demo modules, set `INTERVIEWER_UI=off`
in the process environment or omit UI assets, so that default app does not try
to mount them. Disabling routes alone does not require deleting any files.

`POST /api/demos/contrasting-answers` (or the host prefix) creates one built-in
synthetic opening and four separately owned branches: concrete reuse, explicit
bespoke work, ambiguous calendar/staffing evidence, and a later correction. It
accepts no application or existing session to clone. The route refuses live mode
with HTTP 403 before generation or mutation, and the fixture explicitly uses
`DemoProvider` even if a caller injected a different provider factory. It makes
no paid LLM calls. Retrieval and persistence still use the supplied adapters.

This POST writes synthetic sessions and private index rows; repeated requests
create more data. It is a multi-session operation, so a failure can leave partial
synthetic records for inspection. It is not authentication or arbitrary-session
forking. Keep it disabled on a team service unless that behavior is intended.
Positive and adverse adequate answers can advance to the same next inquiry;
adequacy and evidence direction are different. The correction branch has two
answers and its immediate before-state follows the first positive answer.
These scripted contrasts illustrate state-dependent selection, not a controlled
quality evaluation of live models.

### Qualitative venture assessments

The qualitative venture assessment layer also works without the demo UI or a new
model provider. Read `state.evaluations` after preparation/completion, or request
`GET /interviews/sessions/{id}/evaluations` on the example mounted router. The
standalone app uses `/api/sessions/{id}/evaluations`. The completed report embeds
the same `pre_interview`, `post_interview`, and `comparison` bundle under
`report.evaluations`.

For a separate reporting job, `evaluation.build_evaluation(state, phase,
source_revision=...)` and `compare_evaluations(before, after)` are pure functions
over saved state. Pass the actual prepared and completed snapshots; using the
current answered state as a pre-interview baseline would invalidate the
comparison. Preserve full storage history for the read-only reconstruction of
older sessions. Missing pre-start history must remain unavailable. The builders
add no LLM calls or evaluation-specific configuration. See
[venture assessments](venture-evaluations.md) for the workflow and evidence limits.

### Verify a live integration

After provider access, real embeddings and the corpus index are prepared,
`scripts/live_smoke.py --release <manifest> --output <new-file>` exercises the
live controller through Finish. It refuses an existing artifact unless
`--overwrite` is explicit and rejects symlink outputs. The smoke verifies saved
pre/post assessments and report, accepted proposals, complete session history,
exact graph/evolution boundaries, and question/answer/finish explanations. It
captures the opening views before the answer and checks that rereading them
after Finish does not add future evidence. These reads must leave persisted
state, history, revision and model-call records unchanged.

The artifact's `interaction` records the actual opening question, target,
contract and updater assessment. Its fixed synthetic answer is not adapted to
the live question: `answer_alignment` remains `not_evaluated`. The
`read_verification` checks establish saved-record consistency, not semantic
entailment or interview quality. A returned public original establishes that
retrieval ran, not that the source was relevant or faithfully applied; a valid
`no_lookup` path does not satisfy this smoke's RAG exercise check. Actual live
execution and saved-view inspection have run; [verification](verification.md)
records their results, retained failures and semantic limits separately from
these implemented checks. The current-prompt run subsequently completed after explicit planner recovery, using a scoped citation context index and the remotely accepted schema. The final source still rejects invalid citations locally; neither recovered execution nor a valid citation establishes semantic correctness.

## Export a source-only handoff

The helper uses only Python's standard library and performs no Git operation:

```sh
python3 scripts/export_handoff.py --name interviewer-full
python3 scripts/export_handoff.py --headless --name interviewer-headless
```

Each command creates `dist/<name>/` and `dist/<name>.zip`, including a
`handoff-manifest.json` with file sizes and SHA-256 hashes. Existing outputs are
never overwritten; choose a new name for another export. Symlinks in selected
source paths or the output path cause a visible failure. Copy either the tree or
archive into the team's repository as a subproject, then pass its asset root.

The allowlist includes project Python, configuration, prompts, the tracked
`resources/corpus/` inventory/cards, selected documentation, tests, lockfile, and deployment files. It excludes
`.git`, real `.env` files, downloaded documents, model caches, databases,
generated reports/evidence, and the user's implementation brief. `.env.example`
is included as the reviewed configuration template. This is path filtering, not
a content-level secret scanner; review source changes before sharing. To add a
new source-file format or documentation file, update the helper's explicit
allowlist and its tests.

The reviewed `data/releases/ms2-local-v1.json` and `ms2-local-v2.json` manifests
are also allowlisted as metadata; their full source snapshots are excluded.
V2 is the default expanded corpus; v1 remains available for historical replay.
A team deployment must restore
the matching snapshot subtree or deliberately collect/freeze a new release.
Pass `corpus_release=Path(...)` to `build_controller`, or set
`CORPUS_RELEASE_MANIFEST`, to verify and pin the index. Graph and evolution
endpoints remain available in a headless export, as do their controller and pure
Python entry points. Synthetic-demo routes remain opt-in for a headless app.
See [local handoff runbook](local-demo.md).

Run the checks from the exported directory after installing its dependencies:

```sh
uv sync --frozen
uv run --frozen pytest -q
uv run --frozen ruff check src tests scripts
```

Public-source retrieval requires collection or provisioned snapshots in the new
environment; downloaded corpus content is intentionally local. A fresh clone or
source export can build the current-collection container and run the scripted
demo from tracked cards without a separate inventory/card handoff. An offline
card demo leaves missing original-source context visible. Exact frozen replay
still requires the matching manifest/snapshot. See `docs/corpus.md` for collection
commands. See `evidence/README.md` for opt-in sharing of reviewed run outputs.

## Add to Git when the team is ready

No commit, remote configuration, or push is part of export. In the intended
repository, later review the diff and stage the source paths needed for the
chosen integration. For this team contribution, the branch workflow is:

```sh
git status --short --ignored
git switch yicheng/interview-service
# Stage the reviewed source subproject or individual implementation paths.
git add src/interview-service
git diff --cached --check
git diff --cached --stat
git diff --cached
git commit -m "Add modular accelerator interview pipeline"
git remote -v
# After confirming the team's intended remote and branch:
git push -u origin yicheng/interview-service
```

Use the actual chosen subproject path; when working in this standalone checkout,
stage the reviewed source files instead. Do not copy or nest this checkout's
`.git` directory into the team's repository. Generated outputs remain available
locally and ignored; selected evidence can be reviewed and added explicitly
later without changing the source-only export policy.
