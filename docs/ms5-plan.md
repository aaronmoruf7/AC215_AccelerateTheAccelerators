# Milestone 5 — everything we have to do

Showcase **Mon 14 Dec**. Everything due **Tue 15 Dec, 10:00 pm ET**. No late submissions.
Written 5 Dec 2026. Page: https://harvard-iacs.github.io/2026-AC215/milestone5/

Aaron's own items are split out into [`ms5-aaron.md`](ms5-aaron.md).

## Where we are, in one screen

Updated 7 Dec. **The engineering is essentially done.** All three objectives are built and the
app is live at http://34.23.98.253. What is left is six things, and three of them belong to
other people.

| what is left | whose | blocks what |
|---|---|---|
| **Video** — 6 min | Aaron Moruf, all appear | 50% of the grade. Not started |
| **Blog post** — 600–800 words | Aaron Moruf | 30% of the grade. Not started |
| Scaling demo and evidence — **#43** | Aaron Mc | Objective 1's last required piece |
| Coverage gate to 70%, data-processor tests — **#41** | Aaron Mc | Objective 2 |
| Untested-modules document — **#42** | Aaron Mc | Objective 2 |
| README usage examples and known issues — **#44** | Aaron Mc | Repo deliverable |
| Integration tests on every PR — **#45** | Yicheng | [CI checks the required suites](testing.md#api-integration-on-every-pull-request) |
| Reviewer screen for the summary endpoint — **#46** | Yicheng | [Reviewer walkthrough](../src/frontend-app/README.md#check-the-interview-from-the-queue) |
| Interview image cannot be rebuilt — **#50** | Yicheng | Blocks leaving demo mode |
| Showcase kit: QR code, flair | all three | 5% plus the booth |

Everything else on this page below is either checked off or a decision rather than a task.

**One thing to get right:** `main` is the branch now. It is the default branch, it is graded,
and merging to it deploys. `CLAUDE.md` said `milestone4` until 7 Dec, so anyone who started
from the old instructions should re-base onto `main` before opening a pull request — work
landed on `milestone4` passes every check and still never reaches the graded branch or the
live site.

## Where the grade actually is

| | share | state |
|---|---|---|
| Video — 6 min, MP4, 720p | **50%** | not started |
| Blog post — 600–800 words | **30%** | not started |
| GitHub repo | 10% | mostly exists |
| Group flair | 5% | not started |
| Peer evaluation | 5% | forms not open yet |

Half the grade is a six-minute video. The engineering below is worth 10%. It still has to
happen — the app must be live for the showcase — but the video and the blog cannot be the
thing we do last.

---

## Objective 1 — Kubernetes

Nothing exists. No manifests, no Helm chart, no Terraform, no Pulumi. We are on Cloud Run.

- [x] Create a GKE cluster — `accelerator`, us-east1-b, 2 × e2-standard-2
- [x] Manifests for all three services — `k8s/10-`, `k8s/20-`, `k8s/30-`
- [x] Cloud SQL — proxy sidecar on 127.0.0.1:5432 in both database-using pods, authorized by
      Workload Identity. `setup.sh` rewrites the stored URLs from unix-socket to TCP form
- [x] Secrets — piped from Secret Manager into Kubernetes secrets by `setup.sh`, never
      written to disk or a committed file. (There is no Gemini key to move: the service runs
      in demo mode)
- [x] **Public URL — http://34.23.98.253** (`/apply`, `/review`). LoadBalancer service
- [x] Interview service stays private — ClusterIP, `EXTERNAL-IP <none>`. So is api-service;
      the front end's nginx proxy is the only way in
- [x] **Documented** — `k8s/README.md` for the reasoning, and the README's deployment chapter
      now leads with Kubernetes instead of Cloud Run *(7 Dec)*
- [ ] **Scaling demo** — **#43** *(Aaron Mc)*: scale replicas up and down, record the commands, capture
      screenshots or logs. This is explicitly required, not optional
- [ ] Decide what happens to the Cloud Run services — leave them, or retire them. They cost
      about nothing (scale to zero) but they are a second answer to "where is this deployed",
      and the MS3 preview services are what the interview image was pulled from

## Objective 2 — CI/CD

