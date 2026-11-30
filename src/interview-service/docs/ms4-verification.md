# MS4 verification record

Verification date: **29 November 2026, America/New_York**. Work starts from team
`milestone4` commit `aacdf8238027364b369eebcbe8e1655294b7b702`, on isolated branch
`yicheng/ms4-interviewer`. Existing local work and saved interviews were preserved.
This record covers the interviewer and its application API adapter, not the
teammate-owned ranking/frontend implementation or complete team submission.

## What ran

| Check | Actual result | What it establishes |
| --- | --- | --- |
| Component unit/integration suite | 817 passed, 4 skipped; branch-inclusive coverage 90.32% | Deterministic contracts, state/review/evaluation/retrieval and recovery behavior; four optional Google SDK tests are checked separately below |
| Optional Google SDK contracts | 4 passed, zero skips, with pinned google-genai 1.75.0 installed | Mocked SDK schema/error/transport contracts, no Google requests or credentials; explicit separate CI step |
| Application API suite | 101 passed; branch-inclusive coverage 91.94% | API contracts, scoring fixture behavior, real in-process HTTP bridge and durable reservation/recovery |
| Browser state/render helpers | 14 passed | Exact-text/receipt/question binding, delayed response guards and safe reviewer rendering |
| Real-server browser suite | 7 passed | Complete scripted UI/API lifecycle, response loss, refresh, stale/foreign state and responsive layout |
| Container build/start | Passed on Docker 29.10.1 / Compose 5.8.1, Python 3.12 Linux image | Actual build from source and healthy localhost UI/API using tracked cards; no credentials or mounted source required |
| Browser suite through container | 7 passed, using installed Chrome | The same user flows work through container HTTP; no mocked inference-success claim |
| Container restart persistence | All five checks passed | Same session ID, revision, model-call count, complete report hash and reviewer hash after restart; GET-only comparison |
| Frozen dependency checks | Both lockfiles checked; API production install without sibling source passed | Interview package is a development test dependency; production adapter remains HTTP-only |
| Exporter regression checks | 22 passed | Runtime/container/test source survives source-only and headless handoff; generated dependencies, reports and evidence excluded |

Final consolidated offline rerun: **817 component tests, 101 API tests, 14 Node
tests, 7 process-browser cases and 7 container-browser cases passed**. Lint and
frozen-lockfile checks passed. A further four mocked Google SDK contract tests
passed separately. Earlier observations are retained rather than overwritten by
a rerun.

## Completed live interview after review repair

Follow-up completed **30 November 2026, America/New_York**. Fresh session
`session_96a0fd96a7a54480` finished at **r127** with **two recorded answers, two
accepted assessments, three released questions and no unassessed-answer gap**.
The third question was deliberately left unanswered when the operator selected
Finish. This establishes the complete prepare → answer/update/review → follow-up
→ Finish/evaluation lifecycle; it does not mean all venture uncertainties were resolved.

The run used real Vertex `gemini-3.5-flash`, global endpoint, runtime `1.1.6`,
context `consequential_evidence_v8`, semantic corpus `ms2-local-v2`, and the same
fixed fictional CNC fact sheet. Functional source was checkpoint `f715b28`;
`2c84f40` added versioned tests and documentation. Prompts were pinned at creation.
Exact synthetic answers were submitted one step at a time through
`scripts/live_interview_walkthrough.py` and the same controller used by the API.
The real HTTP endpoints and browser UI were checked read-only. This is not a
browser-submitted live interview test; the recorded scripted browser suite covers
that transport separately.

| Checkpoint | Observed result |
| --- | --- |
| r21 | Initial graph accepted after every assigned review obligation passed. |
| r33 → r41 | A strategy outside the current allowed actions was rejected; Gemini repaired it and the reviewed research action was accepted. This was a structural strategy repair, not a semantic answer correction. |
| r54 → r63 | Context refinement accepted; one semantic RAG lookup and one grounded online research action completed; opening question and frozen pre-evaluation ready. Preparation took about 5m35s after reservation, using 16 calls. |
| r64 → r87 → r98 | Start released the opening. Exact pilot feedback/pricing answer was accepted into graph and assessment; the next question asked about product-scope rationale and future feature triggers. |
| r77 / r82 / r92 | Three HTTP 429 failures interrupted two review batches and the follow-up review. Explicit retries after cooldown resumed only unfinished work; already completed batches and budgets were retained. |
| r99 → r117 → r126 | Second answer explicitly distinguished unknown rationale/workarounds from prospective pilot goals and unsubstantiated technical capabilities. Both feature requirements became unavailable; the target was parked, not closed. A new question sought delivery-effort/reuse evidence. |
| r127 | Explicit Finish produced the post-evaluation and comparison without another model call; both answers remained assessed. |

