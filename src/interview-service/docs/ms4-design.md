# MS4 interview application design

The interview component keeps its own frontend, API, state and tests. The
application/ranking component can hand it an application and read its results
through HTTP; neither component imports the other's frontend or business logic.

## User interface and ownership

The existing setup screen accepts a proposal, an interview profile and optional
literal background. The founder screen shows the current question, exact
answers, elapsed state and explicit recovery controls. Reviewer opens a compact
summary with evidence-linked interpretations, concerns, unresolved questions and
next information needs. The existing evaluation comparison, graph, strategy
panel, revision changes and replay remain available for deeper inspection.

Deep links select the same saved session: `/?session=<id>&view=interview` or
`/?session=<id>&view=reviewer`. They do not create sessions or call a model.
The reviewer view is a local presentation choice, not a permissions boundary.

The original wireframe is retained in [wireframe.md](wireframe.md). The MS4 verification
record links actual screenshots and distinguishes mock-ups from tested behavior.

The image below renders the three original MS2 wireframe blocks for review.
It was newly rendered from the preserved Markdown on 30 November 2026 UTC; it is
not a historical application screenshot or evidence of a model call.

![Original preparation, interview and reviewer wireframes, newly rendered from the preserved MS2 design source](assets/ms4/ms2-wireframe-rendered.png)

The current user flow is **prepare → inspect the pre-interview assessment →
start → answer → inspect reviewer evidence/graph → finish → compare evaluations**.
The following real container screenshot shows the opening question and answer
box in the scripted browser lifecycle test on 29 November. Its legacy MS2 footer
was subsequently changed to a milestone-neutral label; the screen is labeled
scripted demo and is not a live Gemini result.

![Actual scripted container interview opening with an API-provided question and answer input](assets/ms4/scripted-demo-interview-opening.png)

The corresponding [reviewer view](assets/ms4/scripted-demo-reviewer-desktop.png)
adds the MS4 summary and activity distinctions; the
[graph view](assets/ms4/scripted-demo-evidence-graph.png) shows saved strategy,
changes and evidence relationships. These separately captured synthetic sessions
illustrate the screen flow; they are not presented as one continuous transcript.

## Solution and data flow

```mermaid
flowchart LR
  A[Application API or direct proposal input] --> B[Interview API]
  U[Independent interviewer UI] --> B
  B --> C[Durable interview controller]
  C --> D[Scripted test provider or explicit live Gemini]
  C --> R[Scoped corpus retrieval and optional grounded research]
  C --> S[(Saved answers, accepted graph and revisions)]
  S --> E[Read-only evaluation and reviewer projection]
  E --> U
  E --> A
```

The live investigation engine proposes updates, reviews consequential changes,
and accepts them before changing the evidence graph. Its model, prompts and
budgets remain pinned to the session. The MS4 presentation layer reads the
accepted state; it cannot accept a rejected proposal or redefine sufficiency.

The team's ranker training pipeline runs separately. An interview request does
not train Gemini or the ranker. General RAG/research context cannot verify an
applicant's company-specific capability or traction.

## Technical architecture and data preparation

| Layer | Technology and boundary |
| --- | --- |
| Frontend | Dependency-free HTML/CSS/JavaScript, served from FastAPI; separate modules for session response guards and reviewer rendering |
| API | FastAPI and Pydantic request validation; explicit mutations, versioned read projections and generated OpenAPI |
| Interview state | Controller/engine with SQLite locally or optional PostgreSQL; exact answers, optimistic revisions, message IDs and append-only saved history |
| Inference | Replaceable provider adapters; scripted fixture in default demo, explicit Vertex Gemini investigation loop in live mode |
| Retrieval | Fixed source inventory and authored cards; provenance-preserving chunks; pinned MiniLM embeddings in semantic mode, hash vectors in default demo; SQLite local index or optional PostgreSQL/pgvector |
| Packaging/tests | Frozen uv dependencies, dedicated Docker/Compose entry point, pytest/coverage, Node unit tests and Playwright system tests |

