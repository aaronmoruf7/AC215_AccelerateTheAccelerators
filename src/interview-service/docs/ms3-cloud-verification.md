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

## Private Cloud Run preview: Ready; service invocation grant pending

The existing public `api-service` from PR14 was left unchanged. Its anonymous
health endpoint still returned 200 with the real 25-feature `form` model. The
new preview has its own database/user `interview_ms3_preview` on the existing
`accelerator-db` instance, a separate database URL secret, and the dedicated
`interview-ms3-preview` service account. The password was generated in memory and
written directly to Secret Manager; no value was printed or committed.

The initial deployment was blocked by `SecretsAccessCheckFailed`. The owner then
granted Cloud SQL client and access to the preview's secret. Both
`interview-ms3-preview` and `api-ms3-preview` now report **Ready=True**. A new
Project IAM Admin grant to the user's account does not authorize changing the
Cloud Run service policy; Google still denied `run.services.setIamPolicy`.
The backend invocation grant for the preview service account is the remaining
owner action. Exact commands are in the
[API private-preview instructions](../../api-service/README.md).

Ready-state HTTP checks returned **403 anonymously and 200 with the intended
staff identity** for both health endpoints. Anonymous `/applications` also
returned 403. The interview health response confirms PostgreSQL/pgvector, the
pinned MiniLM model and frozen release digest; the API reports the real form
model loaded. The earlier unready 404 remains in history and was not counted as
an access-control pass. Full API-to-interview lifecycle and restart verification
on Cloud Run are still pending the workload invocation grant. An explicit
synthetic cloud attempt saved application `f9f95d62-074d-447a-81e8-4dd604059f78`
but stopped at an incomplete upstream reservation; the verifier correctly
reported failure rather than counting the saved application as an interview pass.
An explicit repeat kept the same link `4e045c2c-9758-440d-8b0b-b8eb6180b52c`
and returned `interview_identity_rejected`; no anonymous fallback was attempted.
The failed attempt is retained under `cloud-lifecycle-01/`. These checks use
Google tokens in memory; no token was printed or written to the evidence.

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
deployment-guard tests**; Ruff and the 19 export tests passed. A fresh same-facts run is retained
separately under `evidence/ms3-live-20261109-rerun-02/`; its final outcome must be
recorded before claiming a complete live integration pass. Free-prose correction
requests still rely on model judgment, and unsupported capability wording remains
a human-review concern. No rejection is silently ignored to manufacture success.
