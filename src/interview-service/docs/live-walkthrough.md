# A checkpointed live interview

Use this runbook to exercise the entire Gemini lifecycle without scripting the
interviewer's decisions. The model selects the actual questions. A human or test
operator answers from a fixed synthetic fact sheet and preserves unknowns. Keep
the fact sheet outside the retrieval corpus.

## Configure once

Follow [GCP setup](gcp.md) for project access and local ADC. Follow
[local corpus setup](local-demo.md) to provision the matching frozen release and
embedding cache. Neither credentials nor the downloaded corpus belong in Git.
From the component root, with dependencies already installed:

```sh
export INTERVIEW_MODE=live
export INTERVIEWER_LLM_PROVIDER=google_vertex
export INTERVIEWER_ORCHESTRATION=investigation_v1
export GOOGLE_CLOUD_PROJECT=YOUR_AUTHORIZED_PROJECT_ID
export GOOGLE_CLOUD_LOCATION=global
export GEMINI_MODEL=gemini-3.5-flash
export EMBEDDING_BACKEND=sentence_transformers
export DATABASE_URL="sqlite:///$PWD/data/runtime/walkthrough.sqlite"
export CORPUS_RELEASE_MANIFEST="$PWD/data/releases/ms2-local-v2.json"
export SENTENCE_TRANSFORMERS_HOME="$PWD/data/cache/embeddings"
export HF_HOME="$PWD/data/cache/huggingface"
export PYTHONPATH=src
```

The model above is the one used in the recorded development run, not an automatic
fallback. Choose an available model deliberately before creating a new session.

## One explicit step at a time

Preparation below makes paid model/research requests. Choose a fresh output
directory, and optionally supply `--case-file` with a `CreateSession` JSON object
or `--application-file` with exact synthetic application text. The default case
is a small CNC quotation prototype.

```sh
.venv/bin/python scripts/live_interview_walkthrough.py \
  --output-dir evidence/my-live-run
```

The runner prints and saves the session ID before preparation, then checkpoints
each committed revision. Inspect its real opening question before answering.
Replace `SESSION_ID` below with that saved ID:

```sh
# Read-only: export current graph, strategy/evolution and evaluations.
.venv/bin/python scripts/live_interview_walkthrough.py \
  --output-dir evidence/my-live-run --session-id SESSION_ID

# Release the prepared opening; this does not generate another question.
.venv/bin/python scripts/live_interview_walkthrough.py \
  --output-dir evidence/my-live-run --session-id SESSION_ID --start

# Write answer-01.txt yourself from the predetermined facts, then submit it.
.venv/bin/python scripts/live_interview_walkthrough.py \
  --output-dir evidence/my-live-run --session-id SESSION_ID \
  --answer-file evidence/my-live-run/answer-01.txt \
  --client-message-id my-live-run-answer-001
```

Each new answer uses a new message ID. A transport retry of the same answer keeps
both exact bytes and ID. Do not submit another action while the previous process
is still running. If interrupted, inspect the saved session first. An explicit
`--retry` resumes its checkpoint; it does not reset exhausted review/call budgets.
The engine itself can perform bounded proposal/reviewer repairs within a step.

Continue until Gemini selects finish, or explicitly finish the bounded demo with
`--finish`. Report which stopping method was used and any unanswered question.
Explicit Finish makes no model request: it projects accepted state into the
post-interview evaluation and comparison, preserving unassessed-answer gaps.

## What to inspect

| Milestone | Required inspection |
| --- | --- |
| Preparation | Actual RAG query/context, grounded online research, initial graph and frozen pre-evaluation |
| Founder answer | Exact answer saved before inference; accepted claims linked to the original quote |
| Proposal rejection | Original proposal, source-only sufficiency result, consequential checks and exact rejection reason |
| Repair acceptance | Accepted graph changed only after the gate; rejected proposal remains in history |
| Next strategy | Why the next question/action is material given current hypotheses and missing evidence |
| Completion | Separate coverage, business direction and attention; pre/post differences and unresolved gaps |

In the UI, open the graph, turn off **Follow latest saved state**, select a
revision, and enable processing stages to inspect rejection and repair. Default
changes span an answer cycle. For an exact internal-stage comparison, request
`/api/sessions/SESSION_ID/evolution?revision=ACCEPTED&baseline_revision=REJECTED`.
Graph, replay, explanation and evaluation reads make no model calls.

## Artifacts and interpretation

`session.json` binds the output directory to one session. `snapshots/` contains
immutable exported revisions. Each `steps/` directory stores the requested
action, result, graph, evolution and evaluations. Answer hashes and explicit
message IDs support checking alignment. Original database snapshots remain the
authoritative state. Raw credential/error diagnostics are excluded from exports.

The harness's `passed` field means execution, view export and read-only checks
passed. It is not a semantic accuracy score. Review source entailment, question
presuppositions, causal claims and correction propagation manually. A review can
accept an overstatement; a stricter consistency gate can also request unnecessary
repairs. Retain both observations rather than counting all rejections as successes.

Generated evidence, founder fixtures and databases are local artifacts. Review
the destination team's data policy before sharing any of them.


## Recorded development walkthrough: two attempts, no complete pass

The local session `session_61752a9c428d4fa0` reached explicit Finish at r119.
Use the graph's saved revision selector to inspect this actual sequence:

| Revision | Graph and evidence | Strategy / evaluation |
|---|---|---|
|57→65| A proposed comparison-coverage promotion was rejected; repaired public context entered the graph while company-specific gaps stayed open. | Preparation continued after acceptance. |
|73| Materials and research formed the initial accepted state. | Pre-interview evaluation froze; Gemini selected a question about pilot feedback/value. |
|85→98| A sufficiency mismatch and incomplete dependency review were repaired. The first answer corrected the robust-database interpretation to a simple lookup/import prototype. | Workflow description became captured and validation partial; commercial value remained unproven. |
|105→106| Missing reuse/effort evidence remained visible. | Gemini shifted to which components were reused and which shop-specific work remained. |
|118→119| The second answer was saved but all three graph proposals failed validation. Accepted state retained only the first answer's assessment. | Explicit Finish produced a post-evaluation with an unassessed-answer gap; no additional model call. |

Pre/post labels did not become more favorable: user-value stayed partly
addressed with insufficient evidence; deployment stayed open with a mixed
finding; differentiation stayed open with insufficient evidence. The comparison
marks three targets changed because their evidence/shared records changed,
not because three inquiries were resolved. These saved judgments still contain
business-interpretation limitations described in [verification](verification.md).

The fresh retest `session_758c729af22b4d3f` used runtime 1.1.2. It demonstrated
an initial rejected proposal at r12 repaired and accepted at r24, RAG at r32 and research at r44,
but then exhausted refinement repairs and stopped at r69 before the interview.
It has no pre/post evaluation. Do not combine these two histories into a
fictional single successful run.

All evidence and screenshots are local under `evidence/full-live-integration/`
and `evidence/full-live-integration-rerun-02/`. Source exports do not include
these generated sessions. The first run's final browser checks distinguish
`ui_verification_passed:true` from `integration_complete:false`; the fresh
blocked-run checks use a separate preparation-only scope.
