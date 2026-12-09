# Aaron Moruf — my MS5 list

Just my items. The full picture, including Yicheng's and Aaron Mc's, is in
[`ms5-plan.md`](ms5-plan.md). Updated 5 Dec 2026.

**Showcase Mon 14 Dec. Everything due Tue 15 Dec, 10:00 pm ET. No late submissions.**

---

## Blocking other people — do these first

- [ ] **Nothing right now.** The cluster is up, so Aaron Mc is unblocked on the scaling
      demo (#43). Keep it that way: if the cluster goes down, he stops.

## Do this one next

- [ ] **Re-run `./scripts/setup-cicd.sh`.** It now grants two more roles —
      `aiplatform.user` and `iam.serviceAccountUser` — which submitting a Vertex pipeline
      needs. **The Retrain workflow will fail until you do.** I was blocked from running it:
      it makes IAM changes and the permission classifier stopped me.

- [x] ~~**Retrain `form` with `WANDB_API_KEY` set.**~~ **Done** — `model-form:v4` is in W&B at
      test AUC 0.7138 and `latest` resolves to it, so building from the artifact now gives
      the same model that is deployed. The root cause is fixed too (commit `48f9c76`):
      `train.py` checked only the `WANDB_API_KEY` environment variable, so a machine logged
      in with `wandb login` was told tracking was not configured and trained without logging.
      That one printed line is why every artifact was stale. Original note below.

<details><summary>why this mattered</summary>
      The model in the deployed image scores test AUC **0.7138**. The newest artifact in W&B
      is `model-form:v3` at **0.6952**, and all four versions date from 9 November.
      `docs/model-findings.md` records 0.695 → 0.714 as exactly the `build_label` regression
      fix — the thing the TF praised. So every artifact in the store predates it: the
      deployed model was trained with no `WANDB_API_KEY`, and `train.py` skips tracking
      silently when that is unset.

      Which means **pulling `latest` today would deploy the pre-fix model** and quietly undo
      that improvement. `build.sh` now defaults to `MODEL_SOURCE=wandb`, so this has to be
      fixed before the API image is released from CD.

      ```bash
      export WANDB_API_KEY=...        # then retrain so the 0.714 model is logged
      DATA_DIR=$PWD/data/processed OUTPUT_DIR=$PWD/data/models \
        python src/model-training/train.py --variant form
      # confirm the new version is there and its AUC is 0.714
      ```

      Until then, build with `MODEL_SOURCE=disk` and know the image names no version.
</details>

## This week — the critical path

- [ ] **Merge PR #48** (`aaron/k8s-deployment` → `main`) once CI is green. It now carries the
      Kubernetes deployment, CD, the W&B pull, the `train.py` fix, automated retraining and
      the validation document. Merging it gives CD its first real run
- [x] **CD: deploy to the cluster on merge to main** — done, commit `3b8bf23`. A `deploy`
      job in `ci.yml`, gated by `needs` on all five test jobs, so a red test cannot reach the
      cluster. On PR #48 it correctly showed as *skipped*. It deploys the front end; the API
      image still waits on the retrain above
- [x] **Workload Identity Federation** — done, `scripts/setup-cicd.sh`, already run. No key
      anywhere. The provider's attribute condition is pinned to this repository, which is the
      security boundary: without it any GitHub repo could present a valid token
- [x] **W&B pull in `src/api-service/build.sh`** — done, commit `fc290ca`. Defaults to
      `MODEL_SOURCE=wandb`, records version and digest in the image as `model_source.json`,
      and refuses any model below the 0.65 AUC threshold. Blocked on the retrain above
- [x] **Automated retraining** — done, commit `f7dfca7`. `.github/workflows/retrain.yml`
      fires on a change to data-processor, model-training or ml-workflow, weekly on Mondays
      as a stand-in for new data, and by hand. Blocked on the `setup-cicd.sh` re-run above
- [x] **Document the model threshold** — done, `docs/model-validation.md`. Test AUC ≥ 0.65,
      why AUC and not accuracy for a ranking product, why 0.65 against the 0.695 → 0.714 the
      `build_label` fix moved through, where it is enforced and why in two places, and the
      honest gaps

## The grade — 95% of it, none of it started

- [ ] **Video, 6 min, MP4, ≥720p — 50%.** Problem and solution, technical architecture, live
      demo, challenges and solutions. You frame it; everyone covers their own part
- [ ] **Blog post, 600–800 words — 30%.** General audience, with visuals
- [ ] **README — part of the 10%.** Kubernetes deployment section is yours. Usage examples and
      known issues are Aaron Mc's (#44)
- [ ] **Self and peer review forms — 5%.** Not open yet; watch for them
- [ ] **Showcase, 14 Dec — booth, QR code, flair.** All three of you

## Decisions only you can make

- [ ] **Demo mode — needs you to upgrade the billing account, nothing else.** Everything for
      live Gemini is configured and was verified on 5 Dec. With `INTERVIEW_MODE=live` the
      service reached Gemini and ran **109 seconds of real model calls**, advancing the plan
      to revision 13, then failed at the review stage with:

      > `403 PERMISSION_DENIED: Access requires an eligible paid billing account in a
      > supported region`

      The project is on the **$300 free trial**, and Google does not treat a trial account as
      eligible for this model. Not permissions, not model choice — `gemini-3.5-flash` on
      `global` is the only model/location pair that exists for this project at all
      (`gemini-2.0-flash` and `2.5-flash` return 404 in every region tried).

      **Reverted to demo mode**, because live is worse than demo right now: a visitor gets an
      errored session *after* the model calls are paid for. The manifest keeps every live
      setting, so flipping `INTERVIEW_MODE: demo` → `live` in
      `k8s/20-interview-service.yaml` is the only change needed once billing is upgraded.

      **A second route is now written: the Gemini Developer API.** It has a free tier and
      needs no paid billing account. `google_provider.py` picks its endpoint from the
      credentials it has — `GEMINI_API_KEY` set means the Developer API, otherwise Vertex.
      Merged and tested (855 pass, 92%), commit `9265332`.

      **But it cannot be deployed, for an unrelated reason** — see #50. The
      interview-service image cannot be rebuilt from the repo at all: the container needs
      `/app/data/releases/ms2-local-v2.json` at start-up and that file is gitignored
      (`/data/`), excluded by `.dockerignore` (`data/`), and not in the tree. A rebuilt image
      crash-loops with *"Required local corpus file is missing"*. Verified by building one,
      watching it fail, and rolling back. The pinned digest is the only image that runs.

      So the order is: **#50 first, then live mode**. Either route then works —
      a free Developer API key, or upgrading billing.
- [ ] **`investigation_max_calls` → about 8** before any live Gemini demo. It defaults near the
      top of its range, and $37 of the $51 that ran the credit out was Gemini tokens
- [x] **Authentication — done**, commit `977b21b`. nginx basic auth on `/review`,
      `GET /api/applications`, `GET /api/applications/{id}` and the `/reviewer` endpoint.
      Founder paths untouched: `/apply` is 200, `POST /api/applications` is not challenged.
      One login, username `reviewer`; read the password with
      `gcloud secrets versions access latest --secret=reviewer-password --project=ac215-aaron`.
      Not in the repo or any transcript. Say out loud: basic auth over plain HTTP, because the
      address is a bare IP and a managed certificate needs a domain
- [ ] **Cloud Run: retire or keep?** Three services still running. They cost almost nothing
      (scale to zero) and are a fallback if the cluster misbehaves at the showcase
- [ ] **The `xfail` test.** A blank profit margin is documented as dropped from training and is
      no longer being dropped. Fixing it changes which rows train the model
- [ ] **Who presents what** at the booth

## Small, and still yours

- [ ] **Fix the stale dates in `OUTSTANDING.md`** — it says MS5 is due 12/11 and the showcase is
      Dec 10. The real dates are 12/15 and 12/14
- [ ] **README says `data-processor` has 14 tests, the deck says 15.** It is 14 passing plus one
      expected-to-fail. Make them agree
- [ ] **Post on Ed about the billing outage.** Nobody else has reported it, and it is MS5-relevant
- [ ] **Ask on Ed about the template repository.** The MS5 page says *Template Repository:
      [ADD LINK]* and it has never been posted. It may dictate a structure we do not have
- [ ] **Tell the team the shared `docker-compose.yml` changed** in #31
- [ ] **Rotate the W&B API key.** It was pasted into a transcript
- [ ] **PR #23** — Yicheng's, stale since 13 Nov, targets `milestone3`. Merge it or close it

## Found while working, not yet decided

- [ ] **#50 — the interview-service image is not reproducible.** Assigned to Yicheng. It
      blocks every change to that component, live mode included, and means the service
      cannot be rebuilt if that one digest is ever deleted from Artifact Registry. Not urgent
      for the showcase: demo mode runs fine on the pinned image

- [ ] **The Vertex pipeline cannot log to W&B.** `kfp`'s `ContainerSpec` has no `env`
      parameter, so the training step runs with no `WANDB_API_KEY` and its model is never
      registered. A pipeline-trained model passes the gate but `fetch_model.py` cannot pull
      it, so automated retraining does not yet produce a deployable artifact. Passing the key
      through pipeline parameters would put a credential in Vertex's run metadata, so that is
      not the answer. Written up in `docs/model-validation.md`
- [ ] **Nothing automatically deploys a model that passes the gate.** The gate stops a bad
      model; it does not promote a good one. Releasing the API image is still deliberate
- [ ] **The gate has never actually rejected anything.** No model has failed it, so the check
      is argued rather than demonstrated. A TF may well ask
- [x] **The deployed API image now names its model** — rebuilt from `model-form:v4`.
      `kubectl exec -n accelerator deploy/api-service -c api-service -- cat /models/form/model_source.json`
      prints the version, digest and gated AUC
- [ ] **`investigation_max_calls` cannot be set by env var** — `Field(default=24, ge=6, le=40)`
      in `configuration.py`, read from the YAML inside the image. Capping it at ~8 for a live
      booth needs a code change plus an interview-service rebuild. Only matters if billing
      gets upgraded

## After the grade is in — 16 Dec

- [ ] **Turn off everything that costs money.** Checked 5 Dec — what is actually billing:

      | | per day |
      |---|---|
      | GKE, 2 × e2-standard-2 | ~$3.20 |
      | Load balancer (34.23.98.253) | ~$0.60 |
      | Cloud SQL `accelerator-db`, db-f1-micro | ~$0.25 |
      | Cloud Run × 3 — scale to zero | ~$0 |
      | Buckets, Artifact Registry | pennies |
      | **total** | **~$4/day** |

      **Nothing should go off before the 15th.** ~$40 to the 15th, which the $300 covers
      easily, and everything running either serves the graded URL or is a fallback. The three
      Cloud Run services cost nothing because they scale to zero, so keep them as a fallback
      if the cluster misbehaves at the booth.

      **Alerts are on and correct** — checked 5 Dec. *ac215 monthly spend*, $100/month,
      thresholds at 25/50/90/100%, emailing billing admins (you). The credit-types list
      excludes `PROMOTION`, so it measures spend **before** the $300 trial credit is applied
      — it will warn while the credit is still paying, which is exactly what failed in
      November. Teardown commands are in [`ms5-plan.md`](ms5-plan.md). Cluster first

## Found on 8 Dec by driving the real app in a browser, not yet fixed

Found by submitting an application at http://34.23.98.253/apply as a founder would, then
inviting it to interview from `/review`. Every one of these is on the path a showcase visitor
walks. Listed worst first.

- [x] **A submitted application can be silently lost.** **Fixed and deployed 8 Dec.** `pool_pre_ping` plus `pool_recycle` in `store.py`. Deploying it needed an api-service build path, which did not exist -- `src/api-service/cloudbuild.yaml` is that path now. Verified: three reads in a row off a cold pool, all fine.

      *Original finding:* Submitting returned
      *"We couldn't submit that. 500 Internal Server Error"* and the row was never written:

      ```
      sqlalchemy.exc.OperationalError: server closed the connection unexpectedly
      [SQL: INSERT INTO applications ...]
      ```

      This is the connection-pool bug below, and seeing it on an **INSERT** is what makes it
      urgent rather than annoying. A visitor fills in a twenty-minute form and it vanishes.
      It cleared on retry, which is exactly why it is dangerous: it looks transient.

- [x] **Preparing an interview times out at the proxy.** **Fixed and deployed 8 Dec.** `proxy_read_timeout` 120s to 600s as a backstop, but the real fix is the next item: nothing now holds a request open across model latency.

      *Original finding:* The founder's page showed
      *"We couldn't prepare your interview — 504 Gateway Time-out"*.

      `src/frontend-app/nginx.conf:65` sets `proxy_read_timeout 120s`. Measured preparations
      have taken 43s, 52s, 66s and 135s. So the browser's request is cut off while the model
      is still working. The work is not lost — the interview service checkpoints each stage —
      but the founder sees a failure.

      Raising the timeout is the band-aid. The real fix is the next item.

- [x] **Preparation should happen in the background, before the founder arrives.** **Fixed and deployed 8 Dec.** The founder's page polls instead of awaiting, and the reviewer's screen starts preparation when it opens the interview, so the question is usually waiting before the founder clicks.

      *Original finding:* *(Aaron's
      call, and it is the right one.)* Today the founder opens their link and waits two
      minutes watching "Reading your application…". The reviewer already triggers preparation
      when they click **Open interview**, so the work could run then and be finished long
      before the founder clicks anything.

      Shape of the fix: `POST /interviews/{id}/prepare` returns immediately with
      `status: preparing`, the founder's page polls `GET /interviews/{id}` for `ready`, and
      the page says something honest while it waits. This also makes the 504 above
      impossible, because no request is held open across model latency.

- [x] **Switch the interview to `gemini-3.5-flash-lite`.** **Set, not yet proven.** `GEMINI_MODEL=gemini-3.5-flash-lite` is live. It answers a direct request and has 500 requests a day against 20 for the full models -- but it has **not** been shown to pass the proposal schema end to end, and `gemini-2.5-flash` failed exactly that. Still to verify.

      *Original finding:* *(Aaron approved, 8 Dec.)* The
      account's own rate-limit page settles it — the numbers are used/allowed per day:

      | model | per day |
      |---|---|
      | Gemini 3.6 Flash | **22 / 20** — already over |
      | Gemini 3.8 Flash | 4 / 20 |
      | **Gemini 3.5 Flash Lite** | **74 / 500** |
      | Gemini 3.1 Flash Lite | 5 / 500 |

      The full Flash models allow **20 requests a day**; the Lite models allow **500**. One
      preparation costs 6-18 calls, so a full model gives about one interview a day and a Lite
      model gives dozens.

      Speed is the second reason. The run on 8 Dec spent **386 seconds** over 7 calls and then
      died on Google's own timeout: `ProviderError: Google live strategy failed (ServerError;
      HTTP 504) -- the model request timed out before a complete response was received`, against
      the 180s in `config/runtimes/google_vertex.yaml`.

      Switch with `kubectl set env deploy/interview-service -n accelerator
      GEMINI_MODEL=gemini-3.5-flash-lite` -- no rebuild. **Then verify it passes the proposal
      schema**, which is the thing that matters: `gemini-2.5-flash` failed it with `Unresolved
      local reference: new:cond_1` after three repair rounds. Lite being cheap is no use if it
      cannot produce a valid proposal.

      Correction worth keeping: I told Aaron the Lite models "do not exist on this API". They
      do -- a broken test loop of mine returned 404 for every model including ones that were
      working. A single literal request confirms `gemini-3.5-flash-lite` returns 200.

- [x] **A failed preparation leaves the founder's page stuck.** **Fixed and deployed 8 Dec.** Gone as a consequence of polling: each poll re-reads the interview, so there is no stale revision to replay.

      *Original finding:* After the 504 above, retrying
      showed *"The interview state conflicts with this request. Read the saved interview before
      continuing."* That is the API's optimistic-concurrency check doing its job: the page sent
      the revision it last saw, while the failed attempt had advanced the session to 28.

      The page should re-read `GET /interviews/{id}` and retry from the current revision rather
      than replaying a stale one. Worth fixing with the async work above, since both are about
      the page tracking a long-running job properly.

- [x] **The reviewer login is a browser pop-up, not a login page.** **Fixed and deployed 8 Dec.** A real sign-in page that says 'That password is not right', with a Sign out button. Verified against the deployment: /apply open, queue 401 signed out, 401 wrong password, 204 right, 200 signed in, 401 after sign-out.

      *Original finding:* *(Aaron wants a real
      page.)* HTTP basic auth is what nginx can enforce without an application change, which
      is why it went in first, but it looks unfinished and cannot say anything useful — no
      product name, no "wrong password", no way to log out. A real form means the API owns
      sessions rather than nginx owning a password file.

- [ ] **Live interviews are limited by Gemini's free daily quota.** **Not a bug -- a constraint, and a decision.** Unchanged.

      *Original finding:* Measured: one preparation
      spends 8-18 model calls and 105,000-285,000 tokens. The free tier runs out after a
      handful. 3.5-flash is the only model that both works and passes the proposal schema —
      2.5-flash fails it with `Unresolved local reference`, and the *-flash-lite names do not
      exist on this API. Paid would be roughly $3-4 per interview, and the $288 of trial
      credit **does not cover Gemini**: a key in `ac215-aaron` returns
      `402 prepayment credits are depleted`.

      So: do not burn quota testing on showcase day, and keep `INTERVIEW_MODE=demo` one
      command away as the fallback.

## Found on 8 Dec, not yet done

- [ ] **`api-service` returns 500 on its first request after an idle spell.**
      `GET /applications` — the reviewer queue — failed once and then succeeded
      three times running. The logs say `psycopg.OperationalError: consuming
      input failed: server closed the connection unexpectedly`: the connection
      pool keeps connections the far end has already dropped, and hands out a
      dead one before noticing. At the booth this is the first visitor to open
      the reviewer screen after a quiet patch.

      **The fix is written and tested** — `pool_pre_ping` and `pool_recycle` in
      `src/api-service/store.py`, three tests in
      `src/api-service/tests/test_store.py`, 106 passing. It is **not
      deployed**, and deploying it is more awkward than it sounds: it needs an
      `api-service` image rebuild, and there is no Cloud Build config for that
      image because CI deliberately builds it around a *placeholder* model.
      A real build has to pull the W&B artifact, which needs either Docker
      running locally or a new `cloudbuild.yaml` that can reach W&B.

      Do this before the showcase. It is a one-line behaviour change hiding
      behind a build-path problem.

- [ ] **Rotate the Gemini API key** after the showcase — it was pasted into a
      session transcript. Free tier, so nothing is billable, but rotate it
      anyway. Also still outstanding: the reviewer password and the W&B key.

- [ ] **Decide the booth story for live mode.** It works, and one preparation
      cost 18 model calls and 284,581 tokens before hitting the free tier's
      per-minute limit. The call budget is now trimmed (see
      `config/runtimes/google_vertex.yaml`), but a 429 in front of a teaching
      fellow is worse than demo mode. Suggested: run live, keep demo mode one
      environment variable away, and record a real live interview for the video
      so the 50% deliverable cannot be broken by someone else's rate limiter.
