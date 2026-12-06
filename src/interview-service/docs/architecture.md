# Architecture and extension guide

The application keeps one orchestration loop and replaces its collaborators through small Python interfaces. Program preferences, company evidence, general context, investigation progress and runtime settings have separate representations. This allows another profile or provider to share the same evidence and recovery machinery.

## Runtime flows

Choose the engine explicitly. `investigation_v1` with the Google Vertex provider
is the current model-led interview. `legacy` retains the earlier updater/planner
path and the credential-free scripted demonstration. Saved sessions pin their
engine, prompts and runtime; changing these files affects new sessions only.

### Gemini investigation engine

```mermaid
flowchart TD
    INPUT[Save proposal or exact founder answer] --> WRITE[Gemini proposes graph changes]
    WRITE --> VALIDATE[Canonical IDs, references and source checks]
    VALIDATE --> ASSESS[Source-only requirement sufficiency assessment]
    ASSESS --> REVIEW[Review each consequential change and correction dependency]
    REVIEW -->|reject within saved budget| WRITE
    REVIEW -->|accept| SAVE[Persist accepted graph]
    SAVE --> STRATEGY[Gemini selects strategy]
    STRATEGY --> CHECK[Review action and check budgets]
    CHECK -->|local RAG or Google Search| CONTEXT[Save source-linked context]
    CONTEXT --> STRATEGY
    CONTEXT -->|required initial context complete, opt-in| WRITE
    CHECK -->|refine graph| WRITE
    CHECK -->|ask| QUESTION[Release reviewed question]
    QUESTION --> INPUT
    CHECK -->|finish| EVAL[Project accepted state into final evaluation]
```

`investigation.py` owns the durable stages, pending proposal isolation and bounded
repair loop. `investigation_provider.py` handles structured model requests;
`requirement_evidence.py` assesses evidence separately from interview attention;
`consequential_review.py` creates explicit review obligations. `web_research.py`
provides Google Search grounding. Local RAG continues through `RetrievalService`.
A research result must pass a reviewed refinement before another question is
released. Gemini chooses the strategy and wording; code checks feasibility and
evidence contracts, rather than ranking the model's candidates.

One optional routing rule belongs to the controller: runtime 1.1.5 Google
sessions pin `investigation_direct_initial_refinement: true`. After the mandated
initial research attempt and public corpus lookup are recorded and public context awaits review, the engine
reserves one refinement and records a controller `required_transition`, skipping
only the redundant strategy/review that would choose that refinement. The model
still writes and reviews the graph before choosing a question. The shared
`should_direct_initial_refinement` predicate covers either collection order;
older pins, later cycles and exhausted budgets keep the existing path. This
changes orchestration cost, not evidence sufficiency or the 24-call per-cycle budget.

There is no fixed two-call cost per answer in this engine. Assessment, review,
strategy, research and bounded repairs each contribute calls and latency. Every
saved stage can be replayed without new inference. Repair limits persist across
Retry; exhausted limits cannot be reset on an existing session. See
[investigation contracts and budgets](investigation.md).

### Legacy updater/planner engine

```mermaid
flowchart TD
    UI[Founder and reviewer UI] --> API[FastAPI actions]
    API --> CTRL[InterviewController]
    CONFIG[Validated profile / policy / rubric / runtime / prompts] --> CTRL
    CTRL --> UPD[Reasoning provider: initialize or update]
    UPD --> VALID[Typed patch and provenance validation]
    VALID --> STORE[(Versioned session storage)]
    VALID --> ROUTE[Explicit knowledge need]
    ROUTE --> RAG[Scoped retrieval]
    RAG --> PLAN[Reasoning provider: plan]
    PLAN --> SELECT[Validate refinements and deterministic candidate selection]
    SELECT --> CLOCK[Recheck clock and turn budget]
    CLOCK --> STORE
    STORE --> UI
    STORE --> EVAL[Pure qualitative pre/post assessment and comparison]
    EVAL --> UI
    EVAL --> REPORT
    CLOCK --> REPORT[Deterministic evidence-linked report]
```

