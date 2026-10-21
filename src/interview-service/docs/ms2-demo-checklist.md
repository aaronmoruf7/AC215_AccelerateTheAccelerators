# MS2 demonstration and integration checklist

Updated 20 October 2026 (America/New_York). This checklist separates checks
executed locally from teammate-reported environment setup and integration work
still awaiting execution. It does not claim a complete live Gemini interview.

## How the contributions fit

| Workstream | Existing contribution | Connection to this component |
|---|---|---|
| Part 1: team repository | Course-template repository, `milestone2` branch, team Git and folder rules | Add `src/interview-service` on its own reviewed branch; retain package name `interviewer`. |
| Part 2: container environments | Team setup guide reports working Docker examples on a laptop and `ac215-dev` in `ac215-aaron` | Those hosts can build and run this component's application, ingestion and pgvector containers. The component stack still needs to be executed there. |
| Interview application | UI/API, RAG, evidence graph, scripted demo, optional Gemini investigation and pre/post evaluation | Supply the working application workload, source contracts, examples and local checks. |
| Shared integration | Tracked source inputs, selected Compose stack, persistence and service access | Select current collection or externally provisioned frozen replay, run the component stack and capture actual results. |

```mermaid
flowchart LR
    R[Team milestone2 repository] --> C[src/interview-service]
    H[Teammate Docker laptop or GCP VM] --> S[Component Compose project]
    C --> S
    A[Tracked inputs or external frozen release] --> I[Ingestion]
    S --> I
    I --> D[(PostgreSQL + pgvector)]
    D <--> W[Interview API and UI]
    W --> B[Browser on localhost 8002]
    W -. optional experimental live mode .-> V[Vertex AI Gemini]
```

Recommended MS2 boundary: run the component's existing three-service Compose
project independently on the teammate's Docker host, using port 8002 in the team
checkout. The team owner can enable the root Compose include after the component
PR merges, or retain the standalone stack. A later team gateway can call the API or mount
`create_router(controller)`; the standalone UI is optional.

At the updated team base `a424722`, root Compose defines the team's ML pipeline
and leaves `src/interview-service/compose.yaml` as a commented include pending
PR #5. After merging, the environment owner can enable that include and verify
the combined stack. This source configuration is not evidence that the interview
containers have run. Recheck the actual team base and service configuration at
integration time; retain this component's pgvector adapter and data boundaries.

## Acceptance checklist

Use **verified locally**, **reported by teammate**, **pending**, and **not
applicable** as distinct statuses. Link the actual evidence when completing a row.

