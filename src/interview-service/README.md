# Accelerator Interviewer

**MS4:** [design and user flow](docs/ms4-design.md) ·
[tests and CI](docs/ms4-testing.md) · [actual verification](docs/ms4-verification.md).
`make ms4-demo` starts the standalone container at **http://localhost:8002**.
The reviewer summary, exact evidence, graph and saved replay share the existing API.
The default demo is scripted; live Vertex Gemini remains an explicit separate mode.

[Contribution record](CONTRIBUTIONS.md) · [MS2 demo and integration checklist](docs/ms2-demo-checklist.md)

For MS3, see the [application API connection and recovery contract](docs/ms3-interview-integration.md)
and [real RAG retrieval demo and labelled evaluation](docs/ms3-rag-evaluation.md).
See also the [container, cloud and live follow-up evidence](docs/ms3-cloud-verification.md).
The application service calls this component over HTTP; reservation, preparation,
answering and read-only reports have separate endpoints.

The MS3 offline suites passed **88 API tests and 800 component tests**. An isolated
VM run also passed the real HTTP lifecycle, PostgreSQL/pgvector storage and
restart checks. Its 50 ranked RAG results matched the earlier SQLite development
run. The private Cloud Run application/interview lifecycle and redeployment
persistence checks also passed. This cloud test uses scripted reasoning with real
RAG; the separate two-answer live Gemini engine walkthrough retains judgment
warnings. See the linked verification record for exact scope and evidence.

A runnable AC215 MS2 interview pipeline: prepare an application, inspect a materials-only venture assessment, conduct a bounded text interview, and compare an evidence-linked post-interview assessment. The reasoning provider, retrieval backend, persistence adapter, program profile and UI have separate interfaces so the demo can grow without replacing the orchestration loop.