- [x] **CI runs on main already** — `ci.yml` triggers on `push:` with no branch filter
- [x] Unit tests across containers — `test` matrix covers api-service, interview-service,
      data-collector, data-processor, ml-workflow
- [x] `model-training` **is** in both matrices now (`ci.yml` lines 38 and 75)
- [ ] **Raise the coverage gate from 50% to 70%** — **#41** *(Aaron Mc)* (`ci.yml`, two places: the summary line
      and `--fail-under`)
- [ ] **`data-processor` is at 60% — below the 70% bar.** Real test-writing work — **#41** *(Aaron Mc)*
- [ ] Confirm `ml-workflow` (73%) and every other component clears 70% with the new gate
- [ ] **Write the "what lacks testing" document.** — **#42** *(Aaron Mc)* Name the functions
      and modules with no coverage
- [x] **Integration tests against the exposed API on every PR** — **#45** *(Yicheng)*.
      [The unfiltered CI workflow](testing.md#api-integration-on-every-pull-request) runs and
      checks the API bridge and interview suites. Only the heavier system tests use path filters.
- [x] **CD: deploy to the cluster on merge to main.** The `deploy` job in `ci.yml`. It runs
      only after lint, all six image builds and both test suites pass, then applies the
      manifests, waits on three rollouts and verifies `/api/health` reports
      `model_loaded: true`. Proven on a real merge, not just configured
- [x] **Workload Identity Federation** — pool `github`, provider `github-oidc`, service
      account `github-deploy@`. No key anywhere in GitHub. The provider's attribute condition
      is pinned to this one repository, and that pin is the security boundary: without it any
      repository could present a valid token. Built by `scripts/setup-cicd.sh`
- [x] **api-service is deliberately excluded from CD** — and that is the right answer, not a
      gap. CI builds that image with a *placeholder* model to prove the Dockerfile assembles;
      deploying it would swap a real model for a stub. A new model ships as a W&B artifact and
      an explicit rebuild
- [x] **`main` is the project now** — PR #47 merged. It was a fast-forward: the merge-base of
      `main` and `milestone4` was main's own only commit. `CLAUDE.md` updated on 7 Dec so the
      rest of the team targets `main`

## Objective 3 — ML workflow

- [x] Preprocessing, training and evaluation in the pipeline — Vertex, digest-pinned
- [x] **Validation gate exists** — `evaluate()` in `src/ml-workflow/pipeline.py:155` returns
      pass/fail on `test_auc >= minimum_auc`, default 0.65
- [x] **Threshold documented** — `docs/model-validation.md`: test AUC ≥ 0.65, why AUC and not
      accuracy, why 0.65 against the 0.714 `form` reaches, where it is enforced at both
      training and image-build time, what is warned about but deliberately not gated, and
      three honest gaps
- [x] **Automated retraining** — `.github/workflows/retrain.yml`: on a push touching the data
      processor, training code or pipeline; every Monday 07:00 UTC; and on request with
      `variant` and `minimum_auc` inputs. It has run green on its own schedule
- [x] **`build.sh` pulls the W&B artifact** — `fetch_model.py`, defaulting to
      `MODEL_SOURCE=wandb`, and it refuses an artifact scoring below the threshold.
      `MODEL_SOURCE=disk` is still there for local work.

      **This one mattered more than it looked.** The deployed model scored 0.7138, but every
      artifact in W&B was 0.6952 or lower and dated 9 Nov — all from before the `build_label`
      fix. Pulling `latest` would have *silently undone* the improvement the teaching fellow
      praised. The cause was in `train.py`: it checked only the `WANDB_API_KEY` environment
      variable, so a machine logged in through `wandb login` was told tracking was not
      configured and trained without logging anything. Fixed, retrained as `model-form:v4` at
      0.7138 — the metrics reproduced exactly, which also proves the run is seeded — and the
      API image rebuilt from that artifact.

---

## Deliverables

- [~] **Repo + README** — prerequisites and setup, deployment instructions, usage and
      examples, known issues and limitations. **Kubernetes deployment section done** *(7 Dec,
      Aaron Moruf)*: the README now opens with the public URL, has a "What Milestone 5 added"
      section, and its deployment chapter leads with Kubernetes and CD, keeping Cloud Run
      below as history. Still needed: usage examples plus known issues — **#44** *(Aaron Mc)*
- [ ] **Video, 6 minutes, MP4, ≥720p** — problem and solution, technical architecture, live
      demo, challenges and solutions. 50% of the grade
- [ ] **Blog post, 600–800 words**, general audience, with visuals. 30% of the grade
- [ ] **Self and peer review forms**
- [ ] **Showcase, Mon 14 Dec** — 1-hour booth. App fully functional on a public URL, plus a
      **QR code** linking to it. Monitors provided to most teams; anything else is on us
- [ ] **Group flair** — 5%, creativity and distinctive presentation

---

## Carried over from MS4

Open work, not required by MS5, but it is in the repo and some of it is visible to a grader.

- [x] **PR #40** merged into `milestone4`
- [x] **PR #23** closed *(7 Dec)* — it targeted `milestone3`, a branch we have moved past. The
      comment says to reopen against `main` if any of the evidence is still worth keeping
- [x] **PR #49** merged *(7 Dec)* — the reviewer password, the model provenance, and the
      Gemini Developer API route
- [x] **Reviewer summary** — **#46** *(Yicheng)*. From `/review`, open an application and
      choose **Open interview**. The [walkthrough](../src/frontend-app/README.md#check-the-interview-from-the-queue)
      checks the provisional and final views, activity counts and supporting quotes.
- [~] **Demo mode.** The interview defaults to `scripted_demo` and its questions contain the
      word "illustrative". Aaron's decision: it cannot ship this way.

      Two routes exist and **both are blocked by #50**, because the image cannot be rebuilt.
      Route one is Vertex AI, which is already wired and got as far as 109 seconds of real
      model calls and plan revision 13 before failing on `Access requires an eligible paid
      billing account` — the project is on a trial. Route two is the **Gemini Developer API**,
      which has a free tier and needs no paid account; the code to select between them by
      credentials is written, tested and merged. Needs a key from AI Studio.

      One prerequisite either way: `investigation_max_calls` defaults to 24 of a possible 40
      and should be about 8 before a live booth. It is read from YAML inside the image, with
      no environment variable — so that too is behind #50.
- [ ] **The `xfail` test.** A blank profit margin is documented as dropped from training and
      is no longer being dropped. Fixing it changes which rows train the model
- [x] README said `data-processor` had **14** tests in one place and **15** in another. It is
      15: 14 passing and 1 expected-to-fail. Said that way in all three places *(7 Dec)*
- [x] **Authentication.** Aaron's addition — MS5 does not ask for it. `/review` and the
      reviewer API calls behind it are now behind HTTP basic auth from a Kubernetes secret;
      the founder side stays open because it has to be.

      **The first version of this was wrong in a way that would have passed a casual check.**
      `/review` returned 401, but `GET /api/applications` still returned 200 — the whole
      reviewer queue, readable by anyone. nginx runs its rewrite phase *before* its access
      phase, so a `map` keyed on `$uri` inside a location that rewrites `/api/(.*)` never
      matched. Keyed on `$request_uri` instead. Caught only by testing each path rather than
      assuming the realm applied.
- [ ] **Rotate the reviewer password** — it was printed into a session transcript. Note that
      `subPath` mounts do not update in place, so this needs a front-end pod restart
- [ ] Post on Ed about the billing outage — nobody else has reported it
- [ ] Tell the team the shared `docker-compose.yml` changed in #31
- [ ] **Rotate the W&B API key** — it was pasted into a transcript

---

## How to do it: three chains that run in parallel

The list is long but it is not one queue. It is three chains, and only one crossing
dependency between them.

**Chain A — deployment.** `main` merge → GKE cluster → manifests → public URL → CD on merge.
Strictly sequential, and the longest. Everything in objective 1 and the back half of
objective 2 is on it. **It has to be done by Fri 12 Dec**, because the video needs a live app
to film and the showcase needs it standing up on the 14th.

**Chain B — tests and the ML workflow.** Coverage to 70%, `data-processor` tests, the
untested-modules document, integration tests on every PR, automated retraining, the W&B pull.
Nothing here waits on Chain A.

**Chain C — communication.** Video, blog post, QR code, flair. 80% of the grade. Only the
demo footage waits on Chain A; the script, the blog, and the diagrams can be written today.

**The one crossing dependency:** the W&B pull in Chain B unblocks api-service CD in Chain A.
Do it early in B, not late.

## Dates

| by | what |
|---|---|
| Fri 5 Dec | `main` merge done. Blog outline and video script started |
| Mon 8 Dec | GKE cluster up, manifests running the three services |
| Tue 9 Dec | W&B pull done. Coverage gate at 70% and passing |
| Thu 11 Dec | Public URL live and stable. CD deploying on merge to main |
| Fri 12 Dec | Scaling demo recorded. Blog draft done. App frozen for filming |
| Sat 13 Dec | Video recorded and cut. QR code. Booth kit |
| Sun 14 Dec | **Showcase** |
| Mon 15 Dec | README and untested-modules doc final. Submit by 10 pm ET |

## Who does what

Settled 5 Dec by Aaron.

| # | item | owner |
|---|---|---|
| Obj 1 | Kubernetes — cluster, manifests, Cloud SQL sidecar, ingress, scaling demo | Aaron Moruf |
| Obj 2a | `main` merge, CD on merge, Workload Identity Federation | Aaron Moruf |
| Obj 2b | Coverage 50%→70%, data-processor tests, untested-modules doc, integration tests every PR | Yicheng He |
| Obj 3 | Automated retraining trigger, W&B pull in `build.sh`, document the threshold | Aaron Moruf |
| Del 1 | Repo + README | Aaron Moruf |
| Del 2 | Video — Aaron frames it; everyone contributes by appearing in their own part | Aaron Moruf, all |
| Del 3 | Blog post | Aaron Moruf |
| Del 4 | Self + peer review forms | all three |
| Del 5 | Showcase — booth, QR code, flair | all three |

Two notes on this split:

**Aaron McDonald has no named item.** 5 commits of about 132, and the peer evaluation form
asks directly about individual contributions. Yicheng maintains her own
`src/interview-service/CONTRIBUTIONS.md` staking out her scope; nothing equivalent exists for
Aaron Mc. Whatever we decide, decide it on purpose rather than by default.

**Aaron Moruf owns six of nine items** on a ten-day clock, including the entire critical path
and both written deliverables. If anything has to give, the thing to hand off is the blog
post — it needs no cluster access and it is 30% of the grade.


## Not on the list, because we do not know yet

- **The template repository.** The MS5 page says *Template Repository: [ADD LINK]* — it has
  not been posted. It may dictate a repo structure we do not have. Watch for it on Ed
- **Self and peer review forms** are not open yet
- **Which submission portal.** The page says only "the course submission portal"
- **What a live booth costs.** An hour of visitors running real interviews against Gemini, on
  the $300 trial. Worth a number before deciding demo mode, given $37 of the last $51 was
  Gemini
- **Whether the Cloud Run services get retired** once Kubernetes is up, or stay as a fallback

---

## Filed issues

| # | item | owner |
|---|---|---|
| [#41](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/issues/41) | data-processor to 70%, lift the CI gate | Aaron Mc |
| [#42](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/issues/42) | document what lacks testing | Aaron Mc |
| [#43](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/issues/43) | Kubernetes scaling demo and evidence | Aaron Mc |
| [#44](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/issues/44) | README usage examples and known issues | Aaron Mc |
| [#45](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/issues/45) | integration tests on every PR | Yicheng |
| [#46](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/issues/46) | surface the reviewer endpoint in /review | Yicheng |
| [#47](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/pull/47) | bring `main` up to the project (PR) | ✅ merged |
| [#49](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/pull/49) | reviewer password, model provenance, Developer API (PR) | ✅ merged |
| [#50](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/issues/50) | interview image cannot be rebuilt from the repo | Yicheng |

## Log

- **5 Dec** — Read the MS5 page, built this tracker, split the work, filed #41–#46.
  Opened PR #47 (`milestone4` → `main`). Merged #40.
- **5 Dec** — **Objective 1 is substantially done.** Cluster up, all three services running,
  app live on a public URL at **http://34.23.98.253**. First time the front end has been
  deployed anywhere — its image was not previously in the registry. Branch
  `aaron/k8s-deployment`, commit `7d7a04c`, pushed.
  Three things worth remembering, all written up in `k8s/README.md`: `e2-medium` cannot run
  this (GKE system pods already request 736m of 940m allocatable CPU); nginx needs the
  *fully qualified* service name because its resolver ignores `/etc/resolv.conf` search
  domains, and the symptom is pages serving 200 while only `/api/` 502s; and the front-end
  image builds on Cloud Build, which avoids both local Docker and arm64-to-amd64 mismatches.
  Left to do on Obj 1: the scaling demo (#43, Aaron Mc) and deciding what happens to the
  Cloud Run services.
  Next: PR #47 needs merging, then CD on merge to main.
- **6 Dec** — **Objectives 2 and 3 closed.** PR #47 merged, so `main` is the project. CD built
  and *proven*: merging #48 ran "Deploy to GKE: success" and "Retrain: success" on their first
  real runs, through Workload Identity Federation with no stored key.
  Objective 3 done in one pass — the threshold documented, retraining automated, and
  `build.sh` switched to a W&B pull. That last one surfaced the worst latent bug of the
  project: every artifact in W&B predated the `build_label` fix, so pulling `latest` would
  have silently replaced a 0.7138 model with a 0.6952 one. `train.py` had been skipping its
  own tracking because it checked an environment variable instead of asking the client.
  Reviewer auth added, and its first version left the queue world-readable — nginx's rewrite
  phase runs before its access phase. Fixed and tested per path.
  Then the wall: rebuilding the interview-service image crash-loops on a corpus file that is
  gitignored *and* dockerignored and is not in the tree. Rolled back to the known-good digest,
  which never stopped serving. Filed **#50**. Live mode is behind it.
  Budget alert verified: $100/month at 25/50/90/100%, measuring spend *before* the credit,
  which is the exact thing that failed in November.
- **7 Dec** — **PR #49 merged, #23 closed, and the repo pointed at `main`.** `CLAUDE.md` still
  told the team to branch from `milestone4` and target it. That was the one quiet way this
  milestone could still have gone wrong: a teammate's work would have passed every check and
  landed where it is neither graded nor deployed. Fixed, with the consequence spelled out.
  The README was rewritten for MS5 — it opened with "Milestone 4 starts here" and a paragraph
  saying the front end was not deployed. It now opens with the public URL and leads its
  deployment chapter with Kubernetes and CD.
  Verified the live app from scratch: `/apply` 200, `/review` 401, `/api/applications` 401,
  health reporting `model_loaded: true`, two days of uptime with no restarts.
  **The engineering is done. What remains is the video, the blog, and other people's issues.**

---

## After submission: turn it all off

**Do this on 16 December, once the grade is in.** The $50 education credit ran out on
1 December without warning and took both services down with it; the only reason that is not
happening again is the gross-spend budget alert. Running cost now:

| what | per day | notes |
|---|---|---|
| GKE nodes, 2 × e2-standard-2 | ~$3.20 | the big one |
| GKE management fee | $0 | free tier covers one zonal cluster |
| Cloud SQL `accelerator-db`, db-f1-micro | ~$0.25 | |
| Cloud Run, 3 services | ~$0 | scale to zero; only pay per request |
| Load balancer | ~$0.60 | |
| **total** | **~$4** | about $120/month if left running |

Teardown, most expensive first:

```bash
# 1. the cluster -- this is almost all of the cost
kubectl delete namespace accelerator          # releases the load balancer
gcloud container clusters delete accelerator --zone=us-east1-b --project=ac215-aaron

# 2. the database. TAKE A BACKUP FIRST if the rows still matter
gcloud sql instances delete accelerator-db --project=ac215-aaron

# 3. the Cloud Run services, if they have not already been retired
gcloud run services delete api-service            --region=us-east1 --project=ac215-aaron
gcloud run services delete interview-ms3-preview  --region=us-east1 --project=ac215-aaron
gcloud run services delete api-ms3-preview        --region=us-east1 --project=ac215-aaron
```

What is safe to leave: Artifact Registry images (pennies), Secret Manager secrets (free at
this volume), the GCS bucket holding the GALI release. Delete the cluster and the database and
the bill effectively stops.

**Do not delete anything before 15 December.** The showcase is on the 14th and the submission
is graded from a live URL.
