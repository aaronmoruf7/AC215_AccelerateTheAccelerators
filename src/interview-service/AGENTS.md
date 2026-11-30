# Working on the interview component

Read this file together with any parent repository instructions. Parent team
rules still apply when this directory is copied into a larger repository.

## Start here

- `README.md`: local commands and available modes.
- `docs/architecture.md`: the two runtime engines and module boundaries.
- `docs/investigation.md`: Gemini strategy, online research and review contracts.
- `docs/integration.md`: headless/API/Python integration and optional layers.
- `docs/verification.md`: what has actually run and known judgment limitations.
- `docs/post-ms2-backlog.md`: deferred deficiencies, evidence and completion criteria.
- `docs/ms2-demo-checklist.md`: rubric mapping, demo sequence and team integration checks.
- `CONTRIBUTIONS.md`: scoped attribution for this component.
- `docs/ms4-design.md`, `docs/ms4-testing.md`, `docs/ms4-verification.md`: current UI boundaries, independent container/CI and measured verification.

From this component directory: `make setup`, `make demo`, `make test`, `make lint`.
`make demo PORT=8002` avoids another team's API port. The basic demo uses scripted
reasoning and hash vectors; it does not establish Gemini or semantic RAG quality.
`make handoff` creates an allowlisted local source snapshot without publishing it.

## Module map

| Area | Entry points |
| --- | --- |
| Typed graph and state | `src/interviewer/models.py`, `state.py` |
| Engine dispatch and public operations | `controller.py`, `bootstrap.py` |
| Gemini durable loop | `investigation.py`, `investigation_models.py`, `investigation_provider.py` |
| Independent requirement sufficiency | `requirement_evidence.py` |
| Consequential review and correction dependencies | `consequential_review.py` |
| Durable bounded review batches | `review_batching.py`; exact same-proposal check retention and counted durable attempts in `investigation.py` |
| Review field guidance and exact feedback deduplication | `review_feedback.py`; request projection only, never changes saved reviews or acceptance gates |
| Aggregate structural repair diagnostics | `structural_diagnostics.py`; final validation remains in `state.py` |
| Providers and network boundaries | `ports.py`, `providers.py`, `google_provider.py`, `live_provider.py`, `web_research.py` |
| RAG and releases | `retrieval.py`, `ingest.py`, `corpus_release.py` |
| Persistence | `storage.py` |
| Read-only projections | `graph_view.py`, `evolution.py`, `evaluation.py`, `reviewer_view.py`, `explanations.py` |
| HTTP and optional UI | `api.py`, `demo_api.py`, `static/` |
| Behavior settings | `config/`, `prompts/`; pinned into each new session |

Paths in the table after the first entry are relative to `src/interviewer/`.
Keep the import package `interviewer` stable. A descriptive outer component name
does not require renaming every Python import or serialized contract.

Durable corpus inputs live at component-root paths
`resources/corpus/sources.yaml` and `resources/corpus/cards/operational.yaml`.
Edit and version these tracked files; do not put new source configuration in
ignored `data/`. The path helpers prefer explicit inputs, then existing inputs in
a nondefault external data directory, then canonical resources. Legacy default
`data/sources.yaml` and `data/cards/` are fallbacks only when canonical resources
are absent. Preserve explicit/custom-root compatibility when changing resolution.
Downloaded sources, caches, databases and frozen release assets remain generated
or externally provisioned data. Never rewrite a frozen snapshot to match a source
edit; collect and freeze a new release instead.

## Preserve these boundaries

- Persist the exact applicant answer before inference. Claims retain exact quotes
  and attribution; corrections append superseding claims rather than erase history.
- Keep proposed updates separate from accepted state. Review each consequential
  change and recorded correction dependency before acceptance.
- Evidence sufficiency, business direction and interview attention are distinct.
  Moving on, missing information and an adverse observation are not interchangeable.
- General RAG/research context cannot verify company-specific capability or traction.
- Preserve pinned runtime/prompts, budgets, model metadata, revisions and idempotency.
  Do not reset an exhausted budget or edit a saved session to manufacture a pass.
- GET, replay, explanation and evaluation projection must not make model calls.
  Keep tests credential-free. Paid smoke runs require an explicit live invocation.
- Retain failed live artifacts. A provider response succeeding is different from
  a proposal being accepted, and both differ from a human judging it correct.

## Checkpoints and handoff

Use `scripts/live_interview_walkthrough.py` for one explicit live step at a time;
read the actual pending question and use a fixed synthetic fact sheet for demos.
New answer files need unique client message IDs. It saves immutable revisions and
graph/evaluation views; it never invents founder answers or resets limits.

Do not commit credentials, local environment files, session databases, downloaded
sources, caches or generated evidence by accident. The exporter is an allowlist,
not a content-level secret scanner. Review selected files and the destination
repository's data rules before staging. Do not replace teammates' shared Compose
or root instructions as part of copying this component.
