# Team integration preparation

This is an additive component under `src/interview-service`; its Python package
remains `interviewer`. The shared root `docker-compose.yml`, existing services,
and team root instructions are unchanged. This is a source contribution for draft review,
not a validated team deployment. The integration gates below remain open.

## Data and asset prerequisite

The team prohibits committing data. Every `data/` and `evidence/` file in this
component remains ignored, including authored guidance cards, source inventory,
release manifests, downloaded material, generated reports, and session state.
Do not force-add those files. The component `.gitignore` only makes a scoped
exception for its own `uv.lock`; it does not relax the team's JSON/data rules.

The local preparation copy includes ignored authored cards, source inventory,
and release metadata so source tests can run. Those sidecars are not in the Git
candidate. A fresh clone of the eventual source-only change is **not yet a
standalone corpus demo or Docker build**: `Dockerfile` expects
`data/sources.yaml` and `data/cards/`, and meaningful retrieval needs its assets.

Before team integration, agree on versioned asset delivery through the team's
approved bucket/DVC workflow. Supply the matching source inventory and cards;
for pinned semantic RAG also supply the release manifest and exact
`runtime/corpus-releases/<release-id>/` snapshots, then verify that release with
`python -m interviewer.corpus_release verify --release <manifest>`.
No bucket location or DVC pipeline has been invented or configured here.
The copied metadata alone does not reproduce the downloaded corpus.

Assets/config/prompts can be selected using `INTERVIEWER_ROOT`; generated
corpus/cache/runtime files can live separately under `INTERVIEWER_DATA_DIR`.
`CORPUS_RELEASE_MANIFEST` must point to an available manifest and matching local
snapshot tree. See `docs/integration.md` and `docs/corpus.md` for the contracts.

## Local service boundary

Run from this directory. After provisioning the required assets:

```bash
uv sync --frozen
make demo PORT=8002
# Health: http://127.0.0.1:8002/api/health
```

This basic demo uses scripted reasoning and hash retrieval. It makes no paid
model calls and does not validate Gemini or semantic retrieval quality. The
optional UI, headless app factory, and Python controller remain separable;
`create_router(controller)` can be included under a host-selected prefix.

The component's own `compose.yaml` binds
`127.0.0.1:${INTERVIEWER_PORT:-8002}:8000`. It defines a separate pgvector
database and does not attach itself to or modify the team's root Compose stack.
Docker is unavailable in the preparation environment, so neither the image nor
this Compose stack has been built or started here. Tests that pass locally do
not establish container compatibility. Coordinate root Compose/network changes
with the team before making them.

## Environment names and Gemini

The team template and component use different names. Explicitly map the chosen
team environment when launching the component; `uv` does not load `.env`
automatically for direct host commands:

```bash
export GOOGLE_CLOUD_PROJECT="${GCP_PROJECT_ID:?set the approved team project}"
export GOOGLE_CLOUD_LOCATION="${VERTEX_AI_LOCATION:?select a supported Vertex location}"
export INTERVIEW_MODE=live
export INTERVIEWER_LLM_PROVIDER=google_vertex
export INTERVIEWER_ORCHESTRATION=investigation_v1
uv sync --frozen --extra google --extra embeddings
```

Team cloud work is restricted to `ac215-aaron`. The current recorded Gemini
validation used `global`; the team's template location is not automatically a
compatible choice for every model. This preparation performs no cloud calls or
resource creation. Credentials come from ADC/the host; keep any credential file
outside Git and follow team policy. Do not copy credentials into this component
or its source export. See `docs/gcp.md` for the current live setup and limits.

## Persistence and retrieval adapters

SQLite is supported for local state and retrieval. The PostgreSQL retrieval
adapter requires the pgvector extension and its package dependencies:
`uv sync --frozen --extra postgres --extra embeddings`. The team's current
`postgres:16-alpine` service is ordinary PostgreSQL; it has not been verified or
modified to provide pgvector. Sharing it requires an agreed extension/image,
database/schema, access, and migration plan. Do not assume the component's
separate `pgvector/pgvector` Compose service is the same database.

