# MS4 verification record

Verification date: **29 November 2026, America/New_York**. Work starts from team
`milestone4` commit `aacdf8238027364b369eebcbe8e1655294b7b702`, on isolated branch
`yicheng/ms4-interviewer`. Existing local work and saved interviews were preserved.
This record covers the interviewer and its application API adapter, not the
teammate-owned ranking/frontend implementation or complete team submission.

## What ran

| Check | Actual result | What it establishes |
| --- | --- | --- |
| Component unit/integration suite | 817 passed, 4 skipped; branch-inclusive coverage 90.32% | Deterministic contracts, state/review/evaluation/retrieval and recovery behavior; optional service-dependent checks remain skipped |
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
frozen-lockfile checks passed. The live result is recorded separately below when
complete. Earlier observations are retained rather than overwritten by a rerun.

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

The GitHub workflow is configured, but **has not run on GitHub for this unpushed
branch**. The measured results above are local execution. After the team reviews
and pushes/merges, inspect the Actions run and attach its result to the submission.
The shared root Compose and Aaron's frontend were not replaced.

Scripted tests use hash retrieval. They establish software behavior, not Gemini
quality or semantic RAG accuracy. Previous MS3 semantic retrieval/live evidence
remains separately documented in [RAG evaluation](ms3-rag-evaluation.md) and
[cloud/live verification](ms3-cloud-verification.md). A small live smoke test is
not an independent judgment benchmark. Causal overreach, unsupported company
claims, missing data and reviewer disagreement remain human-review concerns.
