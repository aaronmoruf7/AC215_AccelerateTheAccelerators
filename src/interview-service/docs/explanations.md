# Explaining questions and determinations

Use **Why this question?** beneath an interviewer message, or **Why this
assessment?** beneath an assessed answer. The reviewer also offers explanations
for target status, historical question selections, and why the interview ended.
Nothing expands until requested. The explanation is a read-only projection of
saved evidence; opening it does not make another model call, advance a turn, or
change an assessment. An active elapsed interview clock continues running.

Each explanation shows the recorded rationale, relevant conditions and competing
hypotheses, exact attributed claims, contract requirements and coverage, remaining
gaps, and any explicitly linked retrieved context. Follow-up explanations include
the preceding answer and its target determination in a separate section, so a move
to another target is understandable without treating the old answer as evidence
for the new target. Answer explanations retain the exact answer even when no new
claim was extracted. Question explanations also
show candidate alternatives and the deterministic selection rules: feasibility,
blocking ambiguity, mandate relevance, program priority, discrimination,
answerability, burden, and stable ID tie-breaking. These are ordinal planning
labels, not probabilities or founder scores.

An answer is sufficient when it characterizes the requested information under its
contract. A concrete negative observation can therefore close a target with a
challenged condition. Missing information can leave it active or park it as
unavailable; neither means a favorable assessment. Closing a target retains
verification needs and reopening triggers. The UI keeps these distinctions
visible rather than using a single “good answer” score.

Historical questions resolve to the earliest saved revision containing their
selection. Historical answers resolve to their first saved assessment, before the
next planning stage. Later corrections cannot rewrite what was available then.
The displayed revision identifies that boundary. The latest target explanation
shows its current state and earlier transitions; the full review remains the
place to inspect the current overall interpretation. Older sessions work through
their archived pending question/candidate links. If the required historical record
is absent, the app reports an explanation unavailable instead of inventing it.

Original application material with no recorded link to a target is shown
separately as input context, not promoted to supporting evidence. Retrieved
passages appear only when explicitly cited by the selected candidate or a context
node linked to the relevant targets, conditions, or hypotheses. Source context
does not prove company claims. These explanations expose recorded, reviewable
justifications and evidence relationships; they do not reconstruct a model's
private reasoning or establish that its interpretation was correct.

## API and extension boundary

```text
GET /api/sessions/{session_id}/explanations?kind=question&record_id={question_id}
GET /api/sessions/{session_id}/explanations?kind=question&record_id={decision_id}
GET /api/sessions/{session_id}/explanations?kind=answer&record_id={answer_turn_id}
GET /api/sessions/{session_id}/explanations?kind=target&record_id={target_id}
GET /api/sessions/{session_id}/explanations?kind=finish
```

Omitting `record_id` selects the latest question selection or answer assessment.
Targets require an ID. IDs are resolved only within the requested session. The
host application must supply authorization when embedding these routes; evidence
access inherits the same local-demo boundary as the rest of the interview API.

`controller.explain(...)` calls the framework-independent projection in
`explanations.py`. It uses `Storage.history` and does not depend on a reasoning
provider. Keep full revision history if retaining historical explanations. A
future storage adapter can optimize revision retrieval without changing the
explanation response. If a future selector changes its algorithm, version its
trace and explanation together; the current explanation describes
`deterministic_ordinal_v1`.