| Requirement / check | Current status and evidence | Next action / responsible role |
|---|---|---|
| Repository and graded branch | Local contribution branch based on the inspected `milestone2`; no direct graded-branch change | Publish the contribution branch as a draft PR; teammate review and integration evidence are required before merging into `milestone2`. |
| Docker environment on laptop/VM | Reported in the team's `docs/environment-setup.md`; not re-executed by this check | Environment owner supplies setup screenshots/logs and verifies Compose v2 availability. |
| Dependency reproducibility | Verified locally before the resource migration: new empty-cache Python 3.10.14 environment installed all locked extras/dev dependencies; 639 tests, Ruff, dependency consistency and offline lock checks passed | Evidence: `evidence/prepush-ms2-02/validation-summary.json`. That recorded run used local asset sidecars; this is not a container pass. Recheck the migrated clean-checkout path separately. |
| Git-only resource packaging | Verified locally after migration: an archived Git tree without component `data/` or `evidence/` passed 652 tests, Ruff and offline lock checks using the existing locked environment | Evidence: `evidence/resource-packaging-01/clean-validation.json`. Includes Docker COPY-input and isolated scripted-flow regressions; actual Docker execution remains pending. |
| Durable inputs and frozen asset delivery | Inventory/cards are tracked under `resources/corpus/`; generated/downloaded/frozen assets and evidence remain outside Git. Exact frozen replay still needs approved asset delivery; no DVC pointers/configuration are currently present | Use tracked inputs for the fresh demo/current collection. Data/environment owner supplies the matching manifest/snapshot through an approved versioned mechanism when exact replay is required. |
| Collection, chunking and semantic retrieval | Fresh local-stage proof passed: 20 originals + 6 cards, 199 chunks; 3 RAG examples and 10 corpus checks | Show `rag.json`, chunk/source identity, query and returned context. Local SQLite evidence does not establish pgvector execution. |
| One-command container pipeline | Component Compose defines healthy database → successful ingestion → app startup; execution pending | Environment/component owners run the chosen data mode below and capture actual logs/health. |
| Data version for each component | Frozen release manifest and embedding revision exist locally; stock Compose instead collects current originals | Explicitly choose frozen replay or current collection and record the actual version/hashes used by ingest and app. |
| Query-to-context example | Generated by `scripts/local_demo.py` / `scripts/rag_demo.py` | Include an example query, filters, exact returned passage, source URL/ID, chunk ID and release digest. |
| Working app and backend | Scripted interview, graph/replay, contrast branches and qualitative evaluations have local tests and UI evidence | Demonstrate Prepare → Start → answer → Finish with visible API-backed saved state. |
| Mock-up / wireframe | `docs/wireframe.md` and current UI screenshots exist | Include the current desktop screenshot and workflow in submission. |
| M1 design refinement | Implemented modular providers, graph/replay and separate evaluation layers are documented | Team adds its actual M1 feedback and response; do not invent feedback. |
| Vision/other modalities | Current scope is text interview and document/text retrieval | Mark not applicable if that remains the team's declared scope. If scope changes, reassess this rubric row. |
| Live Gemini demonstration | Real research/review traces exist; latest full integration attempts remain incomplete | Show a labeled replay with its recorded limitations. Advanced live repairs are deferred in `post-ms2-backlog.md`. |
| Final submission | Pending integration evidence, reviewed PR and submission commit | Team records final commit, commands, artifact locations and who ran the checks. |

## Recorded local rehearsal

The fresh rehearsal in `evidence/prepush-ms2-02/local-stage/` passed 3 RAG
examples, 10 corpus checks, 11 interview checks and 12 contrast checks. Six
finished synthetic interviews have pinned pre/post/comparison evaluations; four
contrast branches produce eight verified evolution views. It used real cached
MiniLM and frozen SQLite retrieval, with zero paid calls or source fetches. The
new demo database is separate from all live sessions. Two earlier environment
launch failures were retained; `command.json` records the successful source and
cache settings. See `prepush-proof.json` for exact records and limits.

## Run the local proof without paid model calls

Run from the component directory after provisioning the matching frozen release
manifest/snapshot and the pinned embedding model. Tracked inventory/cards alone
do not reproduce those historical downloaded bytes. The output directory must be new:

```bash
uv sync --frozen --extra embeddings
HF_HUB_OFFLINE=1 SENTENCE_TRANSFORMERS_HOME=data/cache/embeddings \
  HF_HOME=data/cache/huggingface \
  uv run --frozen --extra embeddings python scripts/local_demo.py \
  --release data/releases/ms2-local-v2.json \
  --output evidence/ms2-rehearsal-01
```

`HF_HUB_OFFLINE=1` assumes the model is already cached. Downloading that pinned
model is a setup step on a new host. The local-stage runner does not fetch source
pages or call an LLM; it creates a separate SQLite database and writes RAG,
interview, contrasting-answer and evolution evidence. This is a semantic retrieval
test with scripted reasoning, not a live reasoning-quality test.

For the UI, after setup:

```bash
make demo-pinned PORT=8002
```

This uses real semantic retrieval and explicitly scripted interview behavior.
It is separate from the existing local live-history server on port 8003.

## Container handoff: choose and record the data mode

Prerequisites are Docker with Compose v2, a new component checkout, and
network/cache access for locked packages and embedding weights. The tracked
`resources/corpus/sources.yaml` and `resources/corpus/cards/operational.yaml`
provide the image's durable corpus inputs. A clean clone can build this path
without a manual inventory/card handoff; downloaded sources and runtime outputs
remain under ignored `data/` or container volumes. Exact frozen replay needs the
additional assets in Option B.

