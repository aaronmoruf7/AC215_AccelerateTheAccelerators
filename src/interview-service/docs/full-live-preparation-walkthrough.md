# Live Gemini preparation: a rejected inference and accepted repair

> Team checkout note: the session database, screenshots, and JSON evidence linked
> below are local development artifacts and are intentionally excluded from Git.
> They are not present in a fresh source checkout; the localhost URL only works
> with the separately provisioned recorded session and its local app. See
> [team integration preparation](team-integration.md) for asset delivery limits.

This walkthrough uses actual saved records from
`session_61752a9c428d4fa0` on 19 October 2026. Gemini processed a synthetic
founder application for CNC quotation software. These are real live-provider
outputs about a synthetic venture, not a scripted-provider demonstration.
The interview continued after this preparation capture; final interview
outcomes are outside the scope of this page.

Open the [saved session](http://127.0.0.1:8003/?session=session_61752a9c428d4fa0),
choose **Evidence graph**, turn off **Follow latest saved state**, and use the
**Saved revision** selector. The screenshots below come from read-only viewing.

| Saved revision | What to inspect | What the recorded state establishes |
|---|---|---|
| **57 — refinement rejected** | Research and review trail → r57 broader proposal review; open its source-only assessment and consequential checks. | The proposal attempted to promote competitive-comparison coverage to `partial`. The source-only judgment said `unavailable`, and the review required revision. The proposed promotion did not enter the accepted graph. |
| **65 — repaired refinement accepted** | r64 review and r65 accepted update; focus the competitive-workflow target. | Three public-context observations entered the accepted graph. The competitive requirement and target remained `unexplored`, the condition remained `unknown`, and interview attention remained `active`. |
| **73 — opening prepared** | Selected question, recorded rationale and alternatives; then Reviewer → Before interview. | Gemini selected a question about qualitative estimator feedback, quote quality and perceived time savings. The pre-interview evaluation was pinned at r73. This question is an investigation plan, not evidence that value has been demonstrated. |

## 1. The rejected inference

The exact application claim was:

> We have not yet compared current quotation tools or established which workflow differences buyers value.

At r57, the source-only assessment treated this as missing comparison evidence.
The broader review rejected a proposal that would have converted that absence
into partial coverage. Inspect the exact quote, its
`founder_reported_unverified` provenance, the model's sufficiency judgment and
the separate review verdict:

![Exact attributed application quote](../evidence/full-live-integration/browser-preparation/detail-pass/source-only-exact-cited-quote-desktop.png)

![The recorded revise verdict and its evidence-sufficiency reason](../evidence/full-live-integration/browser-preparation/detail-pass/requirement-review-verdict-and-reason-desktop.png)

The review is a recorded model judgment. This example demonstrates a rejection
and repair path; it does not establish that every accepted interpretation is
semantically correct.

## 2. Repair accepts context while preserving the gap

The accepted r65 graph adds three observations about external quotation
workflows. It does not turn public research into applicant-specific comparison
evidence. For `target_8b639c54984447f4`, the accepted dimensions are:

| Dimension | r57 accepted state | r65 accepted state |
|---|---|---|
| Competitive requirement coverage | Unexplored | Unexplored |
| Target coverage | Unexplored | Unexplored |
| Business proposition | Unknown | Unknown |
| Interview attention | Active | Active |
| Accepted context observations in the full graph | 0 | 3 |

There is no accepted `partial → unexplored` coverage transition: `partial`
existed in the rejected proposal. This distinction is visible in the pending
proposal, review trail and exact accepted graph.

![Accepted competitive target with retained gaps](../evidence/full-live-integration/browser-preparation/detail-pass/accepted-repair-focused-graph.png)

The normal UI change panel uses its displayed answer-cycle baseline. The
[separate r57→r65 delta](../evidence/full-live-integration/browser-preparation/detail-pass/repair-delta-r57-r65.json)
explicitly compares those two revisions.

## 3. The opening follows an unresolved information need

At r73, Gemini asks what feedback or observations the two pilot estimators have
provided about time savings and quote quality. The UI separates the selected
question, its rationale, what contrasting answers could change, and recorded
alternatives. These are saved model-selection records; no deterministic rank
is inferred.

![Prepared opening question](../evidence/full-live-integration/browser-preparation/detail-pass/prepared-opening-strategy-desktop.png)

![Recorded rationale and answer distinction](../evidence/full-live-integration/browser-preparation/detail-pass/prepared-opening-rationale-desktop.png)

Close the graph, select **Reviewer → Before interview**, and inspect the
materials-only evaluation. Its source revision remains r73 even while the
interview proceeds.

![Pinned pre-interview evaluation](../evidence/full-live-integration/browser-preparation/detail-pass/pre-interview-evaluation-overview.png)

## Evidence and reproduction

The [capture verification](../evidence/full-live-integration/browser-preparation/detail-pass/verification.json)
records 11 passing checks, desktop/mobile captures, no browser errors and no
write or off-origin requests. The harness issued no provider calls. It compared
the immutable history and 20 saved model-call records through r73 before and
after viewing, allowing another authorized client to advance later revisions.

The [capture script](../scripts/full_live_preparation_browser.cjs) requires an
explicit local session URL, an empty evidence directory and exact
`[rejected_review,accepted_repair,ready]` revisions. The original first capture
is preserved in
[`browser-preparation`](../evidence/full-live-integration/browser-preparation/verification.json);
the `detail-pass` adds readable close-ups without changing production UI or
session state.
