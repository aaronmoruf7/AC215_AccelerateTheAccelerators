# Team integration preparation

This is an additive component under `src/interview-service`; its Python package
remains `interviewer`. The shared root `docker-compose.yml`, existing services,
and team root instructions are unchanged. This is a source contribution for draft review,
not a validated team deployment. The integration gates below remain open.

## Tracked application resources and external data

The public-source catalog and six project-authored guidance cards are versioned
application inputs under `resources/corpus/`. They contain collection metadata
and authored interview guidance, not downloaded articles, licensed datasets,
credentials or applicant records. The Dockerfile copies this tracked directory;
a fresh clone no longer needs the separate inventory/card ZIP to build the image
or run the basic scripted demo. Future changes to these inputs belong in the same
reviewed branch as the consuming code.

Every `data/` and `evidence/` file still remains ignored. Downloaded source bodies,
normalized documents, caches, release manifests/snapshots, generated reports and
session databases are not part of this source contribution. The component's
`uv.lock` exception remains scoped; no broader data or secret rule was relaxed.
The source exporter includes `resources/corpus/` and excludes all `data/` files,
including legacy inventory/card copies and frozen release metadata.

For current collection, Compose uses the tracked catalog to fetch the sources,
loads the pinned embedding model and indexes into pgvector. This still needs
network access and an actual container run. Incomplete collection fails ingestion,
which blocks app startup; inspect and retain its reports before removing the
container. No source-fetch or Docker pass is implied by resource inclusion.

For exact `ms2-local-v2` replay, provision its manifest and matching
`data/runtime/corpus-releases/ms2-local-v2/` snapshot tree through the approved
external asset workflow, then run
`python -m interviewer.corpus_release verify --release <manifest>`.
No bucket location or DVC pipeline has been invented here. Tracked catalog/cards
alone do not reproduce historical website bytes or the exact 199-chunk release.

`INTERVIEWER_ROOT` selects assets/config/prompts; `INTERVIEWER_DATA_DIR` selects
writable output. Default loaders prefer tracked resources to stale default
`data/sources.yaml`/`data/cards/` copies. Explicit input paths and inputs in a
custom external data directory still override them, and legacy roots without
resources remain supported. Frozen release paths and hashes stay unchanged.
See `docs/integration.md` and `resources/README.md` for the contracts.

## Local service boundary

Run from this directory. The basic scripted demo uses the tracked cards:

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
`127.0.0.1:${INTERVIEWER_PORT:-8002}:8000` and defines its own pgvector database.
At team base `a424722`, root Compose leaves an include of this file commented
pending PR #5. The environment owner can enable that include after merge and
verify the combined stack; this change does not edit the shared root Compose.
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
`uv sync --frozen --extra postgres --extra embeddings`. Use the component's
`pgvector/pgvector` service or an explicitly configured compatible database.
Any future shared-database choice requires an agreed extension/image, schema,
access and migration plan; ordinary PostgreSQL alone does not provide pgvector.

There is no Chroma retrieval adapter in this implementation. It cannot be
substituted by changing `DATABASE_URL`; use the retrieval/storage ports if the
team selects a different index later.

## MS2 integration gates before merge

Review the tracked resources and source changes, reproduce installation/tests,
and test Docker build, collection, pgvector, health and persistence on the agreed
host. Provision external frozen assets only when exact release replay is selected.
Decide with the team how it joins their shared stack. Live execution evidence is local and ignored; it is not a
general semantic-quality guarantee. Local authored commits preserve the component
contribution. Publish through a draft PR and complete these integration gates before merge. Follow the parent
`AGENTS.md` and `CLAUDE.md` for team review and publishing.

## Latest verification and remaining repair work

After resource migration, a temporary Git archive checkout without component
`data/` or `evidence/` passed **652 tests**, Ruff and the offline lock check.
Imports resolved to that checkout, using the previously installed locked
Python 3.10.14 environment. Regression checks cover shipped Docker COPY inputs,
resource overrides, source export, unchanged frozen bytes, and a network-denied
scripted interview with graph/replay and evaluations. This closes the missing
tracked-input problem. It does not establish Docker execution, a fresh package
installation, source-fetch availability or live model quality. Local proof:
`evidence/resource-packaging-01/clean-validation.json` in the development workspace.

Before the resource migration, the relocated component passed **639 offline
tests** and Ruff in a new Python 3.10.14 environment and an initially empty package
cache, installed with `uv sync --frozen --all-extras --group dev`. Isolated imports resolved to
this component; dependency consistency and offline lock checks also passed.
The original environment was unchanged. Evidence is retained locally in
`evidence/prepush-ms2-02/validation-summary.json` in the development workspace.
Tests still used ignored authored inventory/cards/release metadata. This proves
fresh dependency installation, not fresh-clone asset availability, Docker build,
or execution of the shared stack.

Use the [MS2 demo and integration checklist](ms2-demo-checklist.md) for the
chosen data version, query-to-context proof, scripted presentation sequence and
teammate-owned container checks. Any selected frozen-asset delivery, clean host
setup and container/health/data-version verification remain MS2 gates; the experimental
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
MS2 still includes clean setup and the team's composed container/health/data-version
checks, plus approved external delivery if frozen replay is selected. Those
integration requirements are **not deferred**.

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
capability even when transport, references and model review pass. Docker/Compose
and pgvector runtime checks remain integration prerequisites; external snapshots
are needed for the frozen replay option. This is a reviewable local source candidate,
not a claim of a complete live or fresh-clone deployment pass.