### Option A: existing current-collection stack

From `src/interview-service` in the team checkout:

```bash
docker compose version
docker compose config --quiet
INTERVIEW_MODE=demo INTERVIEWER_ORCHESTRATION=legacy \
  docker compose up --build -d
docker compose ps -a
docker compose logs --no-color ingest
curl -fsS http://127.0.0.1:8002/api/health
docker compose exec -T db psql -U interviewer -d interviewer \
  -c "SELECT extname, extversion FROM pg_extension WHERE extname='vector';"
```

The root development checkout uses port 8000 by default; the team component
uses 8002. The above commands are a handoff procedure, not evidence they have
run. Record the checkout/lockfile hash, source snapshot hashes and embedding
revision from this actual collection. Do not label it `ms2-local-v2`: websites
may have changed since the frozen local release.

### Option B: reproduce the frozen local release

Provision `data/releases/ms2-local-v2.json` and its exact matching
`data/runtime/corpus-releases/ms2-local-v2/` tree; these frozen assets are separate
from the tracked current inventory/cards. The component owner and environment owner should prepare a component-local
override that:

1. Mounts that manifest and snapshot tree into both ingest and app, at the paths
   they will use inside the container.
2. Replaces ingestion's `--collect` command with
   `python -m interviewer.corpus_release replay --release <container-manifest>
   --database-url <component-database-url>` using the same configured database.
3. Passes `CORPUS_RELEASE_MANIFEST=<container-manifest>` to the app and shares the
   pinned embedding cache/model settings.
4. Runs with `INTERVIEW_MODE=demo`, verifies the release digest, and records the
   override file/command alongside the result.

This override has not been implemented or executed by the local checks. Keep
database credentials in the normal environment; do not paste expanded URLs or
tokens into logs. A versioned copy of the reviewed override should accompany the
container evidence when the team implements it.

### Container acceptance

- Ingest exits zero; app/database report healthy; vector extension is present.
- A query returns the expected source/chunk context with the selected version.
- One scripted interview reaches Finish; pre/post evaluation, graph changes and
  replay display correctly; unknowns remain visible.
- Restart preserves saved state. Use a synthetic session for this check.
- Save actual logs/screenshots and image identifiers; do not commit local data,
  credentials or generated evidence contrary to the team's policy.

The existing VM uses Container-Optimized OS. Its Docker example does not prove
Compose v2 is installed. The environment owner should choose the supported
Compose execution method before the rehearsal. Keep the app bound to localhost;
for access to the existing VM, an operator can use:

```bash
gcloud compute ssh ac215-dev --project=ac215-aaron --zone=us-east1-b \
  -- -N -L 8002:127.0.0.1:8002
```

No VM is started, stopped or reconfigured by this checklist. Optional live
Gemini calls additionally require the container's own ADC/VM identity and
appropriate Vertex access; laptop sign-in does not automatically authenticate a
container. These are separate from the scripted MS2 demonstration.

## Five-minute presentation sequence

1. **Foundation:** identify the repository branch, component boundary, chosen data
   version and Docker/VM evidence. Show the pipeline diagram.
2. **Retrieval:** show one query → chunk/context/source result. Explain the
   distinction between general venture guidance and applicant-specific evidence.
3. **Interview:** load the synthetic industrial brief, Prepare, view the frozen
   pre-evaluation, Start, and show one answer changing the evidence graph.
4. **Strategy and correction:** use the contrasting-answer demo or saved scripted
   correction to show the next question, retained uncertainty and historical
   replay. Label scripted reasoning and recorded live replays clearly.
5. **Evaluation:** Finish, compare pre/post findings and open gaps. Optionally show
   a saved Gemini rejection/repair trace, stating that the latest full live pass
   is still outstanding and listed for after MS2.

For a shorter presentation, preload the synthetic comparison branches. Do not
depend on a fresh paid interview completing during the presentation. Keep the
recorded failures available for questions and distinguish execution checks from
judgment quality.
