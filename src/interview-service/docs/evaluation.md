# Development comparison and human-review protocol

`scripts/compare_baseline.py` runs two disclosed synthetic industrial-software cases: concrete reuse/effort evidence and unavailable evidence. Each case runs through an adaptive scripted planner and a fixed checklist. Both arms share the application, founder fact bank, YC profile snapshot, four-turn untimed budget, updater, controller, evidence guards and hash-vector source cards. The checklist asks about problem, execution, progress, opportunity and obstacle in that order; the turn budget permits four questions. Target-ineligibility guards are retained and any skipped item is recorded.

```sh
uv run --frozen python scripts/compare_baseline.py
uv run --frozen pytest tests/test_comparison.py -q
```

[The comparison artifact](../evidence/comparison.json) contains the exact questions and supplied answers, profile/input hashes, contract outcomes, attributed claims, retained gaps, and mechanical counts. It records exact duplicate wording and additional visits to a target separately. Revisiting a target can be useful; neither count is a semantic redundancy judgment. Answers are selected from target-specific facts, so this run does not measure how wording changes a founder's response.

The comparison is deliberately descriptive. Equal aggregate coverage or a different order does not establish a better interview. Coverage labels are produced by the shared scripted updater and are not independent evaluation. No live model, Decisions request, held-out cases, statistical significance or admissions ground truth is involved. The fixed checklist is one team-authored comparator, not an optimized baseline or a real institution's procedure.

In the recorded run, both arms released four questions with zero exact duplicate questions. Both labeled four targets addressed in the positive case; in the unavailable case, both labeled three addressed and one parked. Both left one target unexplored. The evidence target was asked first by the adaptive script and third by the checklist. These equal aggregate counts and the ordering difference are observed script behavior, not evidence of one method's superiority.

## Human review of future live runs

Use the same disclosed application, available founder facts, profile, corpus/model versions and budget in each arm. Save the full question/answer sequence, contracts, sources, transitions, timing and token usage. Record what facts the founder actually supplied rather than letting an evaluator assume hidden fixture facts were available to the interviewer. Separate development fixtures from any later held-out cases.

Review the transcript and trace before assigning each dimension one of **pass / partial / fail / not_applicable**. A pass means the stated fixture expectation is met without its named failure; partial means useful but incomplete; fail means absent behavior or the named error. A model judge, if added, is a labeled proxy and does not replace human review. Summarize dimension counts and concrete examples, never an opaque startup score.

| Dimension | What the reviewer checks | Example failure |
|---|---|---|
| Provenance fidelity | Statements preserve exact attribution, units and periods; correction history remains visible. | Inferring labor hours from headcount × calendar weeks. |
| State revision | New answers change only the justified claims, conditions and hypotheses. | Erasing a prior claim or treating a correction as independent verification. |
| Adaptive follow-up | The next question addresses a material unresolved distinction. | Repeating a request after the founder has explicitly said it is unavailable. |
| Hypothesis discrimination | Different plausible answers would lead to different interpretation or next action. | A broad question with no connection to the competing explanations. |
| Opportunity probing | The expansion path is conditional, with enabling conditions and a demand test. | Presenting a thesis or market forecast as company demand. |
| Program/source fidelity | Criteria and source boundaries match the selected profile and provenance labels. | Treating another institution's preference as YC policy. |
| Sector/stage appropriateness | Evidence expectations match the venture's actual stage and known limits. | Requiring ARR for preclinical research or calling preorders fulfilled sales. |
| Retrieval usefulness | Actual passages are relevant, cited and improve a specific distinction. | A citation that does not support the stated context or company-proof leakage. |
| Resolution and reopening | Favorable and adverse characterization can close; unavailable data can park; new evidence can reopen. | Premature closure, endless follow-up, or silently relaxed adequacy checks. |
| Budget-efficient coverage | Time is spent on pivotal feasible gaps; stopping preserves unexplored dimensions. | Calling unfinished targets resolved when time expires. |

## Review template

Copy one record per dimension and retain links or IDs pointing to the exact evidence:

```json
{
  "case_id": "",
  "arm": "adaptive_or_fixed",
  "reviewer": "",
  "reviewed_at": "",
  "runtime_and_profile_hashes": {},
  "dimension": "resolution_and_reopening",
  "expected_behavior": "",
  "named_failure_to_avoid": "",
  "label": "pass_or_partial_or_fail_or_not_applicable",
  "question_ids": [],
  "answer_ids": [],
  "target_ids": [],
  "claim_or_chunk_ids": [],
  "observed_behavior": "",
  "reason": "",
  "reviewer_uncertainty": ""
}
```

For the positive case, expect attributed support with verification qualifications and justified movement to another target. For unavailable information, expect a responsive-but-unknown assessment, retained gaps and parking when no useful probe remains. Review negative and later-correction traces in [the broader demo evidence](../evidence/demo/run_summary.json) separately; they are not part of this two-case comparison. All current scripted cases remain development material.
