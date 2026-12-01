# MS4: Yicheng's interviewer contribution and presentation guide

This maps the [course MS4 requirements](https://harvard-iacs.github.io/2026-AC215/milestone4/)
to the interviewer work. Start the application using the
[grader guide](ms4-interviewer.md). Source is proposed to `milestone4` in
[PR #26](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/pull/26).
The shared application/ranking frontend and complete team submission remain
team responsibilities. Independent components still need an understandable
end-to-end handoff; separate ownership does not remove that integration obligation.

## Requirement → my responsibility → implementation and proof

| Course item | Interviewer responsibility | Implementation / what to show | Status and limits |
| --- | --- | --- | --- |
| UI design and primary flows | Explain the founder and reviewer journeys | [Design](../src/interview-service/docs/ms4-design.md), original wireframe and actual UI screenshots; proposal → preparation → questions → evidence review → evaluation | Implemented; screenshots are labeled as actual scripted UI or rendered wireframe |
| Solution and technical architecture | Make component boundaries clear | UI → FastAPI → controller → reasoning/retrieval → durable state; table of technologies and modules in the design document | Implemented; independently runnable frontend plus HTTP handoff to the application system |
| Dataflow and sequence diagrams | Explain where evidence comes from and when state changes | Source normalization/chunking/embedding/retrieval diagram; one-answer sequence including persistence, model review and read-only reviewer GET | Implemented; public context and company-specific evidence have distinct roles |
| API contract and code organization | Extend the MS3 API without duplicating interview logic | [Handoff contract](../src/api-service/docs/ms4-interview-handoff.md), `/docs`, separate UI/controller/provider/retrieval/storage modules | Additive reviewer GET and optional browser links; existing reservation/report contracts preserved |
| API-connected frontend | Let a user prepare, answer, inspect evidence and finish | Original interviewer interface, graph/replay, pre/post evaluations; concise reviewer summary with linked quotes | Scripted browser lifecycle passed on its recorded version. A follow-up live controller/walkthrough run completed two assessed answers and final evaluation after three explicit saved-stage retries; live UI inspection was read-only |
| Usability | Make long-running and failed work understandable | Saved preparation stage, explicit recovery, restored exact draft/answer, stale-response guards, empty/provisional states and visible unassessed answers | Desktop and mobile cases checked; different tabs are presentation choices, not authorization |
| Containerized local startup | Run this UI and API reproducibly | `cd src/interview-service && make ms4-demo`; UI/API at `http://localhost:8002`, OpenAPI at `/docs`; named state volume | Actual build/start/browser/restart checks passed for this component. Full team stack is a separate acceptance check |
| CI build, lint and tests | Automatically check interviewer and API-bridge changes | `.github/workflows/interviewer.yml`, path triggers, reusable/manual entry points, uploaded coverage and browser artifacts | Workflow pushed; inspect the latest PR Actions result. Local checks are not a substitute for a green remote run |
| Unit/integration/system tests | Test both logic and user-visible behavior | pytest contracts, two-service in-process HTTP tests, Node state/renderer tests, real-process and container Playwright tests | Current repair checks: 854 component + 101 API + 14 Node tests passed. Earlier optional SDK and seven browser cases in each environment remain evidence for their recorded versions, not fresh checks on the repair commit |
| Backend coverage ≥50% | Measure meaningful production-code coverage | XML/HTML reports and CI failure threshold | Current API rerun: 91.94%, including branches. Component's earlier measured result: 90.32%; consult the versioned verification record and latest CI for current coverage. Neither measures LLM accuracy |
| Test documentation and screenshots | Make checks reproducible by a grader | [Testing guide](../src/interview-service/docs/ms4-testing.md), [verification record](../src/interview-service/docs/ms4-verification.md), tracked synthetic screenshots | Commands, environments, results, failures and limitations documented; downloaded data, sessions and credentials excluded from Git |
| Submission and presentation | Supply reviewable source/evidence and explain the work | PR to `milestone4`; this guide and a short demonstration | Team review/merge, final whole-team checks, presentation slides and Canvas commit submission remain distinct steps |

## What I built, in one paragraph

> I own the interview and evidence-review component. The application system helps
> reviewers decide which applications to read; my component investigates the
> remaining uncertainties through an adaptive interview. For MS4, I made that
> work independently runnable and reviewable: a frontend connected to our API,
> a compact evidence-linked reviewer summary, reliable saved-state recovery,
> a containerized demo, and automated tests with coverage and browser checks.
> The reviewer can distinguish a question being asked, an answer being recorded,
> and evidence being sufficient. A model's proposed change must pass review before
> it enters the accepted graph. We completed a live Gemini demonstration with two
> assessed answers and a final evaluation, recovering three rate-limit failures
> from saved stages. Human review still identified judgment limitations.

## Suggested 5–6 minute explanation

**0:00–0:45 — Product and boundaries.** Show the architecture diagram. Explain
the sequence: application collection/ranking → interview investigation → human
review. The two frontends support different tasks and communicate through a
stable API/session identity. They can be developed independently.

**0:45–1:30 — What changed in MS4.** Show the reviewer summary. Explain that a
reviewer needs a concise account of the saved interpretations, concerns and gaps,
with exact evidence available on demand. Show the separate activity and evidence
labels. A negative finding can be well characterized; moving on does not resolve
missing evidence.

**1:30–2:45 — User flow.** Use a prepared synthetic session in the explicitly
scripted container. Answer the actual displayed question, refresh, inspect the
linked quote and graph change, then finish and compare pre/post evaluations.
Identify the mode before demonstrating. Do not describe scripted generation as
Gemini inference.

**2:45–3:45 — API and integration.** Open `/docs` and the handoff contract. Explain
that an endpoint is an HTTP operation on the interview service; it is not the
Gemini model itself. One answer operation can trigger several bounded model calls.
GET reviewer/graph/replay reads saved results without making another model call.
Show `ui_links` and explain the distinct application interview ID and upstream
session ID. Sector and literal team context cross the boundary; inferred stage,
ranking scores and demographic proxies do not.

**3:45–4:45 — Reproducibility and tests.** Show the one-command container startup,
then the latest Actions run and coverage artifacts. Mention one meaningful failure
test: a response can be lost after the answer was saved; retrying the same message
must not spend another turn or answer a later question. Show restart persistence.

**4:45–5:45 — Live evidence and limitation.** Show the separate saved Vertex run.
It completed preparation, semantic retrieval, online research, two accepted answer
updates, follow-up strategy and an explicit Finish with evaluation. Three questions
were released; we ended the demonstration without answering the third. Explain
that three HTTP 429 failures required explicit retries of saved stages: this was
a functional pass with recovery, not an uninterrupted run. The exact answers
were submitted through the checkpoint walkthrough (the API uses the same controller) and the live UI inspected read-only.
Show one useful distinction: CAD rationale/feature-trigger requirements remained
unavailable and the target was parked, while the three-month goals stayed
prospective. Also disclose that an unsupported NLP clause and an overstatement
of absent decision rules survived review. The earlier failed run remains saved;
we did not edit its state or reset its exhausted budget.

The [completed-run evidence](../src/interview-service/docs/ms4-verification.md#completed-live-interview-after-review-repair)
records session `session_96a0fd96a7a54480`: ready at r63 after approximately
5 minutes 35 seconds; first answer accepted at r87; second accepted at r117;
Finish at r127. There were 33 model calls (30 successful responses and three
HTTP 429 failures), one RAG lookup and one online research action. Finish and
read-only projections added no model call. Source was `f715b28`, runtime `1.1.6`,
context `consequential_evidence_v8`; `2c84f40` subsequently added tests/docs.
The [original failed run](../src/interview-service/docs/ms4-verification.md#new-live-gemini-run-preparation-passed-answer-review-blocked)
ended at r111 with one unassessed answer and remains separate historical evidence.

## Readiness decision

The interviewer-side **design, source organization, frontend/API wiring,
standalone container, automated test implementation, coverage and documentation**
have concrete evidence. The exact latest CI conclusion should be read from the
PR's checks after publishing; the [verification record](../src/interview-service/docs/ms4-verification.md)
separates local and remote execution.

Do not claim the entire milestone is fully cleared until the team confirms:

1. The reviewed changes are merged into the actual `milestone4` submission branch.
2. The team's complete local startup and ranking/application-to-interviewer handoff
   work on the combined version, including whichever frontend links the team chooses.
3. The latest CI passes for the submission commit and covers the teammate-owned parts.
4. The completed live run is presented with its actual scope: two assessed answers,
   three explicit recovery retries and a final evaluation. Remaining judgment
   defects must be disclosed; this run does not establish general reliability
   or independently measured reasoning accuracy.
5. Team slides and the final Canvas commit submission are complete. The course
   specifies a 15-minute team presentation and a December 1, 10 PM ET submission.

Full cloud rollout, scaling and deployment-on-merge are later milestone work.
MS4 does not require a new Gemini training/fine-tuning step. Our application adds
retrieval, research, state, validation and review around a pretrained model; it
does not change Gemini's weights.

## Short answers for likely questions

**Why two interfaces?** Application intake/ranking and evidence-driven interviewing
are successive workflows with different users and state. A stable handoff lets
the team compose them without requiring one frontend to replace the other.

**What is new versus MS3?** MS3 established the engines, RAG and service bridge.
MS4 makes them usable and inspectable through the independent UI, richer reviewer
projection, explicit context/link handoff, container startup and automated UI/CI checks.

**Does the graph prove causality?** No. It records typed relationships among
hypotheses, observations, requirements and questions, with source references and
saved revisions. It makes the model's recorded decisions inspectable.

**Does 90% coverage mean 90% correct answers?** No. It measures executed software
branches/lines. Model judgment needs separate labeled evaluation and human review.

**Why is stage blank?** No separate stage is collected in this schema. Revenue
or headcount can inform a discussion but do not establish a stage label. We pass
literal sector/team context and the exact written progress answer instead.

**What did the live repair change?** The reviewer now receives the exact citation
and correction-field rules for each obligation. A mechanical retry reuses only
previously valid checks for the same unchanged proposal; objections still force
proposal repair and the full gate still runs. The old failed session remains
unchanged. A new session completed two assessed answers and evaluation, with three
saved-stage retries for Google 429 quota/capacity errors.

**Does a completed live run mean the judgments are correct?** No. The recorded
library capability was corrected, but a stale NLP clause and an unsupported
nonexistence claim about decision rules remained. The graph and exact quotes make
these inspectable; they do not replace independent judgment evaluation.