There is no Chroma retrieval adapter in this implementation. The team's Chroma
service cannot be substituted by changing `DATABASE_URL`. Use the existing
retrieval/storage ports to add such an adapter explicitly if the team selects it.

## MS2 integration gates before merge

Provision assets outside Git, review the source-only candidate and secret/size
scan, reproduce installation/tests, and test the component Docker build and
health endpoint where Docker is available. Decide with the team how it joins
their shared stack. Live execution evidence is local and ignored; it is not a
general semantic-quality guarantee. Local authored commits preserve the component contribution. Publish through a
draft PR and complete these integration gates before merge. Follow the parent
`AGENTS.md` and `CLAUDE.md` for team review and publishing.

## Latest verification and remaining repair work

The relocated component passed **639 offline tests** and Ruff in a genuinely
new Python 3.10.14 environment and an initially empty package cache, installed
with `uv sync --frozen --all-extras --group dev`. Isolated imports resolved to
this component; dependency consistency and offline lock checks also passed.
The original environment was unchanged. Evidence is retained locally in
`evidence/prepush-ms2-02/validation-summary.json` in the development workspace.
Tests still used ignored authored inventory/cards/release metadata. This proves
fresh dependency installation, not fresh-clone asset availability, Docker build,
or execution of the shared stack.

Use the [MS2 demo and integration checklist](ms2-demo-checklist.md) for the
chosen data version, query-to-context proof, scripted presentation sequence and
teammate-owned container checks. External asset delivery, clean host setup and
container/health/data-version verification remain MS2 gates; the experimental
live-loop deficiencies below are deferred until after MS2.

Two live synthetic interview attempts remain documented failures. The first
finished at revision 119 with 31 saved call records and two founder answers,
but only the first answer was assessed; the post-evaluation keeps the second
answer as an unassessed gap. The fresh runtime 1.1.2 retest stopped during
preparation at revision 69 after 19 saved call records, before an opening
question, founder answers, or pre/post evaluation. Accepted state and rejected
proposals were retained, and no exhausted budget was reset. No further paid
rerun was started. See [verification](verification.md) and the
[live walkthrough](live-walkthrough.md); their screenshots and session evidence
are local ignored artifacts and are absent from this source-only Git candidate.

The user has deferred advanced live reasoning repairs until after MS2. The
[post-MS2 backlog](post-ms2-backlog.md) records their evidence, scope and completion
criteria; this is not a scheduled run or a claim that the issues are resolved.
MS2 still includes approved external asset delivery, clean setup, and the team's
composed container/health/data-version checks. Those integration requirements
are **not deferred**.

Deferred implementation work before another complete live validation:

- Give repair requests one coherent ID namespace. Original temporary IDs and
  canonical IDs from an unaccepted preview currently appear together; a repair
  copied the unaccepted IDs, which authoritative validation correctly rejected.
- Extend bounded structural diagnostics to evidence-required statuses. An empty
  attributed-evidence link was already present beside ID faults but surfaced
  only after those IDs were repaired. Preserve the authoritative evidence gate.
- Match independent-assessor evidence eligibility to the actual information
  requirement. Attributed public comparison can inform competitor features,
  while company-specific buyer preference needs applicant evidence. The current
  source-only assessor cannot see public comparison passages and can impose a
  stronger evidence requirement than the contract allows. Keep proposed labels
  out of independent assessment and do not treat public context as applicant proof.

Human semantic review is still required: accepted interpretations can overstate
capability even when transport, references and model review pass. Docker/Compose,
approved external asset delivery, and the pgvector/shared-database decision above
remain integration prerequisites. This is a reviewable local source candidate,
not a claim of a complete live or fresh-clone deployment pass.
