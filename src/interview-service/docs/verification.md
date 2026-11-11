# Verification and remaining prerequisites

Updated with MS3 verification on 9 November 2026 and subsequent UTC 10 November
container, cloud and live checkpoints in the linked follow-up. All applicant examples are synthetic. This document
distinguishes code and data-flow checks from live model judgment quality.
Subsequent prompt changes and additional live/browser checks are not counted until
their evidence is recorded.

The [post-MS2 backlog](post-ms2-backlog.md) records the deficiencies deferred on
19 October and their completion criteria. The 23 October recovery work below
addresses some technical blockers without declaring those criteria complete.
It does not replace the milestone's reproducible data/container setup.

Evidence links below refer to retained local run outputs. These generated files
are ignored by Git and excluded from source-only exports; see [evidence notes](../evidence/README.md)
for regeneration and deliberate inclusion in a team or milestone review.

For the subsequent actual container/PostgreSQL checks, completed private Cloud Run lifecycle/redeployment verification
and new paid Gemini attempts, see [MS3 cloud verification](ms3-cloud-verification.md).
The earlier local-only limitations below describe the first checkpoint.

## MS3 application integration and RAG — 9 November 2026

The latest local interview recovery changes were preserved in the team checkout
before adding the application API bridge. The original 763-test suite passed
there first. After the reservation/report and RAG evaluation additions, **794
interview-component tests passed in 24.92 seconds**. The application API suite
passed **41 tests in 1.13 seconds**, including three tests that run both actual
routers through an injected HTTP transport and separate temporary SQLite stores.
The application score is a stand-in; that cross-service interview uses scripted
reasoning and hash vectors. It establishes lifecycle, exact-text forwarding,
idempotency, stale-revision handling, read-only reporting, and recovery after a
lost committed response. It is not a new Gemini-quality or network deployment
test. No applicant session database was used.

Ruff passed for the component and changed application Python files. The API's
runtime-only frozen dependency installation was checked in an isolated Python
3.12 environment: HTTPX and all eight interview route paths imported successfully.
All 45 package versions in its lockfile were retained; HTTPX moved from development
to runtime dependencies. The dependency suite emits a Starlette/HTTPX deprecation
warning; it did not fail the tests. The API Dockerfile now consumes the lockfile
and includes the gateway modules. Docker was unavailable on this host, so no
container build, shared-Compose run or Postgres cross-service test is claimed.

The separate real-embedding RAG evaluation verified `ms2-local-v2` and indexed
its 199 frozen chunks in a new in-memory SQLite database. Ten predeclared
development queries yielded source Hit@1 **0.900**, Hit@3 **0.900**, Hit@5 **1.000**
and source MRR@5 **0.925**. Labels were frozen before retrieval and misses retained.
The tracked [RAG report](ms3-rag-evaluation.md) includes the actual query/context
trace, provenance and passage-level limitations. It evaluates cached MiniLM
retrieval, not generation, and made no paid calls or source fetches.

Local test outputs are retained as `evidence/ms3-interview-tests-20261109.log` and
`evidence/ms3-application-tests-20261109.log`; full RAG results and registration
are in `evidence/ms3-rag-20261109/run-01/`. Generated evidence stays out of Git;
the small reviewed Markdown RAG report is tracked. See the
[integration runbook](ms3-interview-integration.md) for routes, demo steps and
deployment handoff. Existing runtime 1.1.5 pins, budgets, historical failures
and the live-loop limitations below are unchanged. A new successful full live
Gemini run, deployed connectivity, access controls and cloud evidence remain
outstanding.

## Full-loop recovery diagnosis — 23 October 2026

The user's preserved ShiftLedger session `session_f056e064a05f4c6f` stopped at
r23 before any proposed graph was accepted. Its first generation and source-only
assessment succeeded; review then failed with HTTP 504/429 before succeeding at
100.6 seconds. That review rejected partial coverage of post-pilot renewal:
trial pricing and first-invoice payment did not establish renewal intent.
Three subsequent repair-generation attempts failed with HTTP 504, HTTP 429 and
a read timeout. This is a mixture of service/transport failures and a substantive
proposal rejection, not evidence that local execution cannot access Gemini.

The review request was approximately 92 KB and the repair request 153 KB. Size
and duplicated context are plausible contributors, not proven sole causes of
Google errors. The old runtime selected 3.8 Flash with a 90-second timeout and
up to two SDK attempts. Runtime 1.1.3 selects 3.5 Flash explicitly for new
sessions and allows one attempt with a 180-second transport timeout. It does not
migrate saved runtime snapshots or promise a total preparation duration.

Google documents HTTP 429 as potentially either quota exhaustion or shared
capacity overload, and HTTP 504 as a request missing its deadline. These codes
alone do not establish depleted course credits or a particular model failure
mechanism. See the [official API error guide](https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/models/api-errors).

The repair guidance also confused two labels: source-only sufficiency
`unavailable` can describe an absent observation, whereas persisted coverage
`unavailable` requires an attributed absence/inability/decline. New prompts and
request contracts preserve `unexplored` for an unasked/unreported topic. The
existing evidence, reference, closure and review gates remain in force.

Reconstructing the same frozen calls with the revised context reduced review
input from 92,282 to 76,115 characters (17.5%) and repair input from 153,039 to
85,279 (44.3%). All 41 review obligations and their exact evidence remained.
Twenty-three unaccepted graph IDs were consistently rebound to the original
temporary namespace using the proven original/canonical bundle mapping. A
separate fake-transport audit decoded the full shared-record payload and checked
equality, including distinct before/after versions and exact source text. These
checks establish preservation, not improved model judgment or latency by
themselves.

The new safe diagnostics retain transport exception class, configured limits,
and bounded provider reason/retry/request identifiers when supplied. They do not
infer actual SDK attempts or preserve raw error bodies. UI progress distinguishes
graph repair from initial reading. **Twelve isolated browser checks passed**
without real API/provider calls; see
`evidence/ui-progress-20261023/offline-repair-02/summary.json`.

The original state hash, call history, fixed synthetic case and founder fact
sheet are preserved under `evidence/full-loop-recovery-20261023/`. Fresh live
results must be recorded separately before claiming that the full loop passes.

The first fresh run, `session_97d271efa23d42bc`, reached r12. Gemini 3.5 at
medium effort returned initialization in 60.2 seconds, corrected a non-contiguous
quote in 48.8 seconds, and completed source-only assessment in 26.5 seconds.
Its 44-obligation review still returned HTTP 504 after 177.8 seconds on an 84 KB
request. No graph was accepted. Smaller requests and a longer deadline alone
therefore did not resolve the full loop.

A separate one-call experiment reviewed that exact quarantined proposal at low
effort in 28.6 seconds, returning all 44 checks with an accept verdict. The
interview, runtime and budget were unchanged. An independent manual audit still
found causal overstatement and unsupported capability descriptions. This probe
is a transport success and a failed semantic control; low review effort was not
made the default. Its input/output/hash records and audit are in
`review-low-probe-01/` beneath the recovery evidence directory. Initial automated
approval review could not establish authorization; resubmission supplied the
human's explicit live-test request and confirmed the synthetic input, and the
one-call experiment was approved before execution.

A separate medium-effort batch probe returned twelve checks in 29.0 seconds.
The live runtime 1.1.4 run, `session_6987a93ff132405f`, then completed its first
four review batches in 33.4, 36.7, 46.5 and 52.6 seconds. Review rejected five
unsupported partial-coverage findings. A 63.7-second generation repaired them
to `unexplored`; the source-only assessment was reused only after its exact
request fingerprint matched. Three repaired-proposal batches completed in
26.8, 38.3 and 44.3 seconds. The final eight-obligation batch twice returned
HTTP 504 after approximately 178 seconds. Completed batches remained saved.

