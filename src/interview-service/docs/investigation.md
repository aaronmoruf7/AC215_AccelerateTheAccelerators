# Gemini investigation loop

The opt-in `investigation_v1` engine uses Gemini to build a provisional interpretation, select the next action, research public context, revise the graph, review consequential judgments, and choose the exact founder question. The existing scripted demo and older saved live interviews retain their original behavior.

```mermaid
flowchart LR
  A[Proposal or founder answer] --> B[Gemini proposes graph changes]
  B --> C[Reference and provenance checks]
  C --> Q[Source-only requirement assessment]
  Q --> D[Gemini reviews every consequential change]
  D -->|revise within budget| B
  D -->|accept| E[Saved graph revision]
  E --> F[Gemini strategy]
  F --> G[Review and feasibility checks]
  G --> H[Search or local RAG]
  H --> I[Saved context]
  I --> F
  I -->|initial required context complete, opt-in| B
  G -->|refine interpretation| B
  G --> J[Ask / request material / finish]
  J -->|founder answer| A
```

The model selects actions; code enforces valid references, source boundaries, available actions, time and call budgets. It does not rank the proposed questions. New sessions require an initial shared/program corpus lookup and an online-research attempt before the opening question; Gemini chooses the gaps, queries and order. Disable this product requirement with the validated runtime field `investigation_require_initial_context: false` when integrating into a workflow that supplies its own context. Later cycles choose research only when useful. A new research result must go through a reviewed graph refinement before the next question is released. The model may decide a result is irrelevant and retain the graph, recording why. Asking/finishing does not automatically mean a hypothesis is supported.

Runtime 1.1.5 enables `investigation_direct_initial_refinement` for new Google
sessions. Once the required initial research attempt and public corpus lookup
are recorded and new public passages await review, the controller routes directly to refinement,
reserving one refinement slot. It records a `required_transition` event with
`source: controller`; this is not a Gemini strategy choice. The route avoids a
strategy request and its review merely to choose the already-required next
step. Gemini still writes the refinement, and structural validation, source-only
assessment when applicable, and every consequential review remain required.
The 24-call per-cycle limit is unchanged. Missing/false pins, disabled initial-context
requirements, later cycles, empty context and exhausted budgets retain the
existing strategy flow. Both research-first and corpus-first orders work;
completed context does not bypass the final model-selected question.
The research counter records attempts, including failures; this route does not
claim that search succeeded or require using ungrounded research as evidence.

## Run locally

Use the existing virtual environment, frozen corpus release and ADC setup in [gcp.md](gcp.md). Start a **new session**; prompts, runtime and policy are pinned when a session is created.

```sh
export INTERVIEW_MODE=live
export INTERVIEWER_LLM_PROVIDER=google_vertex
export INTERVIEWER_ORCHESTRATION=investigation_v1
export GOOGLE_CLOUD_PROJECT=ac215-aaron
export GOOGLE_CLOUD_LOCATION=global
export GEMINI_MODEL=gemini-3.5-flash
export EMBEDDING_BACKEND=sentence_transformers
export DATABASE_URL="sqlite:///$PWD/data/runtime/investigation.sqlite"
export CORPUS_RELEASE_MANIFEST="$PWD/data/releases/ms2-local-v2.json"
export PYTHONPATH=src
.venv/bin/uvicorn interviewer.api:app --host 127.0.0.1 --port 8003
```

The project identifier above is this team's project, not a public test account. Other teams must use their own configured Google project. This configuration also works with ADC supplied by a GCP service account; container deployment, roles, API availability and persistent storage remain separate integration work.

The example explicitly selects Gemini 3.5 Flash for the new investigation demo after repeated 3.8 service timeouts. This is an operational test choice, not a model-quality comparison or an automatic fallback. The chosen model and runtime are pinned and recorded for every session. Google's [model guide](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/guides/gemini-3-5-flash) documents this model ID and its supported thinking levels.

Runtime 1.1.3 also makes that model the new-session default, with one SDK attempt
and a 180-second transport timeout instead of two possible 90-second attempts.
The installed Google SDK also sends this value as `X-Server-Timeout`; it is a
per-request deadline, not a total preparation deadline. A
failed request remains at its durable stage for explicit retry. Existing saved
sessions retain their original model, timeout and retry settings; changing the
server environment does not migrate them. Call metadata records the configured
limits separately from actual elapsed time, without inferring how many internal
SDK attempts occurred.

Runtime 1.1.4 additionally pins `investigation_review_batch_size: 12`. Each batch
is one counted, durable review request at the original medium reasoning setting.
Every consequential obligation must be covered before the existing acceptance
gate runs. Completed batch responses and failed attempts stay in history; retry
resumes the incomplete batch. Zero or an absent batch setting retains the older
single-review path. The per-cycle call budget is unchanged, so a budget stop
preserves incomplete review and cannot accept an incompletely checked proposal.

