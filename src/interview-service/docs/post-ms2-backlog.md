# Post-MS2 backlog

Recorded 19 October 2026 (America/New_York). The user has deferred the live
reasoning deficiencies below until after Milestone 2. This is an engineering
backlog, not a schedule or a claim that the issues are resolved. Owners are
unassigned. Preserve the failed sessions and their pinned configurations.

## Baseline and milestone boundary

Source checkpoint v19 contains 639 passing offline tests, but no complete pass
of the latest live interview loop. The tests establish implementation behavior,
not general judgment quality. See [verification](verification.md) for results
and [the live walkthrough](live-walkthrough.md) for reproduction.

- `session_61752a9c428d4fa0`: explicitly finished at r119; two founder answers,
  only one assessed. The second answer remains an explicit evaluation gap.
- `session_758c729af22b4d3f`: blocked at r69 during preparation; no opening,
  answers, or pre/post evaluation. Its accepted graph remains the r24 graph.
- The two runs retain 190 immutable revision checkpoints. Local evidence is in
  `evidence/full-live-integration/` and `evidence/full-live-integration-rerun-02/`.
  Generated evidence is excluded from source exports and the team Git candidate.

For MS2, demonstrate the reproducible RAG flow, the application skeleton, the
labeled scripted interview/contrasting-answer flow, and saved live research,
review, graph and evaluation records. Present saved live sessions as replays;
show the recorded gaps and failures. The advanced live loop is experimental.
A successful full live interview remains outstanding, rather than a prerequisite
for reviewing an explicitly scoped source contribution.

External asset delivery, a clean setup and the team's composed container run
remain MS2 integration work. They are not deferred by this backlog. The container
owner should verify the agreed combined stack, health endpoint and data version.

## Ordered work after MS2

### POST-01 — Consistent IDs in repair requests

**Observed:** The r63 repair input contains original temporary `new:` IDs and
canonical IDs from the unaccepted preview's review obligations. The next proposal
copies those canonical IDs, and r65 rejects eight new declarations. The copied
values establish a context-design hazard; they do not prove an internal model cause.

**Approach:** Give graph writers a coherent namespace for unaccepted records,
including review feedback and references. Keep accepted persistent IDs stable
and preserve the original proposal/review in the audit trail.

**23 October progress:** Repair requests now rebind unaccepted preview and
feedback references through the proven original/canonical bundle mapping.
Accepted IDs and exact source text remain unchanged; ambiguous mappings fail
before a provider call. Frozen-context and repair regressions pass. This fixes
the observed namespace hazard; it does not establish general repair quality.

**Done when:** A frozen rejected refinement can be repaired with all cross-record
references intact; no unaccepted ID is treated as persisted, no accepted ID is
rewritten, and the final authority gate remains in effect.

### POST-02 — Complete bounded structural feedback

**Observed:** Aggregate diagnostics now catch independent ID, contract-version
and disposition defects. However, an unavailable requirement with empty evidence
links was already present at r64 and surfaced only at r68, after ID repair used
the remaining attempt.

**Approach:** Extend the pure preflight to independent evidence-required status
checks. Return field paths and all applicable errors within existing bounds;
retain `state.py` as the final authority. Do not silently fabricate links or
normalize invalid proposals into accepted evidence.

**Done when:** The saved mixed-defect case reports both ID and evidence-link
errors together, valid controls remain valid, and bounded repair tests pass.

### POST-03 — Requirement-specific evidence eligibility

**Observed:** The source-only assessor cannot see the public comparison passages
at r58. Its judgment also introduces buyer feedback into a requirement that
allows alternative forms, including feature analysis. Public comparison can
inform alternative-product features; it cannot establish this venture's buyer
preference, traction or willingness to pay.

**Approach:** Separate comparison and buyer-validation requirements. Supply
eligible, attributed evidence according to the actual contract while withholding
the proposed coverage label. Do not strengthen or change contracts implicitly.

**Done when:** Paired cases accept relevant public comparative evidence, reject
its use as company validation, preserve alternative evidence forms, and correctly
distinguish unknown, adverse and sufficiently answered findings.

### POST-04 — Claim-level semantic review

**Observed:** Accepted opportunities still overstate a reusable database engine;
some interpretations infer required CAD/pricing capabilities without buyer
evidence. Competitor features can be generalized too broadly, and shorter
calendar time or less customization can be mistaken for software efficiency.

**Approach:** Review concrete assertions against exact sources. Distinguish
reported capability, tentative hypothesis and tested finding; preserve vendor
attribution and staffing/scope alternatives. Use varied positive and negative
controls instead of merely adding the known example to every prompt.