Inspection of installed `google-genai` 1.75.0 showed that the configured timeout
also populates `X-Server-Timeout`; it is not solely a client waiting limit.
An isolated copy of the failed batch, changing only the deadline to 300 seconds,
returned in 37.5 seconds and passed its contract checks. Because this is below
180 seconds, the experiment does not establish that a longer deadline fixes
the problem. The same-size request had previously succeeded and failed; service
variability or model-generation variability remains unresolved. The probe did
not change interview state, prompts, budgets or acceptance. Records are in
`review-deadline-probe-01/` and `sdk-deadline-audit.json` beneath the recovery
directory. The normal saved interview must pass its own remaining stages.

A subsequent normal retry, under the unchanged 180-second runtime, completed
the final batch. Hash comparison confirms its first three completed batch
responses were reused unchanged. The repaired initial graph was accepted at
r44. Semantic RAG retrieval, public research and reviewed context refinement
then completed; a changed-contract-version error was also rejected and repaired
before refinement acceptance at r86. The run stopped at r90 with **24/24
preparation-cycle calls used**, before review of its generated opening strategy. Its three targets,
eleven attributed claims and two context lookups remain inspectable. No opening
question, founder answer or pre/post evaluation was released. This is successful
repair and recovery evidence, **not a complete preparation or interview pass**.
See `batched-run-endpoint.json`, `before-batch-resume.json` and
`after-batch-resume.json` in the recovery evidence directory.

The preceding batch/scope checkpoint passed 741 offline tests and thirteen
isolated browser groups. The **final frozen runtime 1.1.5 source passed 763 tests
in 23.49 seconds; Ruff was clean**. The recorded [test log](../evidence/full-loop-recovery-20261023/pytest-final-frozen-01.log)
is separate from the live execution evidence. **Fifteen isolated browser groups
passed**, including exhausted-budget controls, with zero real API calls, provider
calls or external requests; see the [browser summary](../evidence/ui-progress-20261023/offline-budget-02/summary.json).

Runtime 1.1.5 enables direct initial refinement after the required research
attempt and public corpus lookup have produced unreviewed public context.
Offline complete-loop comparisons save two calls in either collection order;
Gemini still writes the refinement and every applicable assessment/review gate
runs. The limit remains **24 calls per cycle**: preparation is cycle zero, a
new saved founder answer starts a new cycle, and retrying never resets a cycle.
The controller records this required route explicitly, without calling it a
model-selected strategy. Historical sessions are not migrated.

The fresh 1.1.5 session, `session_85210b2449054ef7`, stopped at **r42** in
`investigate_review`, with **13/24 preparation-cycle calls used**. Its first
initialization returned HTTP 429 (`RESOURCE_EXHAUSTED`) in 90.38 seconds. One
explicit bounded resume then generated a proposal whose 21 new entity IDs
lacked the required `new:` prefix; the normal structural repair corrected them.
At r29, review rejected invented existing assets and four unsupported partial
requirement-coverage findings. The repaired proposal at r41 removed those asset
claims and the four coverage conflicts, as confirmed by a read-only audit.

The repaired proposal's first two review batches completed in 28.6 and 46.2
seconds and remain saved. Its third batch (index 2 of 5) returned HTTP 504 after
**178.20 seconds** on a **67,721-character request**. This was a transport stop,
not exhaustion of the cycle budget. No graph was accepted, and this run reached
no opening question, research/RAG, founder answer or evaluation. The direct
initial-refinement route therefore remains verified offline only; this run did
not reach it. Paid testing stopped at this checkpoint without resetting limits
or accepting the incomplete review. HTTP 429 alone does not establish quota
versus shared-capacity exhaustion, and this 504 does not identify a single cause.