```mermaid
flowchart LR
  I[Versioned source inventory and authored cards] --> N[Collect and normalize public material]
  N --> K[Section-aware chunks with source IDs and hashes]
  K --> V[Embedding and vector index]
  V --> R[Scoped retrieval for interview query]
  P[Exact application and answer text] --> C[Controller]
  R --> C
  C --> M[Provider proposes graph or strategy]
  M --> G[Review and acceptance gates]
  G --> S[Saved accepted graph and state]
  S --> A[API projections]
  A --> U[Interview and reviewer views]
```

The one-command demo ingests only the tracked authored cards, without collection
or model downloads. The semantic/live path verifies a provisioned frozen corpus
release and uses `sentence-transformers/all-MiniLM-L6-v2` at its pinned revision.
Neither embedding inference nor RAG trains Gemini. See
[architecture](architecture.md) and [RAG evaluation](ms3-rag-evaluation.md) for
the existing chunking, namespace, retrieval and evidence-provenance contracts.

## Sequence: one answer and its reviewer view

```mermaid
sequenceDiagram
  participant F as Founder UI
  participant A as Interview API
  participant C as Controller and storage
  participant M as Selected reasoning provider
  participant R as Reviewer UI
  F->>A: POST answer with displayed revision and stable message ID
  A->>C: Save exact answer before inference
  C->>M: Analyze and review within pinned budgets
  loop while preparing or processing
    F->>A: GET saved state
    A-->>F: Saved stage and revision, no inference
  end
  M-->>C: Proposed results
  C->>C: Validate, accept or retain rejection, save next state
  A-->>F: Latest saved interview
  R->>A: GET reviewer view
  A->>C: Read saved state and history
  A-->>R: Interpretations, activity, evidence and limits
```

If an answer response is lost, its saved message ID and exact text identify the
same submission. A stale question or changed answer is not silently rebased to a
new question. Refresh and retries must preserve session identity and budgets.

## Reviewer contract

`GET /api/sessions/{id}/reviewer` returns a versioned read-only projection.
`evaluation.py` remains authoritative for source scope and correction handling;
`reviewer_view.py` joins that evaluation to actual question/answer/assessment
events. The projection distinguishes:

- **Evidence resolution:** sufficiently addressed, partly addressed, still open
  or not applicable.
- **Finding:** the saved business direction, including unfavorable or insufficient
  evidence, without an admission recommendation.
- **Attention:** active, parked or closed for now. Moving on supplies no evidence.
- **Activity:** asked, answered and assessed, with record IDs. Missing historical
  links remain unknown instead of becoming “never asked.”

Summary interpretations cite current eligible evidence. Exact quotations stay
attributed and unverified. Superseded evidence remains inspectable in history;
unassessed answers remain visible but cannot support summary conclusions.
If a recorded conclusion depends on an invalid quote or a mismatched answer
assessment, the reviewer display withholds that conclusion and explains why.
The original labels stay available as history; this does not rewrite the session.
Preparation/current views are provisional. Finish preserves the frozen post
evaluation and comparison; later reads do not recompute the pre-interview past.

## API and code map

The existing lifecycle contract is in [integration](integration.md). The MS4
additive surface is the reviewer GET and the optional application-side handoff.
The live OpenAPI schema is available at `/docs`.

| Boundary | Files | Responsibility |
| --- | --- | --- |
| Browser lifecycle | `static/app.js`, `static/session-state.js` | Displayed-question binding, exact text, stable receipt, drafts and saved-state recovery |
| Reviewer rendering | `static/reviewer-summary.js`, `static/reviewer-summary.css` | Present the saved DTO and evidence without new judgment |
| Reviewer projection | `reviewer_view.py` | Versioned, model-free projection; evaluation eligibility and actual activity |
| HTTP/controller | `api.py`, `controller.py` | Additive read route and state/history lookup |
| Core inference | `investigation.py` and existing provider modules | Existing accepted-state review and bounded strategy loop |
| Application adapter | Sibling `api-service/interview_context.py`, `interview_ui_links.py`, gateway/routes | Allowlisted context, stable identities, browser destination and read-only facade |
| Independent execution | `Dockerfile.ms4`, `compose.ms4.yaml`, Make targets | Reproducible credential-free UI/API demonstration |

Paths in the first five rows are relative to `src/interviewer/`. Existing module
boundaries and the import package `interviewer` remain unchanged. Test commands,
coverage scope and system cases are in [MS4 testing](ms4-testing.md).