There were **33 recorded calls: 30 successful provider responses and three HTTP
429 failures**. No provider was substituted, no gate was weakened and no exhausted
session was edited/reset. This is a functional pass **with recovery**, not an
uninterrupted reliability result. The old r111 failure below is unchanged.

Nine GET-only checks passed: both exact answers retained, at least two completed
answer cycles, no unassessed gap, frozen pre-evaluation unchanged, pre/post/comparison
available, accepted graph containing both answers' evidence, live calls beyond
preparation, saved retrieval/research, and all stored state/history/call records
unchanged by graph/evolution/evaluation/reviewer/report reads. All **128 revisions**
were preserved. Only read-time `timing.server_time` was excluded from equality.
Browser replay showed **50 records / 74 relationships at r63** and **63 / 122 at
r127**, then restored the latest view. The reviewer displayed 3 asked / 2 recorded /
2 assessed. These graph counts describe the visual projection, not causal proof.

Current local regression checks: **854 component tests**, **101 API tests**
(91.94% coverage including branches), and **14 Node tests** passed; Ruff passed.
The component environment included the optional mocked Google SDK tests. Earlier
container/browser/coverage measurements above remain tied to their recorded
version; consult the PR's new workflow result for the repair commit.

These two images show the actual completed **live** session, using synthetic
answers. They are deliberately included as documentation assets; full traces,
databases and downloaded sources remain untracked.

![Completed live reviewer: both recorded answers assessed](assets/ms4/live-completed-reviewer.png)

![Completed live replay: saved strategy and second-answer changes](assets/ms4/live-completed-replay.png)

### Judgment limitations remain visible

The workflow completed, but human review found residual semantic defects:

- An alleged accumulated decision library was accepted without source evidence
  initially. The second answer's clarification corrected this field to
  unsubstantiated; its earlier assertion and reviewer rationale remain historical.
- `yc_insight.concerns` retained an unsupported “NLP-based” implementation clause
  while appending the founder's inability to substantiate NLP. This is incomplete
  correction propagation, despite passing review.
- The CAD target and obstacle summary overstated inability to substantiate a
  decision rule as rules not existing. Unavailable evidence does not prove absence.
- Generic SaaS passages were returned for the CNC query. Targeted online research
  provided industry context, but retrieval relevance remains an evaluation need.

A separate two-case live regression probe rejected false roadmap closure but
also rejected the conservative unresolved representation: **1/2 expected verdicts
matched**. Both source-only assessments correctly kept the missing observation
unavailable. A follow-up probe after coverage-label guidance completed its
assessments but both reviews received 429, so it has no reviewer-quality result.
These failed artifacts were retained. The new offline paired cases and the
completed interview do not establish general judgment accuracy or a causal
before/after quality improvement. Partial-check repair is verified by deterministic
interruption/regression tests; this successful live interview did not need a
mechanical check-format repair.

Local immutable evidence is under
`ac215/evidence/ms4-20261129/live-repair-01/`: `checkpoints/`, exact answer files,
step logs, `semantic-pair-01.json`, `semantic-pair-02.json`,
`final-http-views/verification.json`, and final reviewer/graph screenshots.
Generated databases and full traces stay outside the source repository.

## New live Gemini run: preparation passed; answer review blocked

Session `session_6d3b3e0cd29749ce` uses Vertex project `ac215-aaron`, global
endpoint, `gemini-3.5-flash`, investigation runtime 1.1.5 and the existing frozen
semantic corpus `ms2-local-v2`. It is a new fictional CNC venture, with a fixed
fact sheet and exact answer file. The local environment uses Python 3.10.14,
google-genai 1.75.0 and sentence-transformers 5.7.0; it executes this worktree's
source. Earlier interviews and pinned settings were preserved.

Preparation reached **Ready at r88**, using 23 recorded live calls and about
**8 minutes 14 seconds** after the initial session reservation. Initial embedding
startup is additional. There was one semantic RAG lookup and one grounded online
research lookup. The opening question asked about the two pilot shops' actual
feedback and conditions for transitioning to a paid contract.

| Saved revision | Observed result |
| --- | --- |
| r20 → r40 | An unsupported accumulated-data capability and incomplete criterion discussion were rejected, repaired and accepted. Original rejection remains in history. |
| r65 / r68 → r79 | New-ID formatting and missing dependent criterion updates blocked refinement; the repaired refinement was accepted. |
| r88 → r89 | Pre-interview evaluation froze; explicit Start released the prepared question without another model call. |
| r90 → r101 | Exact founder answer was saved. Reviewer showed 1 asked / 1 recorded / 0 assessed and excluded this unassessed answer from findings. |
| r100 / r106 / r109 → r110 | Update review repeatedly failed completeness/citation/retention checks. The configured review-repair limit was exhausted; accepted state was preserved. |
| r111 | Explicit Finish created the post-evaluation/comparison without another model call. Reviewer and report retained the one unassessed-answer gap. |

