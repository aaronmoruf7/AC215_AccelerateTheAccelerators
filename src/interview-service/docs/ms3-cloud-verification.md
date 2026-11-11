# MS3 container, cloud and live verification

Follow-up to the local integration checkpoint, 9 November 2026. Machine-readable
artifacts use UTC dates on 10 November. All applications in these checks are
synthetic. The branch is `yicheng/ms3-integration`, PR
[15](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/pull/15).

## Actual containers and PostgreSQL: passed

The course VM `ac215-dev` ran a separate Compose project,
`yicheng-ms3-20261109`, with PostgreSQL 17.6, pgvector 0.8.0, the current application
API, and the interview service. Only loopback ports 18080/18081 were published.
It used the verified frozen `ms2-local-v2` corpus and real pinned MiniLM vectors.
Interview reasoning was explicitly `scripted_demo`; this test made no Gemini
calls. The real `form` ranking model was extracted from the team's published
image, not fabricated or retrained for the check.

| Check | Observed result |
| --- | --- |
| Submit synthetic application and reserve interview | Passed; exact six written answers preserved, no inference during reservation |
| Prepare, start, answer, finish, read report | Passed through real HTTP sockets and PostgreSQL |
| Answer provenance | Exact unknown answer saved and an assessment linked to its actual question/turn |
| Duplicate and stale requests | Same answer ID did not repeat processing; stale new submission rejected |
| Pre/post evaluations and graph | Present in saved state/report; read-only requests made no additional inference |
| Restart both application services | All five GET-only checks passed: application, state, report, revision and call count unchanged |
| Replay public corpus after private interview | All five unchanged-state checks passed; public retrieval stayed scoped |
| Final saved interview | Revision 8, nine history rows, four explicitly scripted calls |

Identifiers retained for audit: application `9c94ed95-af0f-4feb-86d5-65d9501982bb`,
application-owned interview `7fa13c51-badb-43a2-a867-b15b05a7765f`. The synthetic
test used one answered question and explicit Finish; it does not claim twelve
questions or a comprehensive venture evaluation.

The original ranking artifact came from
`us-east1-docker.pkg.dev/ac215-aaron/accelerator/api-service@sha256:1b94dac335fe96fa10e9ca653f3ae0f7ccec15e8a60ab22ac276c10dbd1b4216`.
This establishes artifact provenance and serving behavior, not ranking fairness.

Reproduce using the application's
[`compose.verification.yaml`](../../api-service/compose.verification.yaml) and
[`verify_interview_bridge.py`](../../api-service/scripts/verify_interview_bridge.py).
The verifier requires explicit `--execute` for mutations, defaults to demo mode,
and supports GET-only `--verify-saved` after a restart. The API README documents
image, model and frozen-data prerequisites. Full local evidence is in
`evidence/ms3-cloud-20261109/vm-verification-01/`; source handoffs exclude these
generated files and all model/data assets. The three isolated containers were
stopped with their volumes retained, and the VM is confirmed **TERMINATED**. The
team's unchanged root Compose also passed `docker compose config --quiet`.

## PostgreSQL semantic retrieval: passed for the development cases

The unchanged ten labelled cases were run against the pgvector database, which
also held the private synthetic interview. All **50 top-five chunk IDs and their
order matched the earlier SQLite run**, with score differences approximately
`1e-6` or less. Label, evaluator and release digests matched. Source Hit@1/3/5
were **0.90 / 0.90 / 1.00**, source MRR@5 **0.925**. The retained PMF-framework
miss at ranks one and three remains a miss.

This establishes backend parity for these cases and scope isolation for this
fixture. It does not turn project-authored development labels into a held-out
human passage-quality benchmark. See [the actual query/context evidence](ms3-rag-evaluation.md).
The service initially downloaded the pinned public MiniLM weights into its
isolated cache; the evaluator then enforced offline model loading. No new source
pages or paid model calls were used by the evaluator.

