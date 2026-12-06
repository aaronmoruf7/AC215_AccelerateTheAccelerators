# Milestone 5 — everything we have to do

Showcase **Mon 14 Dec**. Everything due **Tue 15 Dec, 10:00 pm ET**. No late submissions.
Written 5 Dec 2026. Page: https://harvard-iacs.github.io/2026-AC215/milestone5/

Aaron's own items are split out into [`ms5-aaron.md`](ms5-aaron.md).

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
- [ ] **Scaling demo** — **#43** *(Aaron Mc)*: scale replicas up and down, record the commands, capture
      screenshots or logs. This is explicitly required, not optional
- [ ] Decide what happens to the Cloud Run services — leave them, or retire them

## Objective 2 — CI/CD

- [x] **CI runs on main already** — `ci.yml` triggers on `push:` with no branch filter
- [x] Unit tests across containers — `test` matrix covers api-service, interview-service,
      data-collector, data-processor, ml-workflow
- [ ] `model-training` is **not** in the test matrix. Add it or say why not — covered by **#42**
- [ ] **Raise the coverage gate from 50% to 70%** — **#41** *(Aaron Mc)* (`ci.yml`, two places: the summary line
      and `--fail-under`)
- [ ] **`data-processor` is at 60% — below the 70% bar.** Real test-writing work — **#41** *(Aaron Mc)*
- [ ] Confirm `ml-workflow` (73%) and every other component clears 70% with the new gate
- [ ] **Write the "what lacks testing" document.** — **#42** *(Aaron Mc)* Name the functions
      and modules with no coverage
- [ ] **Integration tests against the exposed API on every PR** — **#45** *(Yicheng)*. They exist, but
      `interviewer.yml` only fires on paths under `src/interview-service/` and
      `src/api-service/`, so not every PR runs them
- [ ] **CD: deploy to the cluster on merge to main.** Does not exist. *(Aaron Moruf)*
- [ ] GitHub needs to authenticate to GCP. Workload Identity Federation is the right answer
      (no long-lived key). Needs IAM grants — see the `NEEDS_OWNER` path in
      `scripts/deploy-api.sh` for grants this account has not always been allowed to make
- [ ] **api-service cannot auto-deploy as things stand.** CI builds its image with a
      placeholder model on purpose (`ci.yml`, "Stand in for the trained model" — *never
      pushed and never run*), because the real model is copied off local disk by
      `src/api-service/build.sh`. Fix is objective 3's W&B pull
- [~] **`main` is empty** — one commit, "Initial commit". **PR #47 is open** to bring it up to
      the project. It turned out to be a *fast-forward*, not a large merge: the merge-base of
      `main` and `milestone4` is main's own only commit, so there is nothing to reconcile.
      Waiting on: **PR #40 merged into `milestone4` first** (all checks green), then #47

## Objective 3 — ML workflow

- [x] Preprocessing, training and evaluation in the pipeline — Vertex, digest-pinned
- [x] **Validation gate exists** — `evaluate()` in `src/ml-workflow/pipeline.py:155` returns
      pass/fail on `test_auc >= minimum_auc`, default 0.65
- [ ] Document the metric and threshold as a deliverable, not only as a code comment.
      The reasoning is already written there: 0.65 sits below the 0.714 `form` reaches and
      well above 0.50. Consider whether the train/test gap warning should also be a gate
- [ ] **Automated retraining is missing.** The pipeline is submitted by hand
      (`python pipeline.py --submit`). MS5 wants it triggered by new data or by code changes
- [ ] **Make `build.sh` pull the model from the W&B artifact** that `train.py` already logs,
      instead of copying `data/models/$VARIANT` off whoever's laptop. Unblocks api-service CD
      and makes "the image is the model we evaluated" true end to end

---

## Deliverables

- [ ] **Repo + README** — prerequisites and setup, deployment instructions, usage and
      examples, known issues and limitations. The README is thorough already; it needs a
      Kubernetes deployment section *(Aaron Moruf)* and usage examples plus known issues — **#44** *(Aaron Mc)*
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

- [~] **PR #40** open against `milestone4`, all checks green — **needs Aaron to merge it**
- [ ] **PR #23** stale since 13 Nov, targets `milestone3` — merge or close *(Yicheng's branch)*
- [ ] **No reviewer screen** for `GET /interviews/{id}/reviewer` — **#46** *(Yicheng)*. The endpoint is
      merged; nothing surfaces it. About an hour
- [ ] **Demo mode.** The interview defaults to `scripted_demo` and its questions contain the
      word "illustrative". Decide before the showcase: flip to real Gemini, or say it upfront
- [ ] Set `investigation_max_calls` to about 8 before any live demo — it defaults near the
      top of its range, and Gemini tokens were $37 of the $51 that ran the credit out
- [ ] **The `xfail` test.** A blank profit margin is documented as dropped from training and
      is no longer being dropped. Fixing it changes which rows train the model
- [ ] README says `data-processor` has **14** tests, the deck says **15**. It is 14 passing
      plus 1 expected-to-fail. Make them agree
- [ ] **Authentication.** Aaron's addition — MS5 does not ask for it. `/apply` and `/review`
      are separated by route, not by a role check. The founder side has to stay open, so this
      is about the reviewer side only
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
| [#47](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/pull/47) | bring `main` up to the project (PR) | Aaron Moruf |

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
