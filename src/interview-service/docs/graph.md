# Hypotheses, evidence and interview evolution

`graph_view.build_graph(history, current, revision=None, target_id=None)` is a
read-only projection of stored state. `controller.graph(...)` and
`GET /api/sessions/{id}/graph?revision=N&target_id=...` expose it without adding
LLM calls, retrieval, or state writes. The team can use the JSON independently
of the optional vanilla-JavaScript/SVG UI in `src/interviewer/static/`.

The default is the latest saved state. The revision selector uses the actual
archive and never invents an intermediate snapshot. A missing exact revision,
target absent from that revision, or foreign-session history is rejected.
Current target statuses and future corrections cannot leak into an earlier
snapshot. The UI follows the latest saved state while the graph is open and the
page is visible, requesting updates about every two seconds. Choosing history
or replay pins the view and pauses following; it does not pause the interview.

Nodes include inquiry targets, hypotheses, conditions, information requirements,
criteria, claims, released questions, context concepts, and source passages.
Click a node to inspect its exact saved record and connected relationships;
click an edge to inspect its relation, basis, qualification, citations and
active/historical status. Keyboard selection, zoom controls, target focus,
revision selection, RAG trail and JSON download are part of the optional UI.
Replay steps through actual saved milestones, with an option to include internal
processing stages. It never generates an answer or advances a session.

Edges represent explicit references. `supports` and `challenges` occur only
where those interpretations were recorded. A generic evidence reference is
`related_evidence`; it does not acquire a direction merely because a line is
drawn. Superseded claims and their old support remain visible as inactive
history. Corrections preserve their lineage without inheriting the old
interpretation. These are auditable evidence and decision records, not access
to a model's hidden chain of thought.

Context sources inform questions or interpretations. They cannot support or
disprove venture conditions. Retrieved private application text stays labeled
as applicant-supplied context. The RAG trail shows actual saved queries,
filters, returned passages and no-lookup/gap records, rather than running a
new search to justify an old decision.

Focused graphs follow the selected question's recorded dependencies. Shared
criteria/source nodes do not pull in all other questions. Original unlinked
proposal claims can remain as clearly neutral input context. Full graph JSON
includes node/edge IDs, exact records, the selected/current revision, target
chooser metadata, retrieval records and interpretation limits. The UI escapes
untrusted text and permits only HTTP(S) source links.

Graph viewing does not pause the clock, consume an answer, change target
resolution, or modify the frozen evaluations. Historical explanations and
evaluations are separate projections over the same saved state; see
[explanations](explanations.md) and [venture evaluations](venture-evaluations.md).

## Read-only evolution API

`evolution.build_evolution(history, current, revision=None,
baseline_revision=None, target_id=None)` adds a timeline, exact graph differences
and the saved question-selection record. The controller exposes the same
arguments after `session_id`:

```python
view = controller.evolution(
    session_id,
    revision=6,
    baseline_revision=3,
    target_id=None,
)
```

The standalone HTTP route is
`GET /api/sessions/{id}/evolution?revision=6&baseline_revision=3`.
Both revision parameters and `target_id` are optional. Mounted routers use the
host's prefix instead of `/api`. This is a pure projection of archived records:
it makes no model calls, performs no retrieval, and writes no state.

| Response field | Meaning |
|---|---|
| `graph` | The original graph response for the exact selected revision and focus |
| `timeline` | Actual saved revisions, labels, observable stages, status, timestamps, question/answer IDs and milestone flags |
| `changes` | Baseline/selected revisions, availability, full added/removed nodes and edges, and changed records with `before`, `after` and `changed_fields` |
| `strategy` | Saved decision and candidates, selected question, linked target/requirements, answer distinction, selection policy and processing status |
| `limits` | Interpretation boundaries, also present on graph and strategy records |

`timeline.answer_count` counts saved founder answers; `turn_count` counts released
questions. One answer cycle may save `answer_received`, `evidence_updated` and
`strategy_selected` separately. These labels describe persisted events, not
invisible model steps. The timeline may list later revision metadata for
navigation; the selected graph, differences and strategy never use later
evidence or decisions.

Without an explicit baseline, differences span the latest answer cycle: the
baseline is the last completed ready/active boundary before that answer. This
also applies while its update is pending or after finishing. Before the first
answer, the projection uses an earlier completed boundary or the actual initial
save. A missing earlier boundary yields `changes.available=false` and no inferred
delta. Explicit missing or newer baselines are rejected; equal revisions yield
an empty difference.

Focus compares membership in the target's subgraph. A target newly present at the
selected revision can appear as additions against an earlier revision where it
did not exist. A node leaving that focused view does not necessarily mean it was
deleted from the session. Full before/after records preserve corrections and
inactive historical relationships; graph layout movement is not an evidence
change.

## What the strategy view explains

The strategy panel applies to the whole selected revision, even when the graph
is focused on another target. It shows stored candidate rationales and answer
distinctions, then projects the deterministic selector's ordering using the
original decision snapshot. Candidates exceeding its saved time budget are
labeled explicitly; feasible alternatives show their ordering. Missing origin
history or an unknown selector makes ranking unavailable. The projection does
not rerank old candidates using current target dispositions.

During answer processing or an error, the next strategy is pending: a retained
earlier question is not presented as a newly chosen question. A finished view
exposes a decision only when one was saved at that finish revision, and does not
claim it will be asked. Missing decision records remain unavailable.

The graph records evidence relationships used by the interview state and planner;
the visualization does not itself optimize a graph or independently choose the
next question. Candidate labels and duration estimates are heuristics, not
calibrated probabilities, venture scores, or hidden model reasoning. Scripted
demo behavior demonstrates the mechanism; it does not establish live-model
quality or generalization.

The separate optional `POST /api/demos/contrasting-answers` route creates built-in
synthetic branches so the UI can compare concrete, adverse, ambiguous and later
corrected answers. That operation writes demonstration sessions; replaying their
graphs remains read-only. See [integration](integration.md#optional-synthetic-demo-routes)
for explicit enablement, isolation and limitations.