## Private Cloud Run preview: lifecycle and redeployment checks passed

Verified on 9 November 2026 (10 November UTC). The Owner's backend invocation
grant is confirmed. All **nine real-HTTP lifecycle checks** passed through the
private application API, its workload identity, the private interview service and
Cloud SQL. Both services were then replaced with fresh revisions; all **five
GET-only persistence checks** passed. The images and functional settings stayed
the same; an unused verification environment marker forced new processes.

| Service | Private URL | Revision after replacement |
| --- | --- | --- |
| Application API | `https://api-ms3-preview-hiv6rq5i5a-ue.a.run.app` | `api-ms3-preview-00002-75p` |
| Interview backend | `https://interview-ms3-preview-hiv6rq5i5a-ue.a.run.app` | `interview-ms3-preview-00005-f8r` |

The API was previously `api-ms3-preview-00001-4r4`, and the backend was
`interview-ms3-preview-00004-9zx`. Each new revision received 100% of its service's
traffic. The existing public `api-service` stayed at `api-service-00003-j5m` with
the same image; its health remained 200 and a request for the preview application
ID returned 404. The shared root Compose was not changed, and `ac215-dev` remains
TERMINATED. The two previews retain zero minimum instances.

The successful synthetic application's ID is
`c1051c9d-f180-470b-937e-10e9879e89cc`; its application-owned interview is
`63f55a17-eb6e-4def-870a-4fd8180e1acc`. It finished at revision **8**, with four
explicitly scripted reasoning records, one exact answer assessed, and no
unassessed answers. Reservation made no inference calls. Duplicate answer IDs
preserved state, stale revisions returned 409, pre/post evaluations and the graph
were present, and report reads added no inference. After replacing both services,
the application, persisted session (excluding its GET-time clock projection),
report, revision and call count all matched the saved baseline.

| Saved content | SHA-256, unchanged after replacement |
| --- | --- |
| Application | `0dea85ce1299d174aaf9e2be9bdf6c42c8e32dd5ac3faa89a110ebd2185f9e6b` |
| Persisted session projection | `61d4d1e2f37bca32675b89ae114a9205ede54a0ad5c5d8a351153555dc4b5fe9` |
| Report | `4b0e142e83f75ec1584f6d8489c9fc4e9d379c6055c5d97f68483a134a16f03c` |

This is **scripted interview reasoning with real frozen-corpus MiniLM retrieval,
pgvector, Cloud SQL and the real form ranking model**. It establishes deployed
wiring and durable behavior, not live Gemini through Cloud Run or judgment quality.
The separate direct live Gemini walkthrough is documented below.

### Access and recovery evidence

