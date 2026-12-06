# Qualitative venture assessments before and after the interview

The pipeline produces a materials-only assessment when preparation reaches
**Ready**, then an assessment in the same format when the interview finishes.
Their comparison shows what the interview clarified, challenged, or left open.
These are evidence-linked qualitative reviews, with no numeric scores or final
admission recommendation.

This layer evaluates the venture information available in one session. The
separate [evaluation framework](evaluation.md) describes tests and experiments
for assessing the interview system itself.

## Use the assessment workflow

1. Enter the application and any optional team, sector, or stage context, then
   select **Prepare**.
2. Once the session is ready, select **View pre-interview evaluation**. The
   **Before interview** view records the available materials, interpretations,
   and gaps before any interview answers. Preparation and this review happen
   before the interview clock starts.
3. Select **Start** and conduct the interview. An adequate answer may be positive,
   negative, or an explicit statement that information is unavailable.
4. Select **Finish**, or let the configured stopping policy end the interview.
   Open **View post-interview evaluation**, then inspect **After interview** and
   **What changed**. Unresolved questions remain visible; stopping does not mark
   them resolved.
5. Select **Download evaluations** for the assessment bundle, or download the
   completed report or trace to retain it alongside the wider session record.

The pre-interview assessment stays fixed after preparation. Answering questions,
correcting earlier claims, refreshing the browser, or opening an assessment does
not rewrite that baseline. A post-interview assessment is available after the
session finishes; it is not a continuously changing prediction during the
interview.

## What the review means

Both phases use the same assessment structure so their findings can be compared.
They project the stored business description, program-criterion interpretations,
key inquiry targets, conditions and linked opportunity hypotheses, evidence,
and outstanding uncertainty. Each phase records its source revision so a reader
can distinguish the information available then from later changes.

Keep these judgments separate:

| Judgment | What it describes |
|---|---|
| Answer adequacy | Whether a response supplied enough relevant information for the request. |
| Target resolution | Whether the key question's resolution contract is adequately characterized, partial, unexplored, or not applicable; disposition separately records active, closed-for-now, or parked. |
| Hypothesis or condition support | Whether the recorded evidence supports or challenges an explanation, is mixed, or leaves it unknown. |
| Evidence limits | What was actually reported, its source and exact quotation, missing details, conflicts, and external verification needs. |
| Program interpretation | How those findings relate to the session's pinned profile, without an admissions conclusion. |

For example, a concrete report that every deployment remains bespoke can
adequately answer a reuse question while challenging the reuse hypothesis.
Closing that target does not make the finding favorable. Likewise, a founder's
clear acknowledgment of unknown retention can characterize an information gap
without supplying retention evidence. A parked target remains distinct from a
resolved one.

The assessment does not average associated hypotheses or count follow-up
questions as achievement. Competing explanations may have opposite implications;
one claim can inform several hypotheses without becoming several independent
observations. Dependencies, missing requirements, and justified non-applicability
remain explicit in the underlying contracts and findings. No probability or
calibrated confidence score is inferred from those labels.

## Evidence and comparison boundaries

Company findings retain claim IDs, source attribution, and exact quotes. Original
claims and later corrections remain distinguishable. Public guidance and
retrieved general knowledge can inform the interpretation, but do not verify a
company statement. Founder-provided material remains attributed evidence unless
verification is actually established by a supported evidence workflow.

The pre-interview assessment uses the prepared application/team context and
interpretations derived from it. It cannot borrow later answers, corrections, or
new interview findings. The post-interview assessment uses the state at
completion. An answer saved before a failed or unfinished assessment step remains
in the transcript and is reported as unassessed; its raw text is not silently
interpreted as new evidence in the venture assessment.

The comparison reports changes between the two recorded assessments. A new
concern, corrected statement, newly resolved target, or remaining uncertainty is
a change in what the system knows about the venture. It is not evidence that the
venture itself improved or deteriorated during the conversation. Material new
targets and changed contracts must remain visible rather than being hidden in a
changing score denominator.

## Portable core and API

`src/interviewer/evaluation.py` provides pure projection functions:

```python
from interviewer.evaluation import build_evaluation, compare_evaluations

before = build_evaluation(
    ready_state, "pre_interview", source_revision=ready_state["revision"]
)
after = build_evaluation(
    finished_state, "post_interview", source_revision=finished_state["revision"]
)
comparison = compare_evaluations(before, after)
```

Use an actual prepared snapshot for `ready_state` and a completed snapshot for
`finished_state`; do not relabel current interview state as a historical
baseline. Normal integrations should use the controller's lifecycle and stored
assessments, which select those boundaries for the caller. The builder has no
provider, database, UI, or network dependency and makes no additional LLM call.
It does not alter its inputs. No extra evaluation provider or configuration file
is required.

Session state exposes:

```text
evaluations
  pre_interview
  post_interview
  comparison
```

The completed report exposes the same bundle at `report.evaluations`.
`GET /api/sessions/{id}/evaluations` reads the available assessments without
changing state or calling a model. Under a mounted router, the path follows the
host prefix: for example, `/interviews/sessions/{id}/evaluations`.

Before completion, `post_interview` and `comparison` are `null`. An unavailable
baseline is also `null`; it must not be presented as an empty or unfavorable
assessment.

For older sessions without stored assessments, the read path can reconstruct the
baseline only from eligible pre-start history. Current answers must never leak
into that reconstruction. When the needed historical boundary is unavailable,
the baseline stays unavailable instead of manufacturing a materials-only
assessment. `evaluation_history.py` owns this read-only compatibility projection.
Preserve revision history when supplying a custom storage adapter.

The same Python projection and HTTP endpoint work with the optional UI removed.
See the [integration guide](integration.md) for controller injection, explicit
asset/data paths, and source-only exports.

## Validation limits

Deterministic projection provides reproducible presentation of saved evidence;
it does not establish the correctness of the upstream interpretations. The
scripted demo uses visible development rules. Actual live semantic assessment
quality remains unverified and needs human review of supported, challenged,
unknown, conflicting, and corrected cases. Passing schema or lifecycle tests is
not evidence of admissions accuracy or calibrated venture prediction.