For a focused **question list and evidence map**, use `make question-map PORT=8004`
after configuring Vertex ADC/project access, then open
`http://127.0.0.1:8004/question-map`. This optional proposal-only draft uses one
bounded live Gemini request, validates exact source quotes and graph references,
and exports JSON and SVG. It does not run the full interview's research, evidence
review or evaluation loop. See the [focused-view runbook](docs/local-demo.md#focused-questions-and-evidence-map).

The opt-in [Gemini investigation loop](docs/investigation.md) adds model-led strategy, Google Search research, evidence review, and reviewed graph updates. New sessions separate evidence sufficiency from interview attention, check each consequential change, and trace correction dependencies. A fresh November direct-engine walkthrough completed preparation, two assessed founder answers, reviewed follow-ups and explicit Finish, preserving rejected proposals and recovering one saved HTTP 504. The earlier incomplete run remains in history. This demonstrates the bounded live workflow; accepted causal/capability interpretations still need human review. It is separate from the scripted application-API/Cloud Run checks. See the [current cloud/live record](docs/ms3-cloud-verification.md) for evidence and limits. The default local demo below uses scripted rules.

For the current milestone demo, use the [local stage runbook](docs/local-demo.md).
`make local-stage` verifies the frozen v2 corpus (20 originals, 6 cards, 199
chunks), checks broad semantic retrieval, and runs RAG plus the
synthetic interview traces, contrasting-answer branches, and before/after
evolution exports. `make demo-pinned` opens the
same release in the app. These commands require the matching local snapshots
and embedding setup described in the runbook; source-only ZIPs omit downloaded
data. The separate [VM container verification](docs/ms3-cloud-verification.md)
has now exercised the frozen release and PostgreSQL path.

The source inventory and six authored cards are tracked at
`resources/corpus/sources.yaml` and `resources/corpus/cards/operational.yaml`.
A fresh clone includes these inputs for the basic scripted demo and the
current-source collection/container path; no separate two-file handoff is
needed. Downloaded originals, model caches, session databases and frozen corpus
assets remain under ignored `data/`. Replaying `ms2-local-v2` still requires its
matching manifest and snapshot tree. Current collection fetches current source
bytes; freeze them under a new release ID for reproducible replay.

For your team's workflow, start with the [integration and trimming guide](docs/integration.md).
Contributors and coding assistants can use [AGENTS.md](AGENTS.md) for the module
map and invariants. The [checkpointed live interview runbook](docs/live-walkthrough.md)
shows how to run actual Gemini-selected questions one step at a time and inspect
rejected proposals, repairs and final evaluations.
The [post-MS2 backlog](docs/post-ms2-backlog.md) records deferred live-loop
deficiencies, supporting evidence and completion criteria separately from MS2
asset/container integration work.
You can reuse the Python controller, mount the API in an existing FastAPI app, or keep
the whole demo. `make api PORT=8001` runs without the demo UI. `make handoff` creates a
source-only ZIP under ignored `dist/`;
`make handoff HANDOFF_ARGS='--headless --name interviewer-headless'` omits the UI.
Both leave this working copy intact. Generated evidence, sessions, caches and local
environment files stay outside the default Git/export contents.

Two profiles run through the same core:

- **YC public guidance:** a team interpretation of public sources, **not YC's internal rubric or admissions model**. The ten-minute target derives from public interview guidance; the text clock and twelve-turn cap are implementation choices.
- **Generic accelerator demo:** entirely team-authored, prioritizing an illustrative three-month milestone and useful program resources. It does not represent a real institution.

There are no admission decisions or founder-quality scores. This is an unauthenticated local demonstration; keep it on localhost and use synthetic applications for shared demonstrations.

## Run the demo

Use Python 3.10–3.13 and [uv](https://docs.astral.sh/uv/getting-started/installation/). If uv is not installed, one installation option is `python3 -m pip install --user uv`.

```sh
uv sync --frozen
make demo
```

Open [localhost:8000](http://localhost:8000). No API key or Docker is required for this path. It uses SQLite, deterministic token-hash vectors, and explicitly labeled scripted interview rules. A fresh checkout indexes the six project-authored cards from tracked `resources/corpus/cards/`. Previously collected source snapshots are also indexed when present; missing originals are not invented.

1. Select a profile and a synthetic example, or paste a proposition. Optional team, sector and stage are separate inputs.
2. Choose **Prepare**, view the pre-interview assessment once ready, then **Start**. The materials-only assessment stays fixed; preparation does not consume interview time.
3. Answer, skip unavailable information, or finish. Open **Reviewer** to inspect claims, contracts, target dispositions, retrieval and selected-question rationale.
4. **Finish**, inspect the post-interview assessment and comparison, then download the review or trace. Refresh restores the saved session; it does not reset the server clock.

The two venture assessments use the same qualitative format and show how the
recorded evidence changed. Resolving a key question is separate from supporting
its business hypothesis: a clear negative answer can fully characterize a target.
There are no numeric scores or final admission recommendations. The assessment
builder makes no additional model calls; actual live semantic quality remains
unverified. See [pre/post venture assessments](docs/venture-evaluations.md) for
evidence boundaries, historical reconstruction, and the read-only API.

Use **Why this question?** or **Why this assessment?** to inspect the recorded
evidence, competing hypotheses, requirements, coverage, and decision reasons.
Reviewer controls also explain target status and why the interview stopped.
Historical explanations use the state saved at that moment, so later corrections
do not rewrite earlier justifications. Opening one makes no model call; the
active interview clock continues. See [explanation behavior](docs/explanations.md).

Open the graph from Interview or Reviewer at any saved stage. **What changed**
shows added, changed and superseded records against the displayed earlier
revision. **Recorded interview strategy** shows the selected question, its
information needs, the stored rationale, and candidate ordering; a processing
stage clearly says when the next strategy has not yet been accepted. Select a
historical revision or focus on one inquiry target to inspect the exact records.
The RAG trail shows the queries and passages that were actually saved.

Use **Play replay** or the previous/next controls to step through saved
milestones; **Include processing stages** exposes answer-received and
evidence-updated saves. **Follow latest saved state** refreshes the visible
graph as new saves arrive. Playback creates no answers or decisions. Corrections
keep superseded evidence visible, and earlier revisions retain what was known
then. Viewing or exporting the graph makes no model call or state change.
See [graph semantics and API](docs/graph.md).

In the demo's setup panel, choose **Compare answer branches** to create four
saved synthetic branches from one common industrial application, preparation,
opening question and budget. It uses its own fixture rather than your draft.
Each branch has a replay link and records the controller's actual next question:

| Branch | Synthetic answer | Expected scripted behavior |
|---|---|---|
| Concrete reuse | “We reused the same connector on three comparable projects. Logged work fell from 80 hours to 20 hours.” | Close the evidence target for now and move to another inquiry; retain attribution and verification limits. |
| Explicit adverse finding | “Every installation remains bespoke and no components have transferred.” | Adequately resolve the same target with a challenged reuse condition, then move on. |
| Calendar and staffing only | “Delivery went from six weeks with two staff to two weeks with six staff. The calendar is faster.” | Keep the gap active and ask for a reused component and logged effort. |
| Later correction | First the positive answer, then “Correction: the connector was rebuilt for each customer, not reused.” | Preserve the earlier claim, add a superseding correction, reopen the target and ask what changed in the comparison. |

Favorable and unfavorable findings can both be adequate answers; they may lead
to the same next inquiry. The ambiguous answer leaves an information gap. The
correction is explicitly a two-answer sequence, not another single-answer
comparison. Separately, an explicit statement that information is unavailable
can park a target. These are development fixtures implemented by visible rules,
not general model intelligence or validated interview quality.

`make contrast-demo` runs the same four branches against the pinned release and
writes `evidence/contrast-demo-ms2-local-v2.json`. It uses real local MiniLM
retrieval and scripted reasoning, with **no paid LLM calls**. Existing output is
not overwritten by default; the [runbook](docs/local-demo.md) shows how to choose
another output. The optional demo route is rejected in live mode and is absent
from the default headless app; the read-only evolution API remains available.

After collecting sources, use `make demo-semantic` to run the same no-key interview demo with real SentenceTransformer embeddings. The first run downloads the pinned model; later runs reuse `data/cache/`. This path was also verified locally.

## Collect and inspect actual sources

Edit `resources/corpus/sources.yaml` to version the source selection, and
`resources/corpus/cards/operational.yaml` to version the separately labeled
authored cards. Collection writes downloaded/normalized outputs to `data/`.
Default-root resolution prefers tracked resources over legacy copies in `data/`;
explicit paths and existing inputs in a configured external data directory remain
supported. See [path resolution](docs/integration.md#keep-assets-and-generated-data-separate).

```sh
make collect       # Fetch public originals, normalize/chunk, index with demo vectors.
make evidence      # Write synthetic interview traces and query-to-context examples.
make test
make lint
```

Collection fetched and parsed all twenty registered original sources. The expansion adds metric definitions, SaaS and marketplace fundamentals, a public investor question framework, and four founder/investment cases, including a shutdown. Raw and normalized snapshots remain ignored local data. The v2 release manifest (`data/releases/ms2-local-v2.json`) pins source hashes, chunk settings and the embedding model. Broad retrieval checks (`evidence/local-stage-v2/corpus-checks.json`) and RAG examples (`evidence/local-stage-v2/rag.json`) retain the actual query-to-context output. Generated evidence is excluded from Git and handoff archives by default; [evidence notes](evidence/README.md) explain selective inclusion. See [corpus documentation](docs/corpus.md) for source identities, coverage, rights and interpretation limits.

`make ingest` reindexes already downloaded snapshots without another network fetch. `make evidence` writes the demo run summary (`evidence/demo/run_summary.json`), branch traces, a multi-turn generic-profile run, and a projection of the same canonical evidence under the other profile. These are synthetic development demonstrations; they are not held-out or expert-labeled evaluations.

`uv run --frozen python scripts/compare_baseline.py` compares the adaptive demo with a fixed checklist under identical facts and a four-turn budget. See [evaluation notes](docs/evaluation.md): this small comparison does not establish a quality advantage. Desktop and mobile screenshots (`evidence/screenshots/`) and browser verification (`evidence/browser_smoke.json`) show the working interface.

## Container pipeline and live mode

The optional [Gemini investigation loop](docs/investigation.md) adds bounded online
research, model-selected strategy, a separate evidence-review gate, and saved
research/review events in graph replay. Enable `INTERVIEWER_ORCHESTRATION=investigation_v1`
with the Google live provider for new sessions. Older sessions retain their pinned
legacy behavior. See the linked guide for local commands, source boundaries,
recovery, module interfaces and current verification limits.

Google inference is also available through an optional **Vertex AI Gemini**
adapter selected by `INTERVIEWER_LLM_PROVIDER=google_vertex`. The same application
can run locally or on GCP. Hosting on GCP and paying for model inference are
separate; course credits depend on the project's Cloud Billing account and grant.
See the [GCP setup guide](docs/gcp.md) for the `google` dependency extra, credentials,
provider configuration, VM/Compose path, and Cloud Run integration requirements.
Real Gemini inference through `ac215-aaron` now runs the local preparation,
answer update, follow-up planning and report pipeline. Saved graph/replay views
were checked against real model state. The first live audit also found semantic
overstatement and premature closure, so execution success is not interview-quality
validation. See [verification](docs/verification.md) for the separate RAG result,
retained failed attempts and remaining deployment checks.

The supplied Compose configuration has exactly three services: **db** (PostgreSQL/pgvector), **ingest** (one-shot collection and indexing), and **app** (FastAPI/UI and orchestration). The app waits for database health and successful ingestion. Compose uses real SentenceTransformers embeddings even when interview mode is the scripted demo.

The image builds from the tracked `resources/corpus/` inputs. A clean clone does
not need manually supplied inventory/cards; package installation, embedding
weights and current source collection still need network access or prepared
caches. Exact frozen-release replay is a separate provisioning choice.

### Building the deployed image: the frozen release has to be staged

That last sentence — *"exact frozen-release replay is a separate provisioning
choice"* — described a gap that turned into a real problem. The image the
cluster runs is pinned to a frozen release and sets

```
CORPUS_RELEASE_MANIFEST=/app/data/releases/ms2-local-v2.json
```

`corpus_release.verify_release` runs at start-up, before any database, model or
network work, and raises rather than serving a corpus it cannot identify.

**The recipe for that image was never missing.** `Dockerfile.preview` has always
had it: layer the frozen release onto a base image, verify it, warm the embedding
cache at the revision the release pins, switch the libraries offline. What was
missing was a published home for the bytes. That file's own first line says it
expects *"a temporary context containing this file and the verified frozen data/
release tree"* — and assembling that context was the one step nobody had
automated. The snapshot lives under `data/`, which is gitignored (the inventory
records the source material's redistribution rights as `unassessed`, so it is
not ours to put in a public repository) and excluded by `.dockerignore` too, so
the context was put together by hand and nothing recorded from where.

The image in the registry worked. A rebuild that skipped that stage produced a
container which started and then exited:

```
ReleaseError: Required local corpus file is missing: ms2-local-v2.json
```

That made every change to this component undeployable, and made that one image
a single point of failure — if it were deleted from Artifact Registry the
service could not be restored. It was [issue
#50](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/issues/50).

**The release now lives in the bucket and the build fetches it.** This is the
same shape of answer as `api-service/fetch_model.py`: keep the payload in an
artifact store, name a version, fetch it at build time, verify it.

```sh
./build.sh                              # both stages, default release
CORPUS_RELEASE=ms2-local-v3 ./build.sh  # a different release
CORPUS_SOURCE=disk ./build.sh           # use the snapshot already under ./data
```

There are two stages, and they are not interchangeable:

| | |
|---|---|
| `Dockerfile` | the service from tracked source. **No corpus release, no embedding weights** — deliberately, so a clean clone can `docker compose up --build` and collect both at run time. This is the local demo image. |
| `Dockerfile.preview` | the image the cluster runs. The release goes in, is verified, the embedding cache is warmed at the pinned revision, and the libraries go offline. Built in its own context, because `data/` is in `.dockerignore` and so cannot come from the main one. |

`fetch_corpus.py` stages
`gs://ac215-accelerator-data/corpus-releases/<release>/data` into that context
and verifies it with the service's own `verify_release` — every file's size and
sha256 against the manifest, the file set matching exactly, the inventory
version agreeing, and the chunk descriptors re-derived. Using the service's own
checker rather than a copy of it means a build cannot pass a check the container
then fails. A build that cannot reach the bucket, or that fetches something
which does not verify, stops there instead of producing an image that starts and
then exits. It also writes `corpus_source.json`, which `Dockerfile.preview`
carries into the image, so a running container can say where its corpus came
from.

Cloud Build runs the same verification with `--shallow`, which does the
byte-level checks using only the standard library: the full verifier imports the
retrieval module, and installing torch to hash files would add minutes to every
build. `Dockerfile.preview` then runs the full check inside the image, where the
dependencies already are.

**The embedding weights matter as much as the corpus.** They are an 88MB cache
at `/cache`, warmed by `Dockerfile.preview` at the revision the release pins,
and the image sets `HF_HUB_OFFLINE=1`. The cluster has no route to
`huggingface.co`, so an image built without that stage starts and dies on

```
OSError: We couldn't connect to 'https://huggingface.co' to load the files
```

which is a different failure from the missing corpus and looks nothing like it.

**Publishing a new release.** Freeze it, then upload it before building an image
from it — an image built with `CORPUS_SOURCE=disk` records that nothing
identifies which published release it holds:

```sh
uv run python -m interviewer.corpus_release freeze --release-id ms2-local-v3
gcloud storage rsync -r data \
  gs://ac215-accelerator-data/corpus-releases/ms2-local-v3/data --project=ac215-aaron
```

The bucket is private and stays private. A frozen release is immutable bytes; if
they are lost, no manifest can recreate them, which is the whole reason they are
in an artifact store rather than only inside a container.

Linux uses PyTorch's explicit CPU wheel index in the lockfile to avoid downloading unnecessary CUDA libraries. This follows the [uv PyTorch integration guidance](https://docs.astral.sh/uv/guides/integration/pytorch/).

```sh
cp .env.example .env
# Edit .env locally if needed; it is ignored by Git.
docker compose up --build
```

Open [localhost:8000](http://localhost:8000). The default `INTERVIEW_MODE=demo` still makes no LLM requests. First use downloads the pinned embedding weights and fetches source documents; allow time and network access for both. Named volumes preserve PostgreSQL data, source snapshots and embedding caches. Raw and normalized sources mount into their own subdirectories, leaving the image's inventory and cards available. `docker compose down` preserves these volumes; adding `--volumes` deletes them.

For live interviews, configure `INTERVIEW_MODE=live` and your `OPENAI_API_KEY` in the local `.env`, then recreate the services with `docker compose up --build`. The baseline runtime uses the official OpenAI Responses API, structured outputs, `gpt-6.1-sol`, and medium reasoning effort. Access depends on the API project. Failed calls produce visible retryable errors; they never silently substitute scripted answers.

The optional live smoke command exercises a synthetic application and one answer
through Finish against the configured index. Its artifact contains `session`,
explicit `checks`, and `passed`; it exits nonzero unless the complete live flow,
original-source retrieval, frozen evaluations and report are verified:

```sh
docker compose exec app python scripts/live_smoke.py
docker compose cp app:/app/evidence/live_smoke.json evidence/live_smoke.json
```

For direct host execution, install extras with `uv sync --frozen --extra postgres --extra embeddings` and explicitly export `OPENAI_API_KEY`, `INTERVIEW_MODE=live`, `EMBEDDING_BACKEND=sentence_transformers`, and a reachable `DATABASE_URL`. Then run ingestion and `uv run --frozen --extra postgres --extra embeddings python scripts/live_smoke.py`. **Direct uv commands do not load `.env` automatically.** The Compose database is internal to its network and does not publish a host port.

Docker remains unavailable on the original development host. On 9 November, the separate course VM ran the actual application/interview containers with PostgreSQL 17.6, pgvector 0.8.0 and the frozen 20-source, six-card corpus: the real HTTP lifecycle and restart checks passed, and all 50 ranked development-query chunks matched SQLite. This used scripted reasoning, not live OpenAI or Gemini. The [container/cloud verification record](docs/ms3-cloud-verification.md) separates that completed test from current private Cloud Run access checks and live Gemini attempts. The default interactive demo above still uses token hashing; retrieval parity for ten development queries does not establish general passage or interview quality.

## Structure and extension points

| Location | Responsibility |
|---|---|
| `src/interviewer/models.py` | Typed evidence, inquiry, graph, assessment and action contracts. |
| `src/interviewer/controller.py` | Prepare/start/update/retrieve/plan/select/finish loop, timing and recovery. |
| `src/interviewer/state.py` | ID remapping, provenance/reference checks, contract transitions and deterministic selection. |
| `src/interviewer/ports.py` | Shared reasoning and retrieval interfaces for team adapters. |
| `src/interviewer/providers.py`, `demo_provider.py`, `live_provider.py`, `google_provider.py` | Lazy provider factory and separately removable scripted/OpenAI/Google adapters. |
| `src/interviewer/explanations.py` | Read-only, historical evidence and decision explanations. |
| `src/interviewer/graph_view.py`, `static/graph.js` | Exact saved-state graph projection and independently removable explorer. |
| `src/interviewer/evolution.py`, `static/evolution.js` | Read-only changes, saved selection strategy and timeline playback. |
| `src/interviewer/contrast_demo.py`, `demo_api.py`, `scripts/contrast_demo.py` | Optional synthetic branches sharing one preparation; separate from the reusable interview API. |
| `src/interviewer/evaluation.py` | Pure qualitative pre/post venture assessments and comparison, without additional model calls. |
| `src/interviewer/retrieval.py`, `ingest.py` | Source collection, compatible document/query embeddings and scoped retrieval. |
| `src/interviewer/corpus_release.py`, `scripts/rag_demo.py` | Immutable public corpus releases, fail-closed replay, and query-to-context evidence. |
| `src/interviewer/storage.py` | SQLite/PostgreSQL persistence, revision compare-and-swap and session serialization. |
| `config/`, `prompts/` | Versioned operator configuration and prompt templates. |
| `src/interviewer/bootstrap.py`, `paths.py` | Replaceable adapter wiring and explicit asset/data paths. |
| `src/interviewer/api.py`, `static/` | Prefixable HTTP router and optional founder/reviewer UI. |

Profiles, rubric, policy, runtime, lenses and prompts are snapshotted and hashed per session. Editing configuration affects new sessions; existing interviews keep their original configuration. Pre/post assessments and the final report are deterministic projections of stored evidence. The completed report includes the assessment comparison; saved but unassessed answers remain explicitly unassessed. Decisions experiments are off and were not exercised.

The [architecture guide](docs/architecture.md) describes how to add a profile, reasoning adapter, retrieval backend or evidence type while preserving provenance, budgets and recovery. The [wireframe](docs/wireframe.md) documents the UI. Interactive API documentation is available at [localhost:8000/docs](http://localhost:8000/docs) while the app runs.

## MS2 handoff

The source includes a uv lockfile, Dockerfile/Compose pipeline, source inventory, tests and UI wireframe. This working copy also retains generated source manifests, synthetic traces and retrieval examples as ignored local artifacts. The implementation follows the [AC215 MS2 requirements](https://harvard-iacs.github.io/2026-AC215/milestone2/), with the current MS3 results and remaining limits linked above. Component publication, reviewed milestone-branch merge and course submission are separate steps; inspect the actual Git state before preparing the course handoff.

Engineering references: [Responses structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses), [GPT-6.1 Sol model documentation](https://developers.openai.com/api/docs/models/gpt-6.1-sol), and [reasoning configuration](https://developers.openai.com/api/docs/guides/reasoning). These implementation references are separate from the interview retrieval corpus.