The first attempt, bounded resume, immutable snapshots and semantic audit are
under `evidence/full-loop-recovery-20261023/`: `prepare-direct-context-01.log`,
`prepare-direct-context-resume-01.log`, `live-direct-context-run/` and
`runtime-1.1.5-readonly-audit.json`. The next proposed work in
[POST-06](post-ms2-backlog.md#post-06--review-latency-service-recovery-and-cost-observability)
is operation-specific ID schemas, smaller review contexts with evidence
preservation checks, and measured bounded backoff/queueing. Those changes are
not implemented or validated by this checkpoint.

New prompt wording clarifies that a batch verdict concerns its assigned
obligations, while the complete graph remains available for contradictions
affecting them. Saved sessions retain their original prompt snapshots; this
wording is not retroactively part of the 1.1.4 run. Semantic limitations remain:
unsupported assistance intensity, an assumption that repeatability requires
zero-touch delivery, and overly narrow value criteria appeared in inspected
proposals. Earlier accepted traces also contained premature coverage/closure,
causal overstatement and stale dependent capability descriptions. Exact quotes,
complete checks and a source-only assessor do not prove entailment or independent
verification. Faster or smaller requests do not establish better judgment;
a complete current-runtime live preparation/interview pass and broader human
evaluation remain outstanding.

## Focused proposal question map — 23 October 2026

The separate question-map service completed one live Vertex Gemini 3.5 Flash
request in **7.95 seconds**, producing **five questions, three provisional
hypotheses and five exact proposal quotes** for fictional ShiftLedger. The
saved result passed schema, identifier/reference and exact-quote checks.
Its request contained 1,362 material characters and used 2,474 total tokens;
there were no automatic retries or provider substitutions. This single observed
latency is not a service guarantee. Input, output, metadata and failure records
are persisted separately from interview sessions.

The actual local browser restored the saved live result and displayed the
questions, graph links and inspector without another model call. **58 focused
Python tests** passed across the new service/API, integration and export seams.
The isolated browser checks cover graph selection, safe text, read-only restore,
error handling and mobile layout. Evidence:
`evidence/question-map-20261023/live-result-01.json` and
`evidence/question-map-browser-20261023/summary.json`.

This is a proposal-only draft path: no RAG, public research, independent evidence
assessment, iterative answer updates or venture evaluation runs here. Exact
quoting does not establish semantic correctness. It preserves the full engine's
review gates and does **not** turn the earlier full-interview failures into a
pass. Shareable renders are saved under `evidence/question-map-20261023/share/`.

## Preparation progress UI — 23 October 2026

Normal preparation and answer processing now show neutral saved-stage progress.
Recorded failures retain red error styling; a reopened processing session offers
explicit recovery without claiming that the original worker has stopped. GET
polling continues while a request is pending, with revision/session guards,
single-flight reads and preservation of answer drafts and open reviewer details.
Versioned asset URLs prevent an older cached script from overriding the new UI.

**Nine isolated browser scenarios passed**, including desktop/mobile rendering,
stage changes during a held request, actual error styling, legacy/unknown stages,
out-of-order replies, delayed startup restoration and durable answer receipts.
The synthetic harness made zero real API, provider or external requests. **27
focused integration/export tests**, JavaScript syntax and changed Python-file
lint checks also passed. Browser evidence:
`evidence/ui-progress-20261023/offline-fixtures-02/summary.json`.

The existing live browser session independently stopped at revision 11 with a
Google HTTP 429 review error. A separate read-only view confirmed the updated
UI shows that real error and its last saved review stage. The UI work did not
restart the backend, resubmit preparation, retry a provider request or edit saved
interview state. The record/hash checkpoint is
`evidence/ui-progress-20261023/final-checkpoint.json`. This is UI verification,
not a successful new live-interview test or a resolution of the provider error.

## Tracked corpus resources — 20 October 2026

The public-source catalog and six project-authored guidance cards now ship under
`resources/corpus/`. Docker, runtime resolution and the source exporter use that
tracked directory. Downloaded sources, frozen releases, caches and session state
remain outside Git; default legacy `data/` copies cannot override tracked inputs.
Explicit external paths and legacy roots remain supported.

A temporary checkout extracted with `git archive` from the staged team tree
contained no component `data/` or `evidence/` directory. Its own source passed
**652 tests**, Ruff and `uv lock --check --offline`, reusing the previously
installed locked Python 3.10.14 environment. This was a Git-only source check,
not another fresh dependency installation. New regressions verify Docker COPY
inputs, resource precedence, exporter inclusion, unchanged frozen-release bytes,
and a network-denied scripted Prepare → Start → answer → Finish flow with graph,
replay and pre/post/comparison evaluation. Local records:
`evidence/resource-packaging-01/clean-validation.json` and
`evidence/resource-packaging-01/git-only-snapshot.json`.

The existing `ms2-local-v2` release also verified without mutation: 20 originals,
6 cards, 199 chunks, digest
`7902fd94e78fde13c9be87fcebae292600300d53127d27f1fef3b0cadd203c74`.
No source fetches or paid model calls ran. Docker is unavailable on this host;
image build, current collection, pgvector and Compose execution remain pending.
These checks resolve the missing tracked build-input dependency, not the deferred
live judgment deficiencies or the external assets needed for exact frozen replay.

## MS2 pre-push checks — 19 October 2026

A new virtual environment and empty package cache installed the locked
all-extras/dev dependencies with Python 3.10.14 on macOS. The editable import
resolved to the team component; **639 tests**, Ruff, dependency consistency and
an offline lock check passed. The original environment and team-tracked source
were unchanged by validation. This closes the earlier dependency-installation
check, but tests used ignored authored asset sidecars and do not establish a
standalone fresh Git clone or Docker execution. Proof:
`evidence/prepush-ms2-02/validation-summary.json`.

A fresh no-LLM local-stage run passed **3 RAG examples, 10 corpus checks,
11 interview checks and 12 contrast checks**, using real cached MiniLM and the
frozen `ms2-local-v2` release (199 chunks). Six synthetic finished interviews
have pre/post/comparison evaluations; four branches have eight checked evolution
views. There were no paid calls or source fetches, and the run used its own new
SQLite database. Two startup environment failures were retained before the
successful source/cache configuration. Proof:
`evidence/prepush-ms2-02/local-stage/prepush-proof.json`.

The [MS2 checklist](ms2-demo-checklist.md) maps this proof to the rubric and the
teammate's repository/Docker work. Docker remains unavailable on this host;
external asset delivery, Compose/VM execution and the selected container data
version remain integration checks. Advanced live-loop deficiencies remain
explicitly deferred; this rehearsal does not change either failed live result.

## Full interview integration attempt — 19 October 2026

The fresh session `session_61752a9c428d4fa0` used live Vertex Gemini 3.5 Flash,
real frozen MiniLM RAG and Google Search. A fixed synthetic founder fact sheet
was saved before the first answer. It reached explicit Finish at revision 119
with 31 saved model-call records, two questions, two answers and **only one
assessed answer**. This is a failed full-interview integration attempt, not a
complete pass. The second answer remains visibly unassessed in the final
evaluation. No exhausted budget was reset and no rejected state was accepted.

Observed sequence:

- Preparation review at r57 rejected upgrading competitive comparison coverage
  from public context; repaired refinement accepted at r65 retained unexplored
  company evidence and unknown differentiation. Pre-evaluation froze at r73.
- First-answer review at r85 rejected a sufficiency mismatch; r94 required
  explicit retention judgments for unchanged dependencies. The repaired update
  at r98 propagated a denied robust matching capability into the opportunity,
  execution interpretation and criterion summaries. Customer value stayed unknown.
- Strategy at r105 shifted to customization and component reuse; question r106
  allowed qualitative evidence without requiring formal timesheets.
- Second-answer proposals failed at r111, r114 and r117 for new-ID format,
  unversioned contract changes and an invalid parking reason. All three defects
  were already present in the first proposal. Fail-first feedback consumed the
  repair limit one defect at a time; processing stopped at r118.
- Explicit Finish at r119 made no additional model call and retained the
  unassessed second answer as a gap rather than infer findings from it.

The [preparation walkthrough](full-live-preparation-walkthrough.md) shows the
actual rejected update and repair. Local immutable snapshots, per-step exports,
founder facts, logs and the independent semantic audit are under
`evidence/full-live-integration/`. The source checkpoint is
`dist/interviewer-full-live-checkpoint-v17.zip`.

The independent audit still found overstated public-context descriptions,
an inferred dependency on a quote-calculation engine, and a causal ambiguity in
the next question's answer distinction. Passing review does not establish
entailment. A source-only assessment can also be too conservative about legitimate
external comparative analysis. These limitations remain visible in the audit.

The updated walkthrough/export/project-selection tooling passed **619 offline
tests** and Ruff. The relocated `src/interview-service` component also passed
619 tests with its own source on `PYTHONPATH`; its authored assets were supplied
as ignored local sidecars. This does not establish a fresh Git clone or Docker
deployment: external asset provisioning and shared Compose integration remain
outstanding. No commit, push or PR was made during that earlier validation.

## Aggregate structural repair feedback — 19 October 2026

The failed second answer above exposed a repair-feedback problem: independent
format defects were returned one at a time even though all were already present.
A pure preflight now reports bounded ID, contract-version and disposition issues
together. The authoritative state validator, semantic reviewer, repair limits
and call budgets remain unchanged. Diagnostic paths suppress proposal prose;
the preflight neither edits proposals nor accepts them.

New sessions pin runtime `1.1.2`, context `consequential_evidence_v5` and graph
writer rules `graph_structure_v1`. Existing sessions keep their original pins.

| Check | Actual result | Local evidence |
|---|---|---|
| Full offline suite | **639 passed**; Ruff clean | `evidence/full-live-integration-rerun-02/tests-structural-fix-01.txt`, `lint-structural-fix-01.txt` |
| Replay of ten saved graph proposals | No false positives on five valid proposals; all three error categories from r110 reported together | `evidence/full-live-integration-rerun-02/historical-diagnostics-replay.json` |
| Relocated headless v18 export | **638 passed, one UI-only test skipped** | `evidence/full-live-integration-rerun-02/tests-headless-v18.txt` |
| Team component relocation | **639 passed**, own component import path verified; dependencies reused and authored assets provided as ignored sidecars | `evidence/full-live-integration/team-prep/review-manifest-02.json` |

Source checkpoints: `dist/interviewer-structural-feedback-v18.zip` and
`dist/interviewer-structural-headless-v18.zip`. These checks establish the
feedback and integration behavior; they do not establish live judgment quality.

## Fresh live retest after structural feedback — 19 October 2026

Session `session_758c729af22b4d3f` used the same fixed synthetic application and
facts, live Vertex Gemini 3.5 Flash, frozen MiniLM corpus and Google Search.
It pinned the new runtime/context above and unchanged repair/call budgets.
It stopped during preparation at **r69**, with **19 saved call records**,
**70 snapshots**, no opening question, no founder answers and no pre/post
assessment. It is **not a complete interview pass**. The earlier finished but
partially assessed interview remains separately preserved above.

| Revision | Recorded result |
|---|---|
| r9, r20 | Two review calls failed with HTTP 504. Explicit retries resumed the saved stage; budgets and history were not reset. |
| r12 → r23 → r24 | Review rejected unsupported market claims. Gemini removed the localization claim and qualified pressure/lost-bid hypotheses; the revised initial graph was accepted. |
| r32 | Actual local RAG returned generic SaaS passages. Gemini recognized they did not answer the CNC workflow question. |
| r39 → r44 | Model-selected competitor research completed with Google-grounded context. |
| r54 → r58 → r61 | Refinement proposed partial comparative coverage. The source-only assessor, which did not receive public passages, judged it unavailable; broader review required changes and explicit dependency-retention judgments. Nothing was committed. |
| r64 → r65 | Repair copied eight canonical node/edge IDs from the unaccepted preview; aggregate diagnostics rejected all eight together. |
| r67 → r68 → r69 | IDs were repaired, but an unavailable requirement had no attributed evidence link. Final validation rejected it and the repair limit stopped preparation. |

The accepted venture, targets, criteria and context at r69 are exactly those
accepted at r24. Research and rejected proposals remain inspectable; they did
not silently enter the accepted graph. All failed calls and attempts are
retained under `evidence/full-live-integration-rerun-02/`.

The read-only audit identifies three unresolved design issues:

1. **Repair context exposes two ID namespaces.** The pending bundle retains
   temporary `new:` IDs, but review obligations expose canonical IDs from its
   uncommitted preview. The next proposal copied those exact IDs. This is a
   concrete context hazard consistent with the failure, not proof of the model's
   internal cause. Repairs should receive one coherent namespace without
   rewriting accepted IDs or silently accepting invalid proposals.
2. **Aggregate diagnostics do not yet cover every authority check.** The empty
   evidence-link defect already existed in r64 but was hidden behind ID errors.
   The final state validator correctly caught it at r68. Extend bounded feedback
   for evidence-required statuses while preserving the authoritative gate.
3. **Evidence eligibility must follow the requirement.** Public feature analysis
   can legitimately inform a competitor-comparison requirement; it cannot show
   that buyers prefer this venture. The source-only assessor currently cannot
   see that public comparison, and its wording adds buyer feedback to a contract
   that allows alternative evidence forms. Separate these contracts and provide
   eligible, attributed context without showing the proposed coverage label.

Judgment concerns also remain: the accepted initial opportunity still describes
an unsupported multi-format reusable database engine, and the rejected public
refinement overgeneralizes vendor features into an industry baseline. The latter
was not accepted. A passed model review is not evidence of semantic correctness.

Full graph reviews are slower than strategy reviews and two exceeded the service
deadline. Similar-sized reviews both failed and succeeded, so payload size alone
is not an established cause. Test stage-specific deadlines and remove duplicate
context in a new pinned configuration; preserve all evidence and obligations.
Do not raise budgets or weaken gates merely to obtain a green demonstration.

Read-only browser verification passed **11 blocked-preparation UI checks**,
including historical rejection/repair, actual RAG and search context, explicit
missing evaluations and desktop/mobile error visibility. All 70 saved revisions
and 19 call records were unchanged; zero write or provider requests were issued.
The result explicitly records `integration_complete:false`
(`evidence/full-live-integration-rerun-02/browser-blocked/verification.json`).
The earlier finished run separately passed 12 UI checks while preserving its
unassessed-answer gap and the same incomplete integration result.

The current local server was refreshed after all mutations stopped. Hashes of
all six saved sessions and all 360 history rows remained unchanged
(`server-before.json`, `server-after.json`). No further paid rerun was started.

## Consequential evidence review checkpoint — 19 October 2026

Implemented three separate axes (evidence coverage, business finding, interview
attention), per-change review obligations, dependency checks after corrections,
and an evidence-first requirement assessment that does not see proposed closure
labels. The engine saves that assessment before broad review, blocks conflicting
coverage, and reuses validated assessments for unchanged, unambiguously matched
inputs within a cycle. Archived quotes remain historical; repairs target current
interpretations. Modules and integration flags are in [investigation.md](investigation.md).

| Check | Actual result | Evidence |
|---|---|---|
| Full offline suite | **599 passed** | [`tests-consequential-final-05.txt`](../evidence/tests-consequential-final-05.txt) |
| Relocated headless source | **598 passed, one UI-only test skipped**; installed dependencies reused, source copied to a separate temporary directory | [`tests-consequential-headless-03.txt`](../evidence/tests-consequential-headless-03.txt), [`hash manifest`](../evidence/consequential-headless-03.json) |
| Static Python checks | Passed | [`lint-consequential-final-05.txt`](../evidence/lint-consequential-final-05.txt) |
| UI source-assessment checks | **11 offline DOM checks** and **13 real-browser checks** with explicitly synthetic GET projections; no writes or model calls | [`DOM checks`](../evidence/ui-dimensions-final-05.txt), [`browser checks/screenshots`](../evidence/consequential-browser-04/verification.json) |
| Paired fixtures | Ten cases / five pairs: unavailable pricing vs false closure, corrected capability vs stale opportunity, adverse price response vs unknown, qualitative workflow vs unnecessary metrics, causal uncertainty vs unsupported attribution | [`frozen cases`](../evidence/consequential-paired-fixtures-02.json) |
| First four live reviews, before separate assessor | Four requests completed; **1/4 complete passes**, including a real premature-closure miss and a historical-claim retention bug. Preserved as failures | [`live-01`](../evidence/consequential-paired-live-01.json) |
| Four live cases with source-only assessment | Eight requests completed; **4/4 assessor labels**, **3/4 raw review verdicts**, **2/4 complete preregistered passes** | [`live-02`](../evidence/consequential-paired-live-02.json), [`manual/gate audit`](../evidence/consequential-paired-live-02-audit.json) |
| Additional adverse/qualitative controls | Four requests completed; **2/2 complete passes**. A buyer refusal sufficiently described the scoped price response; a workflow description required no timing metrics | [`positive controls`](../evidence/consequential-positive-live-01.json) |
| Existing live interview after server refresh | Original session remains at revision 76 with 77 snapshots and 19 calls. Persisted history and investigation digests match the earlier browser audit; new rules are for new sessions | [`server verification`](../evidence/consequential-server-after.json) |
| Saved live interview browser compatibility | Nine read-only checks passed on the unchanged legacy session; no writes or new model calls | [`legacy browser`](../evidence/consequential-legacy-live-browser-01/verification.json) |

**Remaining judgment limitations:** the broad reviewer still accepted the false
pricing closure in live-02, even though the source-only assessor correctly said
that a buyer response was unavailable. The independent comparison and the
reviewer's own sufficiency mismatch both require proposal repair; no acceptance
is allowed by the engine. The correctly propagated capability case was
semantically sound but cited a superseded claim alongside current evidence for
a current requirement. That result requires bounded review/citation repair,
not acceptance. The stale opportunity case correctly rejected all three
engine-dependent fields. The audit leaves these misses visible.

The initial live-02 artifact's `effective_actual` reports only the assessment
conflict projection; it incorrectly labels the citation-invalid capability case
as effectively accepted. The separate audit records the full engine result:
**3/4 gate expectations matched, one review repair required**. The evaluation
runner now distinguishes `review_repair_required` from acceptance. Original
artifacts are not overwritten or retroactively relabeled.

These are known synthetic development cases, including prompt examples, not
held-out accuracy measurements or proof of broad interview reliability. This
iteration made 16 bounded synthetic Gemini requests in total; it did not rerun
a full paid interview. The saved earlier full interview remains a legacy trace.
Dependency checks cover recorded links; missing relationships and correlated
model errors remain possible. A blocked review preserves accepted state and
explicit gaps; it does not produce a fabricated replacement interpretation.

Incremental source checkpoints are v14 and v15; final full/headless source
exports are v16. Export manifests exclude credentials, runtime databases,
downloaded corpus files and generated evidence. Review evidence separately
before sharing. Earlier failures, checkpoints and histories are retained.

## Investigation engine checkpoint — 19 October 2026

The opt-in engine and source boundaries are described in [investigation.md](investigation.md). These results supersede earlier test counts only for the new engine checkpoint; earlier runs and failures remain retained.

| Check | Actual result | Evidence |
|---|---|---|
| Complete offline suite | 460 passed; scripted provider tests are controls, not a semantic-quality benchmark | `evidence/tests-investigation-final-05.txt` |
| Relocated headless export | 459 passed, one UI-only test skipped, using the exported v12 source in a separate temporary directory | `evidence/handoff-tests-investigation-v12.txt`, `evidence/headless-investigation-v12.json` |
| Investigation browser fixture | 10 checks passed, including pending/error visibility and isolation of untrusted search HTML; zero model calls | `evidence/investigation-browser/verification.json` |
| First real investigation UI | 5 checks passed, 3 research-specific checks not recorded because Gemini selected a direct founder question; revision 22 and all 23 history snapshots stayed unchanged | `evidence/investigation-live-browser-01/verification.json` |
| Initial live investigation cycle | Initial interpretation → review → model-selected opening completed after structural repair and two service-error retries; this run did **not** exercise online research or RAG | `evidence/investigation-live-prepare-01.json` through `-03.json` |
| Four selected reviewer cases | One completed review correctly rejected causal overreach; three calls returned service/client errors and supplied no verdict. This is **not** a 1/4 semantic-accuracy result | `evidence/investigation-review-eval-01.json`, `evidence/investigation-review-eval-01-summary.json` |
| Two focused reviewer regressions | Gemini 3.5 completed both: rejected unsupported staffing/effort causality and accepted a properly provisional reuse hypothesis. These are known development cases, not held-out evidence of general accuracy | `evidence/investigation-review-eval-02.json` |
| Service diagnostic | A tiny request returned HTTP 504; the full strategy response schema then succeeded. Gemini 3.5 Flash compatibility probe also succeeded; this does not establish general reliability | `evidence/investigation-provider-diagnostic-01.json`, `evidence/investigation-model-35-probe.json` |
| Real research recovery | Same saved session completed local RAG and Google-grounded research with 24 passages after an incomplete search response. Refinement then hit reviewer-context and output-limit problems; no complete-interview claim applies to this checkpoint | `evidence/investigation-live-prepare-05.json`, `evidence/investigation-live-prepare-06.json` |
| Complete fresh investigation loop | Gemini 3.5 Flash initialized and reviewed the graph, used three MiniLM corpus passages and 14 grounded web passages from 12 sources, refined the graph, chose an opening, reviewed one synthetic answer and chose a follow-up. Explicit Finish saved pre/post assessments and comparison. All 10 execution checks passed; 19 provider-call records and 77 saved revisions were retained | `evidence/investigation-live-prepare-08.json`, `evidence/investigation-live-complete-01.json` |
| Completed investigation browser | All 9 checks passed, with real research/source context, sandboxed Search Suggestions, pending-proposal isolation, accepted graph changes, model-selected strategy, replay and desktop/mobile inspection. No writes, off-origin requests or browser errors; all 77 revisions and 19 call records unchanged | `evidence/investigation-live-browser-04/verification.json` and adjacent screenshots |

The completed fresh run is `session_2533aafb1b2442da`, finished at revision 76. It includes structural repairs during initialization and answer update; it was not a first-proposal success. One founder answer was submitted, followed by an explicit Finish with a follow-up still unanswered. It does not establish that every inquiry was resolved. Recorded provider latency summed to about nine minutes across preparation and the answer cycle; use an untimed demonstration. The transcript counter counts two questions released, not two founder answers.

Manual inspection of the completed run found that uncertainty about payment intent and the cause of faster deployment generally remained in explanatory prose. However, the model still marked some unmet requirements as captured and closed their targets. The post-assessment consequently labels the customer-value/payment target sufficiently addressed; a separate stale-evidence guard correctly downgrades the delivery target to partly addressed. An unsupported reusable-engine capability remained in the structured opportunity after the founder explicitly denied it. The follow-up also generalized one competitor's documented functionality to another competitor without adequate cited support. These are semantic failures, despite passing reference checks and a separate model review. The exact initial and final audits are retained in `evidence/investigation-semantic-audit-08.json` and `evidence/investigation-semantic-audit-final-01.json`. Treat this as a runnable investigation demo with inspectable judgments, not a validated autonomous evaluator.

The first model review still accepted unsupported qualitative scope (such as “substantial” effort from a workflow description) and treated untested willingness to pay as challenged. The current initialization/review prompts explicitly distinguish whole-proposition support and absence of evidence from contradictory evidence; those changes alone are not proof of better general judgment. A larger independently annotated evaluation and a graph-versus-transcript comparison remain outstanding.

The later 3.5 preparation also passed an incorrect staffing-cause inference and nominal staff-week arithmetic, unsupported industry and opportunity claims, and inferred pilot status. The exact audit is retained in `evidence/investigation-semantic-audit-05.json`. The failed refinement revealed a separate implementation defect: the reviewer could receive a shortened evidence list that omitted a passage actually cited by the proposal. Repairs must address that context defect as well as the model's judgment; a citation ID merely existing does not establish that its text entails a claim.

The context defect is now covered by independent tests: all cited text is mandatory, including passages beyond the previous optional list limit; private/foreign-session sources remain excluded. A frozen refinement request shrank from 225,829 to 105,717 characters while retaining all 27 current passages (`evidence/investigation-context-size-before.json`, `-after.json`). The older run still exhausted its repair budget because its pinned review instructions repeated generation-time ID rules. It remains blocked at revision 65 (`evidence/investigation-live-prepare-07.json`), rather than having its budget or history rewritten. New sessions use a separate pinned reviewer common prompt and omit predecessor verdicts from fresh reviews.

Initial preparation now has an explicit configurable product requirement to attempt a public corpus lookup and targeted web research, with model-chosen queries and reviewed graph refinement before the opening question. That requirement was added after the first model legitimately chose a direct question. Later-turn search remains discretionary. Existing sessions keep their original snapshots; no old result was relabeled as a researched interview.

Google service failures are preserved separately from proposal rejection. Search grounding is generated supported context, not source-page download or independent company verification. No container/GCP hosting result is implied by these local tests. No Git commit or push was performed during those earlier investigation checks.

## Earlier baseline checks

| Check | Actual result | Evidence |
|---|---|---|
| Locked Python environment | Installed successfully with uv; frozen offline sync also succeeded | `pyproject.toml`, `uv.lock` |
| Automated tests | 303 passed in 11.62s, including provider contracts, scoped citation context, validation recovery, smoke verification and saved views | [`tests-gemini-transfer-final.txt`](../evidence/tests-gemini-transfer-final.txt) |
| Relocated headless source export | 302 passed, one UI-only check intentionally skipped, from a separate temporary headless source directory using installed dependencies; source-code hashes retained | [`handoff-tests-v8.txt`](../evidence/handoff-tests-v8.txt), [`headless-transfer-v8.json`](../evidence/headless-transfer-v8.json) |
| Python wheel portability | Built offline; prepared an interview using the wheel with external assets and separate writable data | [`integration-verification.json`](../evidence/integration-verification.json) |
| Static Python checks | Passed at the same confirmed checkpoint | [`lint-gemini-transfer-final.txt`](../evidence/lint-gemini-transfer-final.txt) |
| Actual source collection | 20/20 originals fetched and parsed; two transcript windows reapplied to the same fetched bytes before freezing | [`source-manifest.json`](../evidence/corpus-v2/source-manifest.json) |
| Selected source ingestion | 193 original passages + 6 separately labeled team cards | [`local-stage-v2/summary.json`](../evidence/local-stage-v2/summary.json) |
| Real semantic embeddings | Pinned MiniLM, 384 dimensions, SQLite vector search; actual original HW01 passages returned | [`semantic_retrieval.json`](../evidence/semantic_retrieval.json) |
| Frozen corpus and explicit RAG demo | `ms2-local-v2`, 20 originals + 6 cards, 199 chunks; all three real semantic query-to-context examples passed with exact release ID/digest | [`local-stage-v2/rag.json`](../evidence/local-stage-v2/rag.json), `data/releases/ms2-local-v2.json` |
| Broad corpus development checks | 10/10 top-five passage checks passed without expected-source prefilters; expected passage in top three for 8/10 cases | [`corpus-checks.json`](../evidence/local-stage-v2/corpus-checks.json) |
| Combined local stage | Real MiniLM retrieval, 10/10 corpus development checks, 11/11 interview checks and 12/12 contrast checks passed; eight exact before/after evolution exports retained | [`evolution-local-stage/summary.json`](../evidence/evolution-local-stage/summary.json), [`contrast.json`](../evidence/evolution-local-stage/contrast.json), [`evolution snapshots`](../evidence/evolution-local-stage/evolution/) |
| Interview branch demonstrations | 6/6 expected checks; positive, negative, unavailable, correction/reopen, preclinical, hardware | [`demo/run_summary.json`](../evidence/demo/run_summary.json) |
| Two-profile controller | Both run; completed generic demonstration released six questions; canonical evidence unchanged by offline re-projection | [`generic_complete.json`](../evidence/demo/generic_complete.json), [`profile_reprojection.json`](../evidence/demo/profile_reprojection.json) |
| Fixed-checklist comparison | Two cases, same facts/profile/four-turn budget; equal aggregate coverage, different question order | [`comparison.json`](../evidence/comparison.json) |
| Browser | Prepare → pre-evaluation → Start → answer → refresh → finish → post-evaluation/comparison → downloads; four evaluation, four explanation and three graph-stage checks preserve drafts/revisions/model-call count; historical graph/focus/RAG/export and desktop/mobile checked | [`browser_smoke.json`](../evidence/browser_smoke.json), [`screenshots`](../evidence/screenshots/) |
| Evolution browser | 17/17 scripted checks passed: branches, historical stages, replay, live follow, cancellation when pinning history, stable layout, strategy/change views, focus/export and draft preservation | [`evolution-browser/verification.json`](../evidence/evolution-browser/verification.json), [`evolution screenshots`](../evidence/evolution-browser/) |
| Recovery browser | 10/10 demo checks passed, including deferred preparation, lost responses, stable answer IDs, two-tab draft preservation and ignoring stale polls after New interview; two boundaries explicitly mocked | [`recovery-browser-final/verification.json`](../evidence/recovery-browser-final/verification.json) |
| Qualitative evaluation layer | Frozen pre-start baseline, completion snapshot, evidence and contract changes, unknown/negative/corrected cases, incomplete preparation and unassessed-answer handling; no extra model calls | [`evaluations-verification.json`](../evidence/evaluations-verification.json), `tests/test_evaluation.py`, `tests/test_evaluation_lifecycle.py` |
| Google Vertex adapter | Fake-client contract tests and locked Google SDK request-schema check passed; missing project fails before a request | `tests/test_google_provider.py` |
| Google setup preflight | Recheck passed: ADC refresh, linked billing and AI API enabled; ADC quota project set to `ac215-aaron`. Course-credit balance/eligibility remains unverified | [`google-preflight-ac215-aaron-recheck.json`](../evidence/corpus-v2/google-preflight-ac215-aaron-recheck.json) |
| Live Gemini preparation with RAG | An explicit retry reached ready with an accepted plan, three actual original chunks from the pinned release and a cited BVP context node/question. This is preparation evidence, not a completed interview | [`live-gemini-complete-schema-retry-20261019.json`](../evidence/live-gemini-complete-schema-retry-20261019.json) |
| Live Gemini completed pipeline | Finished with four accepted model proposals, frozen pre/post/report artifacts and 15/15 historical read checks. 25/26 main checks passed; overall `passed=false` solely because legitimate `no_lookup` routing did not exercise public retrieval | [`live-gemini-final-smoke-20261019.json`](../evidence/live-gemini-final-smoke-20261019.json) |
| Live aligned-answer recovery | The earlier RAG session completed after one explicit saved-stage retry of its rejected answer update; updater/planner accepted, Finish added no model calls, 15/15 read checks passed. Prior failures remain recorded | [`live-gemini-aligned-recovery-20261019.json`](../evidence/live-gemini-aligned-recovery-20261019.json) |
| Live browser inspection | 15/15 read-only checks passed on the finished live session at revision 7; eight saved revisions and four calls unchanged, zero model calls or write attempts during inspection | [`live-browser/verification.json`](../evidence/live-browser/verification.json) |
| Current-prompt recovered RAG interview | Finished at revision 10 after explicit planner recovery; real public retrieval/citations, aligned synthetic answer, accepted updater/follow-up planner, frozen evaluations/report, 15/15 history checks. Earlier rejected plan and two rejected schema experiments remain in the seven-call history | [`live-gemini-current-completed-20261019.json`](../evidence/live-gemini-current-completed-20261019.json), [`indexed-citation-retry`](../evidence/live-gemini-indexed-citation-retry-20261019.json) |
| Final live UI | 15/15 checks passed on current-prompt revision 10, with all 11 history snapshots and seven call records unchanged; zero writes, extra model calls or browser errors | [`live-browser-final/verification.json`](../evidence/live-browser-final/verification.json) |
| GCP deployment | **Not run:** Gemini inference was called from the local app with local SQLite; no VM/container deployment is established | [GCP setup guide](gcp.md) |
| Compose structure | YAML parsed; three services, health/start dependencies, localhost app binding, named data/cache volumes | `compose.yaml` |
| Docker build and PostgreSQL/pgvector execution | **Not run: Docker executable unavailable on this machine** | Run commands below |
| Live OpenAI structured responses | **Not run: OPENAI_API_KEY absent**; explicit smoke script reports blocker | `scripts/live_smoke.py` |

The installed local Python runtime is 3.10.14. The container targets Python 3.12.
The local-stage and demo-browser interviews use `scripted_demo`, with no
reasoning-model effort or token usage. The separate actual live runs used
Google Vertex **gemini-3.8-flash / medium** and recorded provider response IDs,
usage, latency and proposal acceptance. OpenAI's configured **gpt-6.1-sol /
medium** adapter still has no live API result. Real retrieval used
`sentence-transformers/all-MiniLM-L6-v2`, revision
`c9745ed1d9f207416be6d2e6f8de32d1f16199bf`. Decisions is **off**, has no operational
adapter, and was not exercised; unsupported shadow configuration fails visibly.

## Live attempts and semantic review

Failed attempts remain part of the evidence; fixes do not turn an earlier run
into a pass:

| Retained attempt | Actual boundary reached |
|---|---|
| [`live-gemini-first-20261019.json`](../evidence/live-gemini-first-20261019.json) | Initialization rejected because applicant provenance did not satisfy the attributed/unverified contract. |
| [`live-gemini-pipeline-20261019.json`](../evidence/live-gemini-pipeline-20261019.json) | Initialization rejected for missing corresponding criterion-map updates. |
| [`live-gemini-validation-retry-20261019.json`](../evidence/live-gemini-validation-retry-20261019.json) | Explicit retry rejected an unresolved local claim reference. |
| [`live-gemini-complete-schema-retry-20261019.json`](../evidence/live-gemini-complete-schema-retry-20261019.json) | A subsequent explicit retry prepared a real RAG-informed opening; the session was ready. |
| [`live-gemini-aligned-interview-20261019.json`](../evidence/live-gemini-aligned-interview-20261019.json) | An independently authored synthetic answer matched that opening, but its updater proposal failed criterion-map validation. It is not a completed/accepted answer result. |
| [`live-gemini-aligned-recovery-20261019.json`](../evidence/live-gemini-aligned-recovery-20261019.json) | One explicit retry subsequently accepted the updater/planner and completed the same RAG session at revision 10; its three earlier rejected proposals remain in history. |
| [`live-gemini-hardened-smoke-20261019.json`](../evidence/live-gemini-hardened-smoke-20261019.json) | New prompt run failed at revision 2: initialization accepted, then planner rejected with `Unknown retrieved passage reference`. Both provider calls returned, but the invalid plan was not accepted and the session was not force-finished. |

The fresh completed smoke is a separate session. Its provider stages and saved
views passed, but the artifact correctly retains overall `passed=false`: no
public lookup occurred. Its direct founder-information gaps made `no_lookup`
reasonable. The earlier RAG preparation and later completed interview must not
be presented as one end-to-end run that both retrieved and finished.

The separate aligned-answer recovery did continue that earlier RAG session to
Finish. It is a recovered path, not a clean first-pass smoke. A temporary driver
mistakenly requested a finish explanation while the interview was still active,
after successful live update/planning. The artifact transparently records that
driver error: state was recovered from the database and then finished without
another model call; raw retry proposals were not retained. The 15 saved-view
checks passed. This does not erase the earlier failed attempts or establish the
newest prompt version's live behavior.

Read-only inspection identified material semantic limits despite mechanically
accepted proposals:

- **Answer alignment was handled correctly.** The fresh opening asked about the
  quoting workflow; the fixed smoke answer discussed connector reuse and hours.
  The updater recorded `not_answered`, left that workflow target open, and the
  next question returned to it with an explicit repeat justification.
- **A requirement closed prematurely.** The separate deployment target required
  a breakdown of the six staff members' work during the two-week cycle. Aggregate
  engineering hours plus a reused connector did not supply that breakdown, yet
  its requirement became `captured` and the target `closed_for_now`. The
  deterministic post-evaluation consequently reports `sufficiently_addressed`.
- **Causal confidence exceeded the supplied facts.** The recorded finding that
  the team had isolated connector reuse as the causal variable coexists with an
  open, partly addressed comparability target. Reported reuse and lower hours
  suggest a mechanism; they do not isolate it from staffing, scope or learning.
  The pre-evaluation also treated nominal headcount-times-weeks as a concern and
  mixed labor direction, despite acknowledging that it is not measured effort.
- **RAG provenance was real, but relevance was limited.** The earlier domain
  query sought machine-shop deployment/labor benchmarks. Its three results
  concerned Shopify competition, BVP engagement/results models and Segment PMF.
  None resolved the requested benchmark gap. The planner accurately cited BVP
  Law 8, retained its date/limits and used it for the product-workflow question;
  `lookup.gap=null` only reflected a nonempty result, not adequate domain coverage.

These are judgments about these synthetic traces, not a measured failure rate.
Exact quote/reference validation and historical consistency cannot establish
per-requirement entailment or causal correctness. The newest prompt run initially failed planner citation validation; the subsequent recovered completion is recorded separately below. No earlier failed artifact has been relabeled.
A Google-only experiment constraining citation fields with per-session enums was rejected with HTTP 400 `INVALID_ARGUMENT`; both attempts are retained in `live-gemini-scoped-citation-retry-20261019.json` and `live-gemini-scoped-citation-diagnostic-20261019.json`. That schema change was removed. The final adapter uses the remotely accepted complete-record schema and an explicit session-scoped `citation_chunk_ids` context index; local reference validation remains mandatory. There is no automatic schema fallback or paid retry loop.

Human review should compare favorable,
adverse, ambiguous and correction answers against the same contract, inspect
the actual next question, and distinguish information adequacy from hypothesis
support. No admissions-quality or retrieval-benefit claim follows from this run.

## Final recovered live check and handoff

The final adapter uses `google_complete_records_v1` with `citation_context_version=session_passages_v1`. After the unsupported enum experiment was removed, one explicit planner retry accepted a question linked to an actual YC passage. A manually authored synthetic answer addressed that actual opening, clearly distinguishing the workflow from unmeasured benefits and unresolved causality. The updater and subsequent planner both passed without further retry. Explicit Finish made no model call; all 15 saved-view checks passed. The final GET-only browser suite passed all 15 checks with 11 saved revisions and seven provider-call records unchanged. This is a recovered live path, not a fresh all-first-pass reliability result.

Manual review of `live-gemini-current-completed-20261019.json` found:

- Workflow responsiveness is addressed/concrete, but its requirement and target remain partial/active. Deployment requirements stay unexplored; reuse causality stays unknown; no target is prematurely closed in this trace. Pre/post evaluations preserve those distinctions.
- The next question appropriately asks for specific reused assets and total person-hours. Its `answer_distinction` still says reuse plus lower hours would demonstrate software-driven efficiency without establishing comparable scope or staffing. This remains an overstatement.
- Criterion prose infers that staffing increased “to fulfill demand” and suggests absent CAD analysis could limit differentiation. Neither the demand explanation nor a competitive comparison was supplied; these are unsupported interpretations requiring review.
- The retrieved YC guidance is genuine and cited, but generic interview/metrics advice only weakly addresses the requested manual-onboarding distinction. Retrieval provenance does not establish usefulness.
- This answer explicitly disclaims causal knowledge. It does not independently retest the earlier aggregate-hours answer or prove the earlier premature-closure failure fixed.

The tested code is saved in full and headless source-only v8 exports. A separate relocated headless copy passed 302 tests with one intentional UI-only skip; its code/config/prompt hashes match the final source. Credentials, databases, model caches, downloaded originals and generated evidence are excluded from those archives. Supply the frozen public snapshot subtree separately when reproducing the exact corpus. See [integration](integration.md) for the trim points and host-owned adapters.

The local scripted server remains on port 8000 and the Google live server on 8001. Both were restarted with final code. For a live demo, use untimed mode: the final answer's updater and planner took about 32 and 30 seconds respectively, and the existing timed clock includes that processing time. Saved report/graph/replay inspection makes no model calls.

## What the tests establish

Checks cover immutable quotes and corrections; server-assigned IDs and reference remapping; scoped program/private retrieval; invalid context-to-company support edges; required criterion-map updates; target closure, parking and reopening; provider-stage recovery; session isolation; CAS and idempotency; configuration pinning; restart persistence; and a cross-process session lock. A controllable clock tests initialization exclusion, pending-answer grace, expiry during planning, untimed mode and the independent turn cap.

SQLite persistence and the HTTP controller were executed together. PostgreSQL code was inspected but not exercised against a server. SDK-client tests verify structured-output requests, pinned prompts/model settings, errors/refusals, and absence of silent demo fallback. They do not establish current project-level model access or the quality of generated state updates.

Explanation checks verify that earlier questions/assessments retain their original
evidence after corrections and planner retries; missing historical revisions do
not cause reconstruction from later state. Requirements, source citations,
transitive correction chains, and exact answers without extracted claims are
preserved. The browser checks open question, answer, target, and finish explanations
without making another model call or altering interview state.

Venture evaluation checks verify that pre-interview artifacts use only the
pre-start boundary and remain unchanged after answers and corrections. A missing
historical baseline stays unavailable. Negative findings remain separate from
resolution, superseded evidence is retained only as history, and comparisons
include changed contracts or evidence even when labels stay unchanged. A failed
preparation cannot fabricate a ready baseline; an unassessed answer cannot
silently become evaluated evidence. Both phases and their comparison download
from the UI. These checks establish data flow and presentation, not live semantic
judgment quality. See [venture evaluations](venture-evaluations.md).

The optional Google adapter uses the same typed contracts and validates responses
locally. Its fake-client and SDK tests establish request construction and error
handling only. The separate live artifacts above establish actual provider
execution and accepted responses for those calls, including the visible failed
attempts. Neither proves course-credit eligibility, broader model quality or a
running GCP deployment.

The expanded corpus was checked with real local MiniLM embeddings. The first
development run passed 9/10 checks: its PMF expectation mistakenly described a
different Sequoia article. That result remains in
`evidence/corpus-v2/retrieval-checks.json`. Correcting the test to the selected
four-question article produced 10/10 top-five checks without changing the frozen
source bytes or retrieval algorithm. The retention and four-question framework
checks first match at ranks 5 and 4 respectively; these passages would not both
appear in the interview's usual top-three window. Presence and text anchors are
only development heuristics, not expert relevance judgments. Ranking, source
diversity and varied live interviews remain useful next checks before more
corpus growth. One selected NFX closing passage also contains site promotion;
removing that material would require a new release.

Graph tests verify exact saved revisions, no future-evidence leakage, explicit
edge semantics, inactive superseded support, source/venture separation, target
focus and input immutability. Release tests reject tampered files/settings and
mixed versions, isolate releases from each other and private sessions, and
verify idempotent replay. A public lookup cannot silently move an existing
interview onto a different configured release. The smoke verifier's unit tests
use fake/scripted controllers; the separate live artifact records what actually
ran. Its read checks compare opening views before/after the answer, exact
history/graph/evolution boundaries, saved explanation evidence and evaluation
snapshots, while requiring state, revision, history and model-call records to
remain unchanged. They do not judge answer alignment or semantic correctness.

Evolution checks compare recorded nodes and relationships over a complete answer
cycle. Historical strategy uses the original decision snapshot and deterministic
selector; processing/error snapshots do not reuse an earlier decision as a new
next-question strategy. A missing revision or selection origin stays unavailable.
Viewing, replaying and exporting these records makes no model call, retrieval
request or interview write. The browser verified that pausing live follow while
a poll is in flight prevents that response from overwriting a pinned snapshot.

The contrasting-answer demonstration clones one prepared synthetic baseline into
four isolated sessions. Clear favorable and adverse answers both resolve the
initial question and move to another target; the ambiguous answer probes the same
target. The two-answer correction sequence preserves the earlier support as
inactive history and reopens the target. These are deterministic fixture outcomes,
not proof that a live model generalizes or that the graph itself optimizes strategy.

Branch checks use visible deterministic fixture rules. They are development checks, not held-out generalization or independent expert labels. [Evaluation notes](evaluation.md) include the separate human-review protocol. The comparison did not demonstrate superior aggregate coverage. Human review of live transcripts is still required before making a claim about interview judgment quality.

## Reproduce the verified paths

```sh
uv sync --frozen
make test
make lint
make collect
make evidence
uv run --frozen python scripts/compare_baseline.py
uv run --frozen --extra embeddings python scripts/semantic_smoke.py
make demo-semantic
```

For the frozen local stage, use `make verify-release`, `make local-stage`, and
`make demo-pinned` with matching snapshots. See [the runbook](local-demo.md) for
setup, fresh checkout handling, presentation steps and teammate-owned work.

`make demo` is the lighter no-download path using SQLite and hash vectors; on a fresh checkout it has only project-authored cards until collection succeeds. `make demo-semantic` downloads/cache-loads real embeddings. Both are labeled scripted interview demos. The recorded browser test used the latter.

The optional `scripts/browser_smoke.cjs` requires Node, Playwright and Chrome. Set `PLAYWRIGHT_MODULE` and `CHROME_PATH` when using existing installations. It runs in a separate ephemeral browser profile, saves screenshots, and downloads a synthetic review. It does not reuse personal browser state.

`scripts/evolution_browser_smoke.cjs` uses the same prerequisites and an active
demo server. It creates synthetic comparison sessions and writes its results to
`evidence/evolution-browser/` (override with `EVOLUTION_EVIDENCE_DIR`).

## Earlier OpenAI container procedure — not executed

For the current MS2 handoff, follow [the demo checklist](ms2-demo-checklist.md).
The procedure below records the earlier optional legacy/OpenAI smoke path; it
is not a required MS2 step or a validation of the Gemini investigation loop.

1. Install/start Docker with Compose. Copy `.env.example` to `.env`; configure `INTERVIEW_MODE=live` and an authorized server-side `OPENAI_API_KEY` locally. Do not put the key in chat or Git.
2. Run `docker compose up --build`. The first build uses CPU-only PyTorch wheels on Linux; ingestion fetches public sources and the embedding model. Individual fetch errors are recorded and fail the ingestion service rather than claiming success.
3. Run `docker compose exec app python scripts/live_smoke.py --output evidence/live-container-run1.json` and inspect `session`, `interaction`, `read_verification`, actual retrieval, model response metadata and every check. Incomplete flow or an unexercised RAG gate exits nonzero. Use a new output per attempt; existing files require explicit `--overwrite`. Copy the result with `docker compose cp app:/app/evidence/live-container-run1.json evidence/live-container-run1.json`.
4. Save `docker compose logs --no-color db ingest app` as additional running-container evidence. Review live outputs against the rubric before reporting generated behavior as validated.

The source snapshots and model weights were fetched into ignored local cache directories. The repository retains version metadata and scripts for recollection. Some source licenses remain unassessed; public accessibility is not a redistribution license. The legacy/default mode does not perform autonomous interview research; opt-in `investigation_v1` supports model-led public research. Automated product-demo inspection, voice/video, authentication, admissions decisions, fine-tuning and Decisions experiments remain outside the implemented scope. Cloud/container deployment remains unverified.

The report is built deterministically from accepted state, with separate coverage, condition support and target disposition. It includes unassessed answer IDs when a user finishes after a failed update. Preparation and interview model latencies are separated; elapsed text time includes reading, typing, retrieval and model latency and does not reproduce an oral interview. Remaining targets stay unfinished when time or turns expire.

The team contribution is prepared under `src/interview-service` on local branch `yicheng/interview-service`, with repository-local Git authorship configured for Yicheng He. Local checkpoint commits and their hashes are recorded separately from these historical execution reports. The contribution is prepared for publication as a draft PR. Branch publication does not establish container or live integration success; reviewed merge into `milestone2` and course submission remain separate, pending steps.