Runtime 1.1.6 adds per-obligation response guidance and same-proposal partial
review repair. Current linked citation IDs are distinguished from broader
context/history, and unchanged dependent assertions require explicit retention
reasons. For a purely mechanical failure, the runner can retain exact passing
checks from the saved raw response and request only unresolved checks. Each
retained check is bound to the proposal digest, points to its original attempt,
and is revalidated before reuse. Changed proposals start fresh reviews. Unknown
or duplicate check IDs and invalid auxiliary citations disable new retention;
any substantive objection immediately routes proposal repair. Completed repairs
still pass the original full-batch and aggregate gates. No citation is silently
removed and no verdict is rewritten to pass. Calls and repairs use the existing
limits; interruption recovery reuses saved responses rather than repeating them.

New prompts also distinguish current feature scope, actual customer requirements,
omission rationale and future decision rules. These are model instructions and
regression targets, not deterministic proof that a model understood the evidence.

An optional `GEMINI_REVIEW_REASONING_EFFORT` override is pinned for review alone;
generation and source-only assessment keep their configured effort. It is an
explicit experiment, not an automatic timeout fallback. The recorded low-effort
probe returned quickly but missed substantive overstatements; the default
therefore remains medium for every reasoning role.

For an explicit synthetic paid run, `python scripts/investigation_smoke.py --output evidence/investigation-prepare.json` prepares and prints the saved session ID. Inspect its actual question, then run the same script with `--session-id ID --answer 'your synthetic answer' --finish --output evidence/investigation-complete.json`. It never overwrites an output. There is no implicit paid call in tests, imports, graph reads, replay, evaluation rendering or export.

### Saved local demonstration

The 19 October completed synthetic run is available on this machine at
`http://127.0.0.1:8003/?session=session_2533aafb1b2442da`. The server uses
`data/runtime/investigation-live-20261019.sqlite`; to reopen it after a restart,
use that database path with the environment above. Source-only exports do not
contain this database or downloaded corpus snapshots.

Open the graph and replay the preparation, research/refinement and answer-update
milestones. The strategy panel exposes the selected action, concise recorded
rationale and alternatives. Research details show the actual queries, passages,
URLs and attribution limits. Pending proposals are separate from the accepted
graph. The pre/post assessment comparison shows the result after one synthetic
answer and explicit Finish, with one selected follow-up left unanswered. Saved
views make no additional model calls. The complete trace and manual audit are
listed in [verification.md](verification.md).

## Data and evidence boundaries

- **Founder evidence:** exact excerpts from the proposal/team materials/interview, always attributed and unverified. Only these can directly change a company condition's support status.
- **Curated RAG:** frozen, versioned public corpus searched using the existing MiniLM/vector adapter. Research does not modify its release or embeddings.
- **Online research:** separate Google Search grounding call, supplied a focused generic query and information need, not the entire founder proposal/transcript. This is a restricted input interface, not a deterministic privacy redactor; the strategy/reviewer still need to keep the two text fields generic. Provider-supported generated segments carry URLs, source IDs, byte offsets, retrieval date and model metadata. These are generated synthesis with grounding links, **not downloaded webpage quotations or independent company verification**. Publication dates remain unknown unless supplied in the content.
- **Interpretations:** provisional mechanisms and opportunities are allowed, with qualifications. Public context may inform a target/condition interpretation but cannot serve as applicant evidence. An unknown or absent fact does not establish an adverse competitive conclusion.
- **Review:** a separate Gemini request checks the proposal against supplied evidence, whole requirement coverage, causal attribution, competitive claims, source applicability and question presuppositions. Its concise verdict and evidence links are saved. This reduces some errors but is not an independent human validation or a guarantee of correctness.

Only segments with valid grounding metadata become citable lookup passages. Ungrounded output stays visibly unsupported. Search suggestions are isolated from the host page; public links require user interaction. Online results remain in the originating session's snapshots and are never silently promoted to the shared corpus.

## Persistence and budgets

Every proposal, structural check, review, accepted revision, strategy, research result and retrieval is saved. Pending graph changes are quarantined: an error/rejection cannot mutate accepted graph state. Retry resumes the saved stage; it does not repeat a successfully checkpointed earlier model result. The original founder answer is persisted before any calls and retains its idempotency key.

`structural_diagnostics.py` collects independent ID, contract-version and
disposition errors in one bounded repair response before the strict state
validator runs. Graph writers receive the existing allowed reason codes and
versioning rules explicitly. The helper neither normalizes a proposal nor
accepts it; `apply_bundle` and evidence review remain authoritative. This addresses
a live failure where three already-present defects consumed two repairs because
the validator exposed only one error at a time. Runtime 1.1.2 pins the clarified
writer prompt for new sessions; request metadata records
`consequential_evidence_v5` and `graph_structure_v1`. Existing histories and
exhausted budgets remain unchanged.