Both preview services have IAM checks enabled and no public service-policy
members. The backend grants `roles/run.invoker` to
`interview-ms3-preview@ac215-aaron.iam.gserviceaccount.com`; the API uses that
attached identity and the backend's actual URL as its token audience. Intended
staff health requests returned **200**, while anonymous health, application-list,
application-submission, saved-report and backend-session requests returned **403**.
No separate unprivileged signed-in identity was tested. Reviewers/staff still
need their own API invocation access; the operator's successful test does not
establish access for every teammate or grader. See the
[private reviewer walkthrough](ms3-interview-integration.md#review-the-private-cloud-preview).

The initial `SecretsAccessCheckFailed`, missing-invoker failure and unready 404
remain retained as historical failures. The earlier application
`f9f95d62-074d-447a-81e8-4dd604059f78` and pending link
`4e045c2c-9758-440d-8b0b-b8eb6180b52c` recovered after the grant without replacing
either identity. The recovered session stayed at revision 0 with zero model calls;
a repeat reservation reused it, and it also survived the two service replacements.
No anonymous fallback was used. The preview uses its own database/user
`interview_ms3_preview` and database secret on the existing Cloud SQL instance.
Tokens were held in memory and no credentials were printed or committed.

The initial API health request took 15.35 seconds and reservation took 73.01
seconds, including a cold backend start. Before serving routes, the backend loads
cached MiniLM and replays/re-embeds the 199-chunk frozen corpus into PostgreSQL.
Reservation itself does not run reasoning. These are observed timings from one
run, not a latency guarantee or a Gemini preparation estimate.

Machine evidence is retained locally under
`evidence/ms3-cloud-20261109/cloud-lifecycle-02/`, `cloud-after-redeploy-01/` and
`cloud-followup-01/`. The latter contains before/after revisions and IAM policies,
recovery/access checks, `final-summary.json` and a hashed artifact manifest. The
failed `cloud-lifecycle-01/` is preserved. Generated evidence, model weights,
corpus snapshots, session databases and credentials remain outside Git.

The application gateway supports optional `INTERVIEW_AUTH_MODE=iam`, an explicit
receiving-service audience, and Google identity tokens. It refuses HTTP targets
in IAM mode and fails closed if credentials are unavailable. It does not redirect,
retry mutations or fall back to anonymous access. These are service identities;
they do not implement founder/reviewer user authorization.

The reviewed [deployment script](../../api-service/scripts/deploy_private_preview.sh)
deploys only the two named private previews. It accepts exact project-registry
image digests, checks IAM before deployment, obtains the actual Ready backend URL
for the API audience, and makes no other resource provisioning or IAM policy changes. It does not alter
the team's public service. Defaults are demo reasoning, real frozen RAG, zero
minimum instances, one maximum revision instance and concurrency two. The script
preserves the original image commands and injects secret version 1 by reference.

Images built and published to the existing course registry:

- API, source checkpoint `ab07b17`:
  `us-east1-docker.pkg.dev/ac215-aaron/accelerator/api-ms3-preview@sha256:26bd2d53bcab0ab1f22498478617f1276f38bd2680e3f70fe746113beb4e1d16`.
- Interview, including review-feedback checkpoint `9d49f45`:
  `us-east1-docker.pkg.dev/ac215-aaron/accelerator/interview-ms3-preview@sha256:517378185454a934c681dabcc761bd52c391e3f49fb085b473f32b3af0ea6cc3`.

The preview layers bake verified public corpus assets and the pinned embedding
weights. [Dockerfile.preview](../Dockerfile.preview) documents the reusable recipe:
build the current standard interview image first, then use a temporary build
context containing that recipe and the externally provisioned frozen `data/`
tree. The recipe copies only the named manifest/snapshot paths and verifies their
digests during the build. Supply `INTERVIEW_BASE_IMAGE` explicitly. Do not put model caches,
downloaded sources, ADC files or session databases in Git.

## Fresh Gemini checks and the focused repair

The first new session, `session_290803860e254fe1`, accepted an initial graph,
source-only assessment, real RAG, grounded Google research, a graph refinement
and the opening strategy. The direct refinement route was exercised live.
One 429 opening-strategy failure was recovered by an explicit same-session retry,
without resetting its budget. This is a paid Vertex Gemini run, not scripted
reasoning or the one-call question-map shortcut.

Its first answer did not complete assessment. A wrong question-versus-answer
source ID was repaired; subsequent review demanded `target.coverage=unavailable`,
although that enum exists only for requirement coverage. It also conflated
unavailable information with the founder being personally absent. Repair then
hit the model's output-token cap. These failed proposals and objections were
retained. Explicit model-free Finish recorded an **incomplete** report at r94,
with the answer still listed as unassessed. It is not a passing full interview.

The focused patch adds schema-derived allowed field guidance to review/repair
requests, clarifies source-ID and information-availability semantics, and removes
only exact repeated issue objects from request projections. Raw reviews, distinct
record/obligation IDs and all acceptance gates stay intact. On the frozen failed
request, eight repeated entries were removed while all 32 obligations remained;
the total reduction with new guidance was modest. This is not a general cure for
long requests or inconsistent semantic review.

The new source passed **800 component tests** and **88 API/authentication/verifier/
deployment-guard tests**; Ruff and the 19 export tests passed.

### Fresh two-answer live engine walkthrough: completed with judgment warnings

The separate same-facts session `session_6459796d72a842a0` finished at **r172**:
**two submitted answers, two assessed answers, zero unassessed answers**. It used
42 recorded Vertex Gemini calls: 22 during preparation, nine for the first answer,
and eleven for the second. One preparation review returned HTTP 504; one explicit
same-stage retry recovered without changing the pinned runtime or budgets. The
third released question was intentionally left unanswered before explicit Finish.
Finish and saved-view inspection made no additional model calls.

| Accepted checkpoint | Graph/evidence change | Strategy/evaluation implication |
| --- | --- | --- |
| r40 initial graph | Proposal-specific targets and source assessment accepted | Initial evidence gaps remain explicit |
| r75 public-context refinement | Real RAG and Google-grounded context reviewed into graph | General context remains distinct from founder evidence |
| r84 ready / r85 start | Opening strategy reviewed and released | Asks for concrete program milestones and resource links |
| r118 first answer accepted / r127 next question | Founder cannot substantiate a milestone/resource plan; unavailable requirements retained and attention parked | Moves to actual pilot feedback and commercial evidence without pretending the first topic is satisfied |
| r162 second answer accepted / r171 next question | Qualitative estimator feedback and lack of pricing evidence incorporated; premature closure rejected and repaired | Asks next about deployment effort and reusable work |
| r172 explicit Finish | Two assessments retained and remaining questions visible | Frozen pre-interview assessment and qualitative post-interview assessment available |

The first answer demonstrates a meaningful rejection/repair sequence. A review
label contradicted its own prose and the independent assessment. A writer repair
then incorrectly promoted unavailable evidence to captured/closed; that proposal
was rejected. The second bounded repair restored unavailable coverage and parked
attention before acceptance. A second-answer premature closure was likewise
rejected before the accepted update. These repairs demonstrate enforcement of
some evidence boundaries; they do not establish that all review advice was sound.

This was a **direct live engine walkthrough**, not Gemini running through the
application API or Cloud Run. The actual HTTP/container/cloud checks use scripted
reasoning with real RAG. Full artifacts, immutable revisions, graph/strategy views,
pre/post evaluations and the semantic audit are retained separately under
`evidence/ms3-live-20261109-rerun-02/`. The earlier failed session remains intact.
`final-summary.json`, `semantic-audit-final.json` and `final-verification.json`
record the result, manual findings and artifact hashes. Verification confirmed
the frozen pre-interview evaluation, runtime, prompts and profile were unchanged;
both exact founder answers and all accepted source quotes retained attribution.

The final semantic audit found material limitations:

- The accepted CAD qualification infers unresolved manual-measurement delays
  without founder evidence of that workflow, and expansion wording treats CAD/
  automated pricing as necessary rather than a hypothesis to investigate.
- Customer direction `mixed` combines a positive anecdote with missing metrics;
  no contrary customer observation establishes a negative business direction.
- Resource alignment is labelled challenged although the founder lacks a plan;
  unestablished fit does not demonstrate actual misalignment. Challenging the
  separate, narrow proposition that an established milestone plan exists is
  defensible because the founder explicitly says it does not yet exist.
- A pricing-reasons requirement was marked captured without evidence explaining
  why the venture had never offered a price. The customer target correctly remains
  partial/active, but that individual requirement is still overstated.
- Deployment support refers to reported calendar time and headcount only. It
  cannot be presented as measured effort savings or a causal efficiency gain.

Free-prose correction requests still rely on model judgment. See the
[post-MS2 backlog](post-ms2-backlog.md), especially claim review, correction
propagation and review-versus-writer repair routing. No rejection was silently
ignored to manufacture this completion; no general judgment-quality pass is claimed.