Preparation saves the application and pinned configuration, initializes a venture model and small inquiry plan, retrieves requested context, then prepares a validated opening. **Start** releases the opening and starts the elapsed clock. A normal answer is saved before inference, assessed by one updater call, persisted, followed by scoped retrieval and one planner call. The controller validates all changes together, selects an eligible candidate, checks the clock again and releases the question atomically with the new state.

The legacy live path has two main reasoning calls per answer. Initialization uses the same two-stage pattern. At expiry, the already-pending answer is still saved and assessed; the controller finishes without requiring another planner call. In both engines, report and qualitative venture assessment builders project stored claims, criterion mappings, target outcomes and uncertainty without another LLM request.

Preparation freezes a materials-only pre-interview assessment when the session
reaches ready. Completion produces a post-interview assessment in the same format
and a comparison of the recorded findings. The pre-interview snapshot never
absorbs later answers or corrections. If an answer was saved but its updater did
not complete, completion exposes that assessment gap without inferring venture
findings from the raw answer. See [venture assessments](venture-evaluations.md).

## State and evidence boundaries

| Record | Meaning | What it cannot establish |
|---|---|---|
| Immutable application/answer and `Claim` | Attributed company statement and exact quotation. | Citation alone does not verify the statement. |
| `Condition`, `Hypothesis`, `OpportunityPath` | Limited interpretation, competing explanation or conditional pathway. | No calibrated success probability or unsupported company fact. |
| `InquiryTarget` and `ResolutionContract` | What information is material and sufficient to characterize in this interview. | Closure does not mean a favorable company result. |
| `AnswerAssessment` | What the answer supplied, its specificity and its relation to conditions. | No founder-quality or admission score. |
| Case context graph | Source-linked general knowledge or explicitly labeled inference. | General guidance cannot become company-supporting evidence. |
| Criterion map/report | Profile-specific projection of canonical evidence. | Program mapping cannot rewrite facts or correction history. |
| Pre/post venture assessments and comparison | Qualitative findings at prepared/completed boundaries and changes between them. | No numeric score, final admission recommendation, or inference from unassessed answers. |

New model-created IDs use `new:` local references. The server assigns persistent IDs, remaps references, and validates before applying the proposal to a copy of state. Claims are append-only: corrections add a new claim with `supersedes` links. Planner output cannot create applicant claims. Source-backed context nodes must cite actual retrieved chunk IDs, and graph edge types prohibit a guidance node from directly supporting a company condition.

Target coverage and disposition remain separate. A concrete negative answer can satisfy a contract and close a target for now. Explicit inability or decline records unavailable information and can park a target. A new material claim or correction can reopen it with a recorded trigger. Changing the contract definition requires a new version and retained history; ordinary coverage updates do not change its definition.

Pydantic and reference checks enforce shape and mechanical constraints. They do not prove semantic adequacy, factual truth, neutrality, or interview usefulness. Generated behavior still needs human review. The scripted provider uses limited visible heuristics and is labeled accordingly.

## Ports and modules

`ports.py` defines the shared reasoning/retrieval contracts. `demo_provider.py`
contains the scripted simulator, `live_provider.py` contains the OpenAI adapter,
and `google_provider.py` contains the optional Vertex AI Gemini adapter; the lazy
`providers.py` factory preserves existing imports. The core
can be imported without loading either adapter or the web framework.

`bootstrap.build_controller` wires the supplied adapters. Explicit asset and
writable-data paths make the code usable as a team subproject or an installed
wheel with separately deployed configuration. `api.create_router(controller)`
mounts under a host-selected prefix, while `create_app(..., include_ui=False)`
omits the UI. See the [integration guide](integration.md) for trimming boundaries,
source-only exports and example host wiring.