Default per-cycle bounds, configurable in validated runtime fields: 24 model calls (including reviews/search), 2 research actions, 2 retrieval actions, 2 graph refinements and 2 repairs per proposal. A cycle is initial preparation or one saved founder answer. Failure attempts count. Exhausted repair/call budgets preserve an inspectable error and require a new session or explicit finish with gaps; Retry cannot reset the limits. Network-level retries remain bounded by the runtime. If the process dies after the provider returns but before the result is saved, that uncertain request may be repeated and billed; remote exactly-once execution is not claimed.

Research uses the pinned `max_output_tokens` unless `research_max_output_tokens` is explicitly supplied. The effective budget, adapter version and safe provider finish reason are recorded. Incomplete responses are rejected even when they contain some grounding links. The initial adapter's implicit 2,048-token cap was removed after a live incomplete-response failure; the earlier attempt remains in history.

Google runtime version 1.1.1 gives new structured reasoning calls a 24,000-token ceiling, with research explicitly capped at 14,000. A live refinement exhausted the earlier shared 14,000-token allowance after substantial thinking. These are maximum budgets, not target response lengths; existing sessions keep their saved settings.

Reasoning requests carry one deduplicated evidence collection. Reviews receive the complete text of every passage cited by the canonical proposal and graph preview before optional background. Raw grounding offsets, repeated summaries and long redirect URLs remain in saved research and UI views, outside the reasoning payload. Required evidence that exceeds the request bound fails visibly before transport instead of being silently truncated. A refinement consumes newly retrieved context; older sources cited by the accepted graph remain available. This avoids resending every historical lookup as mandatory input on each turn. Context versions and request sizes are recorded alongside model calls.

Context version `consequential_evidence_v6` also shares identical structured
records across previews, review obligations and repair proposals. A request-local
`context_ref` points to the complete object in `context_records`; all obligation
entries, distinct before/after values and exact source quotes remain present.
These are transport references, never graph IDs. The response schema and durable
state format are unchanged. Each repair uses the original proposal's temporary
IDs consistently: an original/canonical bundle comparison must prove the mapping
before references in generated feedback can be rebound. Accepted IDs and source
quotations remain unchanged. Ambiguous mappings fail before a paid request.
Historical passing-review explanations are omitted from repair input; the
current objections and every review obligation remain available, and full
history remains in storage. Encoding checks establish data preservation, not
that the model will interpret every reference correctly.

Use untimed mode for this demo: multiple reasoning/review/search requests can take minutes. Existing elapsed interview budgets still apply before releasing questions; an answer already submitted can still be assessed. Explicit Finish stops without an additional model request and projects the accepted state into the qualitative assessment.

## Consequential review and corrections

New sessions pin `investigation_review_contract: consequential_v1` and
`investigation_requirement_assessment: true`. Sessions
whose saved runtime omits that field retain the original review contract. The
review engine, prompts and UI retain the earlier traces without rewriting their
judgments.

Three independent qualitative axes are displayed: requested evidence coverage,
the direction of the business finding, and interview attention. The founder can
report that pricing has never been tested, leaving payment intent unknown while
the interviewer parks the inquiry and moves on. A concrete negative response can
fully answer a narrowly defined question. Qualitative descriptions can satisfy
qualitative requirements; numerical measurements are not universally required.
Changing interview attention alone does not change evidence sufficiency.

`consequential_review.py` builds deterministic review obligations from the
canonical before/after state. Each changed requirement, target, interpretation,
opportunity field and other consequential record needs its own explicit check.
New claims and corrections also traverse recorded dependencies, including
unchanged downstream assertions. A reviewer must either confirm why an unchanged
assertion remains valid or request its correction. The model still decides what
the evidence means; the dependency traversal cannot discover relationships that
the graph never recorded.

Before the broad review, `requirement_evidence.py` builds a separate request
containing each affected requirement's actual information need and acceptable
evidence forms, exact related source quotes, current/historical flags and raw
applicant material. Proposed coverage, target disposition, graph interpretations
and prior review opinions are excluded. The assessor states the observation
needed, evidence actually present, sufficiency and remaining gap. It can accept
stage-appropriate qualitative or adverse evidence. An explanation that evidence
is absent does not satisfy a requirement for the missing observation itself.

This result is checkpointed before the broader review. A proposed coverage flag
that conflicts with the assessment cannot be accepted, even if the later
reviewer approves. Incomplete/citation-invalid assessments have a bounded
assessor retry; disagreements about meaning repair the proposal. These are
model judgments, not independently verified facts. Within a cycle, a repaired
proposal reuses the saved validated assessment when its source request is
unchanged, including safely rebinding regenerated IDs when the mapping is
unambiguous. Altered contracts/evidence or ambiguous mappings are not treated as
a verified cache match; any fresh assessment remains explicit in the trace.
The separate request adds latency and counts against the same cycle budget.