**9 November follow-up (10 November UTC):** Fresh live preparation still accepted
an inference that absent CAD capability leaves manual-measurement delays
unresolved, although the founder had not reported that workflow or its delays.
It also treated CAD/automated pricing as necessary for larger-shop expansion
rather than a hypothesis to test. A received-versus-sent price-offer ambiguity
survived in the accepted graph. These are review misses, even when structural
validation and the review protocol pass. See the [current live record](ms3-cloud-verification.md).
The completed rerun also labels customer direction mixed without a contrary
customer observation and challenges resource alignment from an absent plan.
Unknown evidence must stay separate from adverse business evidence. A founder's
explicit denial that an established plan exists can challenge that narrow
proposition; it does not establish that the program's resources are a poor fit.
The pricing-reasons requirement was marked captured without a reason for not
offering a price. A partial/open parent target does not cure overstated coverage
of an individual requirement; both levels need independent review.

**Done when:** Independent review finds the paired unsupported/supported claims
handled correctly across capability, competition and causal examples, including
examples absent from prompt development. Publish failures as well as successes.

### POST-05 — Correction propagation beyond recorded dependencies

**Observed:** One founder correction did propagate into opportunity and criterion
records, but dependency checks only cover relationships the graph records. Missing
links and correlated generator/reviewer mistakes can still leave stale assertions.

**Approach:** Add correction cases with omitted/indirect dependencies and audit
all consequential current assertions. Preserve superseded quotes as history;
correct current interpretations rather than erase past evidence.

**Done when:** Corrections consistently update or explicitly retain affected
requirements, opportunities, strategy and evaluation, while earlier snapshots
and the frozen pre-interview assessment remain unchanged.

### POST-06 — Review latency, service recovery and cost observability

**Observed:** Two full reviews returned HTTP 504; similar-sized reviews both
failed and succeeded. Recorded durations show slower graph reviews than strategy
reviews. Payload size is not an established single cause; application call
records do not reveal every SDK attempt or exact billed cost.

**Approach:** Measure stages separately, remove duplicated context without
dropping mandatory evidence/obligations, and evaluate stage-specific deadlines
in a new pinned runtime. Distinguish transport retry, proposal repair and a new
founder answer in progress reporting.

**23 October progress:** Runtime 1.1.4 splits consequential review into durable
batches of twelve obligations, retaining medium reasoning effort, complete
evidence context and the final whole-proposal acceptance gate. Offline tests
cover interruption, incomplete reviews, preserved objections and recovery
without repeating completed batches. Each batch consumes the unchanged
24-call cycle budget; preparation can still exhaust that budget before repair
or an opening question. A separate low-effort probe returned faster but accepted
semantically overreaching claims, so low effort is not the default. Batching
addresses request duration and recovery, not demonstrated judgment quality,
total latency or cost. See [verification](verification.md) for live outcomes.

**Next work, not implemented:** Evaluate operation-specific ID schemas that
distinguish new declarations from updates to accepted records. Reduce review
context according to each batch's evidence dependencies, with checks preserving
every assigned obligation, exact cited evidence and relevant contradiction or
correction context. Measure bounded backoff and request queueing against the
recorded 429/504 failures; preserve counted attempts and durable batch recovery.
Runtime 1.1.5's direct initial-refinement route saves two calls in offline tests.
The October run stopped before exercising it; both November fresh live runs
subsequently exercised the route. One November refinement review returned 504
and its explicit same-stage retry succeeded with the same runtime and budget.
Neither smaller batches nor more waiting establishes semantic accuracy.

**Done when:** Controlled tests report latency, failure and usage distributions,
resume/idempotency behavior and quality tradeoffs. Do not raise budgets or remove
review gates solely to obtain a green run.

### POST-07 — Complete live integration validation

**Depends on:** POST-01 through POST-04; account for POST-06 service reliability.

**Approach:** Run a fresh bounded interview against a fixed synthetic fact sheet
after the focused repairs. Exercise initialization, RAG, online research, rejected
proposal repair, multiple answers, correction propagation, strategy and pre/post
evaluation. Inspect actual selected questions rather than inventing facts to fit.

**9 November follow-up (10 November UTC):** A fresh direct-engine session
`session_6459796d72a842a0` completed at r172 with two submitted/two assessed answers
and zero unassessed answers, 42 recorded calls, preserved rejected proposals and
one explicit saved-stage 504 recovery. Explicit Finish and saved views added no
calls. The third question was intentionally left unanswered. This establishes a
completed two-answer live workflow; the semantic warnings in POST-04/05 remain.
It is separate from the scripted application-API container test and does not
claim a full live Gemini-through-Cloud-Run pass.

**Done when:** Every submitted answer is assessed or explicitly and intentionally
left unassessed, the intended full test has no accidental assessment gap, accepted
state contains no rejected update, and replay/evaluation reads make no model calls.
Report stopping method and remaining uncertainties. Do not reset old budgets or
combine different sessions into a fictional successful trace.