`explanations.py` projects question/answer justifications from archived state,
including hypotheses, contracts, claim quotes, cited context and selector policy.
It makes no inference request or state change. Question and assessment revision
links prevent later corrections from rewriting an earlier explanation. Details
are in [explanation behavior](explanations.md); Google hosting and model setup are
in the [GCP guide](gcp.md).

`evaluation.py` exposes pure `build_evaluation(state, phase,
source_revision=...)` and `compare_evaluations(before, after)` functions. It
requires no new provider or configuration. The controller retains
`evaluations = {pre_interview, post_interview, comparison}` in session state and
the completed report. `GET /api/sessions/{id}/evaluations` is read-only;
`evaluation_history.py` reconstructs legacy baselines from pre-start history,
never the current answered state. An unavailable historical baseline stays
`null`; post/comparison are also `null` until completion. This
projection layer can be reused directly from Python or through the headless API.

`ReasoningProvider` exposes synchronous `initialize(session) -> UpdateBundle`, `update(session, answer_event) -> UpdateBundle`, and `plan(session, passages) -> PlanBundle`. FastAPI synchronous handlers run work in a threadpool. `last_call` contains safe provider/model/latency/usage metadata. The OpenAI adapter uses pinned prompts and runtime, passes real retrieved passages, requests typed Responses output, and disables response storage. There is no automatic live-to-demo fallback.

`RetrievalService` exposes private ingestion and scoped search. `EmbeddingBackend` supplies a model identity/revision, dimension, mode and `embed(texts)`. The same embedding space is used for documents and queries. SQLite exact cosine search and PostgreSQL/pgvector implement the same retrieval semantics. The small corpus does not require an approximate-nearest-neighbor index. Scope, approved program sources and private session IDs constrain retrieval before results reach planning.