The runner requires every obligation to be reviewed exactly once with valid
evidence references. It rejects a proposal if a check identifies a substantive
problem or its sufficiency judgment conflicts with a proposed satisfied
requirement, even when the aggregate verdict says accept. Missing checks trigger
bounded review repair only when no substantive objection is already recorded.
Known objections are never discarded to obtain a more favorable review. The
accepted graph stays unchanged until the revised proposal passes.

Obligations and check results are saved for replay. Request context deduplicates
the obligations' exact claim evidence, with current/historical flags, and keeps
one complete proposed-state preview. This increases explicit scrutiny; it does
not guarantee smaller requests, correct model judgments, or independent factual
verification. Failed checks lead to a model-proposed patch; the engine does not
invent replacement facts or silently rewrite stored history.

The paired review fixtures use identical evidence with contrasting proposed
interpretations. Build all ten offline, with no model calls:

```sh
PYTHONPATH=src .venv/bin/python scripts/investigation_review_eval.py \
  --suite paired --output evidence/paired-review-fixtures.json
```

Existing output paths are refused. Explicit `--live --case NAME` runs remain
bounded to four selected cases, with no SDK retries. Each paired case makes
one evidence assessment and one broad review (at most eight requests, two
concurrent cases, 14,000 output tokens per request). Original cases retain
their single-review path and 4,096-token cap. The full paired suite is
offline only. Expected verdicts, obligation checks and evidence-sufficiency
labels are specified before execution; matching them is a development
regression, not a held-out or independently human-rated accuracy benchmark.

## Team integration

| Module | Responsibility |
| --- | --- |
| `investigation_models.py` | Small strategy and review contracts |
| `consequential_review.py` | Pure dependency traversal, explicit review obligations and completeness checks |
| `structural_diagnostics.py` | Bounded, pure structural feedback across independent defects; no coercion or approval |
| `requirement_evidence.py` | Source-only requirement requests, typed sufficiency assessments and coverage consistency checks |
| `investigation_provider.py` + `prompts/investigation_*.txt` | Gemini proposals, strategy and evidence review |
| `web_research.py` | Google Search grounding adapter and session-scoped passages |
| `investigation.py` | Durable orchestration, review gate, budgets and checkpoints |
| `controller.py` / `providers.py` | Small opt-in dispatch, existing API unchanged |
| `evolution.py` / optional static UI | Read-only actions, research, reviews and replay |

The new reasoning adapter still uses the existing validated `UpdateBundle`/`PlanBundle` for graph edits; replacing those with finer semantic operations is a future simplification, not a dependency for running this loop. Stable source/provenance and storage contracts remain reusable. The engine accepts an injected researcher; `InterviewController` and `build_controller` also accept `researcher_factory(runtime)`. The controller accepts provider/retrieval/storage adapters for team-owned implementations. Source exports exclude credentials, databases, downloaded materials and generated evidence. Transfer the frozen corpus release separately using existing integration instructions.

The optional runtime `reviewer_model` selects a model for evidence assessment and review; if omitted, review uses `planner_model`. It is pinned at session creation and never switches automatically. A second request to the same model, or even a different model, is not independent verification of the underlying facts. The selected review model is recorded in call metadata. Use `scripts/investigation_review_eval.py --case ... --model ...` for bounded, explicitly selected regression comparisons; its default mode makes no model calls and existing evidence outputs cannot be overwritten.

New sessions pin a separate `investigation_review_common.txt` instruction set. Reviews inspect server-assigned canonical IDs rather than the graph writer's temporary `new:` references. Fresh reviews omit predecessor verdicts to reduce anchoring; a narrowly scoped citation-format repair retains the feedback needed to repair its own review. Older sessions retain their saved prompt snapshots.

## Verification and limits

See [verification.md](verification.md) and the local `evidence/investigation-*` artifacts for actual results. Offline tests establish orchestration controls, not model quality. Live validation must inspect both execution and semantics: whether research was relevant, a citation supported the whole statement, the question distinguished competing explanations, and rejected overclaims stayed out of accepted state. A graph-versus-transcript baseline and broader reviewer calibration remain future evaluation work.

The completed synthetic live demo exercised initialization, public RAG, web research, reviewed refinement, opening selection, one answer update, follow-up selection and explicit Finish. Its model review still accepted premature requirement closure and a stale capability assertion. The pre/post assessments are projections of the accepted graph, so they can propagate those mistakes. Retain human review of consequential judgments; the saved trace makes the failure cases available for future evaluator development.