The answer described the fictional pilots' informal usefulness/time observations,
owner approval and import-cleanup hurdles, a proposed—not agreed—$200/month
price, and prospective three-month targets. It was not fabricated by the model.
The run stopped at **29 recorded live calls**, all with successful provider
responses and no recorded HTTP/provider failure. That is not an accepted answer
update: it remained unassessed because the review contract did not pass. We did
not reset budgets, edit the saved session or weaken acceptance gates.

After Finish, eight read-only checks passed: exact answer retained; one recorded
but zero assessed answers; the unassessed gap present in the finished report;
frozen pre-evaluation unchanged; pre/post/comparison available; the unassessed
answer excluded from current evidence; no new model call; saved state and all
112 revisions unchanged by graph/evolution/evaluation/reviewer/report GETs.
Only the API's read-time `timing.server_time` was excluded from the equality
comparison; stored history and all other state fields were compared.

The original UI rendered the live saved state through the real HTTP service;
the explicit model mutations ran one at a time through the checkpoint harness.
This is **not a full browser-submitted live interview pass**. The separate
credential-free browser tests do cover browser submissions, response loss,
refresh and completion against the actual scripted API/container.

Two judgment limitations were visible even before the blocked answer:

- The model treated CAD parsing/automatic pricing as potentially necessary for
  this narrow spreadsheet-matching product without company-specific evidence.
  Industry context can motivate a question; it cannot establish a pilot's buying
  requirement.
- A reviewer correctly challenged an unsupported accumulated-data asset, but its
  explanation inferred too much from the absence of paid contracts. A company
  can possess historical data without having revenue. Rejection itself is not
  proof of correct reviewer reasoning.

This historical failure motivated the review-contract and retention work described
above. Keep it as a regression case. The completed follow-up resolves this run-level
completion gap, while model judgment and provider reliability remain limitations.

## Issues found during verification

- The nested worktree initially inherited pytest configuration from the old
  standalone checkout, so a cross-service test imported an older controller.
  Adding an API-local pytest root/path configuration fixed the isolation; the
  suite then passed normally without pre-import workarounds.
- The first container browser invocation could not find Playwright's default
  downloaded browser. It executed no browser interactions. Rerunning with the
  documented installed-Chrome override passed all seven cases. CI explicitly
  installs Chromium and its dependencies.
- Reviewer validation could exclude a stale/mismatched quote while still showing
  a conclusion derived from it. Paired tests now verify that affected conclusions
  are withheld in this display and original labels remain inspectable as history.
- Browser handoff links cannot support an arbitrary URL path prefix because the
  standalone UI uses root-relative assets/API paths. Configuration now explicitly
  accepts only an origin/root rather than emitting broken subpath links.
- The source exporter omitted new MS4 container and test files. Exact allowlists
  and archive-content checks were updated without including generated data.

## Evidence and interpretation

These screenshots show the actual container UI and API-backed synthetic session,
not a wireframe or a Gemini run. Capture was GET-only: all eight saved revisions,
the report and four existing scripted call records remained unchanged, with zero
new call records and no browser errors. The original
[MS2 wireframe](wireframe.md) remains available for comparison.

![Actual scripted container reviewer, with separate activity counts and evidence-linked findings](assets/ms4/scripted-demo-reviewer-desktop.png)

![Actual saved graph, strategy and changes at revision 7](assets/ms4/scripted-demo-evidence-graph.png)

Also inspect [expanded exact evidence](assets/ms4/scripted-demo-reviewer-evidence.png)
and the [mobile reviewer](assets/ms4/scripted-demo-reviewer-mobile.png).

Local logs, immutable live checkpoints and generated browser reports are stored
outside tracked source under `ac215/evidence/ms4-20261129/`. Reproduction commands
are in [testing](ms4-testing.md). These generated synthetic sessions are not licensed GALI data and are
not committed as a session database.

The measured results above are local execution. The branch is now published in
[PR #26](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/pull/26),
which triggers the actual GitHub workflow. Use that PR's latest check conclusion
and artifacts for remote CI evidence; do not substitute these local measurements
for the submission commit's remote result. The PR description links completed
runs once verified. The shared root Compose and Aaron's frontend were not replaced.

Scripted tests use hash retrieval. They establish software behavior, not Gemini
quality or semantic RAG accuracy. Previous MS3 semantic retrieval/live evidence
remains separately documented in [RAG evaluation](ms3-rag-evaluation.md) and
[cloud/live verification](ms3-cloud-verification.md). A small live smoke test is
not an independent judgment benchmark. Causal overreach, unsupported company
claims, missing data and reviewer disagreement remain human-review concerns.