Durable corpus configuration is versioned with the source at
`resources/corpus/sources.yaml` and `resources/corpus/cards/operational.yaml`.
`paths.source_inventory_path` and `paths.corpus_cards_path` resolve these inputs
separately from writable `data/`: explicit paths win, existing nondefault
external-data inputs remain supported, canonical resources precede legacy
default-data fallbacks. Downloads, vectors, sessions and frozen snapshots stay
outside the tracked resource tree. A fresh checkout can build and run the
scripted/current-collection path; exact release replay additionally requires the
matching frozen assets. See [integration paths](integration.md#keep-assets-and-generated-data-separate).

`Storage` exposes `create`, `get`, `save`, `history`, and `session_lock`. Each save compares the expected revision and writes a history snapshot. SQLite uses a file lock per session; PostgreSQL uses a session advisory lock. Serialization can span external work, but database transactions do not remain open while model requests run. This isolates sessions, not authenticated users.

The UI is static HTML/CSS/JavaScript served by FastAPI, with no frontend build service. It submits explicit revision-aware actions and stable client message IDs. Founder and reviewer views share the API state but present different detail. Untrusted text is rendered as text, and source links are restricted to HTTP(S).

## Recovery, timing and configuration

An accepted answer is persisted before model work. Successful update stages are retained, so retrying a failed planner does not duplicate claims or assess the same answer again. A stable `client_message_id` makes an answer retry idempotent; reusing that ID with changed content is rejected. `expected_revision` rejects stale actions. Finish is idempotent.

Timing is server-controlled and persisted. Preparation is excluded; elapsed mode starts on Start and includes reading, typing, retrieval and model latency. Model latency is recorded separately. Refresh does not restart time. No new question is released after expiry; an already-pending answer receives grace. Untimed mode is explicit. Turn caps and duration are independent, and a budget stop preserves unfinished targets instead of declaring them resolved.

Configuration is validated at startup. Each new session stores full profile, policy, rubric, runtime, sector-lens and prompt snapshots plus hashes. Runtime model IDs, effort, timeout/retries and output limits belong to runtime configuration rather than institutional preferences. Changing files does not silently alter an existing interview. Credentials stay in the server environment and are excluded from snapshots and model payloads.

## Add a program profile

1. Add a versioned YAML file under `config/programs/` with unique criterion IDs, definitions, canonical condition mappings, provenance, exact priority ordering, duration/turn limits, approved sources and output schema.
2. Separate official statements, team operationalizations and any operator-supplied mandate. Keep eligibility distinct from aspirational criteria. Do not claim hidden institutional weights.
3. Add appropriate original sources to `resources/corpus/sources.yaml` and collect them. Version derived cards under `resources/corpus/cards/`, explicitly label them, and keep another institution's guidance out of the profile's program scope.
4. Verify configuration validation, candidate references, source boundaries, profile-specific priorities and reprojection of an unchanged canonical transcript. Create a new session to use the new profile version.

The controller needs no new orchestrator for another profile. The current scripted demo only covers the two shipped profiles and a few sector mechanisms; a new profile requires suitable scripted fixtures or live/human evaluation rather than assuming the simulator understands it.

## Add or compare a reasoning provider

Implement the same three methods and typed bundles, then select the adapter explicitly in `create_provider`. Preserve exact quotes and source IDs, use local IDs for new objects, and report safe call metadata. Keep configuration separate from secrets. Add failure/refusal tests, semantic fixture review, and a live smoke run for the new provider. Do not bypass `apply_bundle` or let the provider release questions directly.

To compare model IDs or reasoning effort, change `config/model_runtime.yaml` and start new sessions with the same fixtures and corpus. Record actual latency, token usage, state fidelity and human-reviewed question usefulness. The shipped report builder is deterministic; adding a summarizer would be an explicit optional stage with its own evidence validation and latency accounting. Decisions remains off; no beta result or selector experiment has been claimed.

## Add retrieval or evidence capabilities

For a new embedding/backend adapter, preserve filtering and model-space identity, implement compatible document/query embeddings, and test program/private isolation, idempotent updates, dimensions and empty results. Reindex explicitly when the model or revision changes. Missing dependencies and unavailable backends should fail visibly. A hash backend is a labeled test mechanism, not a semantic fallback.

For a new public source format, implement an extractor returning coherent text with page/section locators and substantive-content checks. Maintain separate fetch, parse, index and retrieval-check statuses. The YC embedded-JSON and PDF adapters illustrate format-specific handling. Evaluation answers and labels stay outside the index. Corpus collection and the investigation engine's session-scoped Google Search research are separate paths; research does not silently change the frozen shared corpus. Legacy interactive sessions do not conduct web research.

For a new applicant evidence type, extend the typed source/provenance contract, ingestion, source quotation validation and UI together. Keep original material immutable and scoped to its session. Preserve units, dates and table definitions before interpreting numerical evidence. Add a fixture where the material corrects an earlier claim and a fixture where extraction fails or evidence remains unavailable.

For a new UI layer, reuse the API's prepare/start/answer/finish/retry transitions. Keep stable message IDs across retries, send expected revisions, display explicit demo/live labels, and use server timing. Reviewer features should expose saved evidence and reasons without turning internal labels into founder scores. Production deployment would require authentication, ownership checks, secrets management and a separate privacy/security review; the current local demo does not provide those controls.

## Deployment boundary and observed evidence

Compose defines exactly `app`, `db` and one-shot `ingest`. The database uses `pgvector/pgvector:0.8.0-pg17`; the app image uses Python 3.12 and a pinned uv image with a frozen lockfile. Service health and completion dependencies gate startup. Named volumes hold database data, source raw/normalized subdirectories and embedding caches. The app binds only to host loopback; the database has no published host port.

Verified local paths include the scripted SQLite demonstration, pinned MiniLM
semantic RAG, and live Vertex Gemini investigation with Google Search and review.
The frozen v2 corpus has 20 originals and six authored cards. Source snapshots,
session databases and generated evidence remain local artifacts. Docker/pgvector
execution and the team's shared deployment remain separate validation work.
See [verification](verification.md), [corpus details](corpus.md), and
[integration](integration.md); passing execution checks does not establish model
judgment accuracy.