### POST-08 — Independent evaluation of judgment and architectural value

**Observed:** Existing paired fixtures are development cases, not a held-out
accuracy estimate. Neither 639 offline tests nor an attractive graph establishes
that the adaptive graph improves interviewing over a simpler baseline.

**Approach:** Assemble an independently annotated set across venture stages and
sectors; compare the graph strategy with transcript-only and fixed-question
baselines under comparable information and budgets. Include adverse evidence,
uncertainty, corrections, and irrelevant retrieval.

**Done when:** Report unsupported-claim, premature-closure, correction-retention,
question-utility, latency and cost results, with reviewer disagreements and
limitations. Favor clear qualitative labels where numeric scores are unjustified.

### POST-09 — RAG relevance and public-source fidelity

**Observed:** The CNC query retrieved generic SaaS material; Gemini appropriately
requested targeted online research. Grounded search segments are generated linked
context, not independently downloaded and verified quotations from every page.

**Approach:** Expand curated material based on retrieval misses, source quality,
coverage and duplication, rather than corpus size alone. Evaluate relevance and
abstention. Preserve provenance and freshness, and distinguish general frameworks,
public competitor context and venture-specific evidence.

**Done when:** A versioned query set measures useful retrieval, irrelevant context
and source fidelity before and after corpus changes; public context never silently
becomes proof of the applicant's claims.

### POST-10 — Separate review validity from requested graph repairs

**Observed, November live runs:** A reviewer asked for an illegal target enum;
schema-derived field guidance now addresses that specific confusion. In the
fresh rerun, the reviewer accepted a correctly represented unavailable answer
in prose but labelled its underlying evidence `sufficient`. The consistency gate
rejected this mismatch. Feedback went to the graph writer, which then incorrectly
closed the requirement; independent assessment/review rejected that proposal,
and the second bounded repair restored unavailable coverage and parked attention.
The first answer was eventually assessed without accepting the premature closure.

After an early review batch rejects a different proposal, the current aggregate
feedback also includes unchecked obligations from later, unrun batches. Instructions
to return review checks can consequently be sent to the graph writer, even though
those missing checks are a reviewer task. Safe rejection is preserved, but this
can waste the writer's repair budget and encourage unrelated graph changes.

**Approach:** Keep evidence sufficiency, faithful representation of uncertainty,
and reviewer-response completeness explicit. Route incomplete or contradictory
review metadata back to bounded review repair; route substantive objections to
the graph writer. Preserve independent assessment, every required obligation and
the final acceptance gate. Do not silently relabel reviews or ignore objections.

**Done when:** Paired cases distinguish a correctly represented unknown from a
false closure; inconsistent reviewer metadata is repaired without mutating the
valid proposal; early rejected batches preserve substantive objections without
turning unrun reviewer work into writer instructions. Live traces must demonstrate
the same behavior within the existing counted budgets.

## MS4 follow-up — 30 November 2026

The new complete live run and exact revision evidence are in
[MS4 verification](ms4-verification.md#completed-live-interview-after-review-repair).
Same-proposal partial review repair and per-obligation citation guidance now have
passing deterministic recovery tests. A fresh two-answer Gemini interview reached
Finish with every recorded answer assessed. The prior exhausted session is unchanged.
This closes that specific functional completion gap, not POST-01–10 wholesale.

Two observed judgment defects remain acceptance targets: remove a stale unsupported
NLP implementation clause when its evidence is corrected, and preserve “cannot
substantiate” without converting it to “does not exist.” Add independently rated
cases for initially plausible but unsupported capabilities, not only explicit
contradictions. The current two-case live probe matched only one expected verdict;
all failed probe artifacts remain available.

Three HTTP 429s were recovered by explicit saved-stage retries. A future durable
backoff scheduler should checkpoint retry timing, apply bounded exponential delay
with jitter, and count every request against existing budgets. Do not reset budgets
or assume course credits ran out. Google documents both quota and shared capacity
as possible causes; generic RESOURCE_EXHAUSTED plus eventual success does not
identify which one occurred. See [Google API error guidance](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/model-reference/api-errors)
and [429 handling](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/error-code-429).
This follow-up adds no automatic provider switch or implicit SDK retries.

## Re-entry procedure

1. Start from the latest team branch and read its instructions plus this component's
   `AGENTS.md`; v19 is a historical checkpoint, not necessarily the newest source.
2. Provision the approved corpus/config assets and reproduce the local tests.
3. Use saved proposals to fix POST-01/02 without paid calls. Add paired controls
   for POST-03/04 before running a new live interview.
4. Save new source/runtime versions and evidence directories. Retain both failed
   runs, old prompts, limits and original review records.
5. Update this backlog and `verification.md` with actual evidence when each item
   is completed. Proposed work and passing checks are different states.
