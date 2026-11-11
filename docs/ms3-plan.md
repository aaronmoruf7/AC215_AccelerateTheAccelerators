# Milestone 3 — plan

**Integration and Deployment. Due Thursday 12 November, 10:00 PM ET.** Graded off the
`milestone3` branch; one commit hash goes to Canvas.

MS3 is also presented: **15 minutes with slides** at our TF meeting, followed by Q&A of the team
*and of individuals*. Every member must be able to answer on any part — "I didn't do that part" is
explicitly not accepted.

---

## What MS3 is for

Five milestones, one arc:

- **MS1** — the idea. The problem, the data, the approach, mockups. Nothing runs.
- **MS2** — the parts exist. Containers, a data pipeline, a baseline model, a RAG service. All of it
  runs on our own machines.
- **MS3** — **it runs somewhere that is not our machine, and it has a door.**
- **MS4** — a human can use it. A frontend, CI, tests.
- **MS5** — it survives other people using it. Kubernetes, deploy-on-merge, automated retraining, a
  public URL.

MS3 is the hinge. Right now, running our system means someone starts a VM, SSHs in, and types
`docker compose up`. A founder applying at 11pm cannot do that, and neither can a reviewer opening
the queue on Monday morning. After MS3 there is an address that answers.

## The product this serves

Two stakeholders. The flow is specified in `docs/user-flows.md`; the short version:

**A founder** fills in the application in our app, submits it, and is scored immediately. If a
reviewer picks them, they are invited to an interview that asks one question at a time, drawn from
what their application left unresolved, and ends after 12 questions or 20 minutes.

**A reviewer** opens a queue ranked by score, sees the top X — X set from the cohort capacity —
picks who to interview, reads back what each interview produced, and decides. Our app records the
decision; it does not make it.

Every step below says which part of that flow it serves. Where a step serves none of it directly,
it says so.

## Original gap assessment

This table records the planning baseline before the November implementation. It is
not a current execution report; the dated checkpoint below and linked evidence
record subsequent work.

| MS3 requires | planning baseline |
|---|---|
| Experiment tracking + ≥1 **Vertex AI** training run, logged and reproducible | training runs locally in a container; no tracking at all |
| Deployment on **Cloud Run or Cloud Functions**, reachable by staff | nothing deployed |
| ≥1 automated **Vertex AI pipeline** | `docker-compose` with `depends_on` — not a pipeline |
| **Monitoring** — Cloud Logging at minimum, documented | stdout only, lost when the container stops |
| **A working API**, documented and tested | `src/api-service/` holds no code |

The bar is **"at least one"** nearly everywhere — one training run, one pipeline, one documented and
tested endpoint, logging "at minimum". This is five thin slices, each proved once with a screenshot.
It is not five systems.

---

# The 23 steps

Read this part. The rest of the file is reference — go to a step's section when you start it.

**Planning status as of Mon 9 Nov, with steps 11b and 16 updated by the completion checkpoint below.** ✅ done · 🟡 done locally, needs the cloud · blank not started. Only Yicheng’s backend/RAG scope is marked complete here; teammate-owned deployment/training status and shared handoff tasks require their own evidence.
Steps 1–7, 10, 11, 17, 18 and 19 are done and pushed. Steps 8 and 9 are written and ready to run
but need a live `gcloud` token. Step 13 onward is Aaron Mc's and needs the same.

| # | step | owner |
|---|---|---|
| 1 | Create the `milestone3` branch | Aaron M  ✅ |
| 2 | **Fix the application schema** — blocks step 10, so it goes first | Aaron M  ✅ |
| 3 | Add experiment tracking to `train.py` | Aaron M  ✅ |
| 4 | Run the baseline | Aaron M  ✅ |
| 5 | Run it regularized | Aaron M  ✅ |
| 6 | **Run it without `fins_profit_m1`** — decides a product question | Aaron M  ✅ |
| 7 | Choose the model to ship | Aaron M  ✅ |
| 8 | Submit one training run on Vertex AI — *written, needs a gcloud token* | Aaron M  🟡 |
| 9 | Build the pipeline — *written and compiled; submitting needs a token* | Aaron M  🟡 |
| 10 | **Write the application API** — `POST /applications`, `GET /applications` | Aaron M  ✅ |
| 11 | Test the application API | Aaron M  ✅ |
| 11b | **Expose the interview as endpoints** — open, answer, report | Yicheng ✅ backend integration verified |
| 12 | Build and push the image | Aaron Mc  ✅ |
| 13 | **Deploy to Cloud Run** | Aaron Mc  ✅ |
| 14 | **Verify from outside with `curl`** | Aaron Mc  ✅ |
| 15 | Add logging — *the code logs already; needs verifying in Cloud Logging* | Aaron Mc  🟡 |
| 16 | Close the RAG feedback from MS2 | Yicheng ✅ tracked evidence and labelled checks |
| 17 | Add `uv.lock` files to the pipeline images | Aaron M  ✅ |
| 18 | Clean up the repo structure | Aaron M  ✅ |
| 19 | Rewrite the README | Aaron M  ✅ |
| 20 | Collect the evidence | all  |
| 21 | **Build the presentation** | all  |
| 22 | Walk each other through it | all  |
| 23 | Submit the commit hash | all  |

**Yicheng MS3 backend/RAG completion checkpoint:** the application API now
connects reservation, preparation, start, answer, retry, finish and read-only
reports. The source is published on `yicheng/ms3-integration` in
[PR15](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/pull/15).
The latest offline suites pass **88 API tests and 800 interview-component tests**.
An isolated `ac215-dev` Docker run passed the real HTTP lifecycle with PostgreSQL
17.6/pgvector 0.8.0, exact answer provenance, idempotency and revision conflicts.
Restarting both application services preserved the application, saved state,
report, revision and call count. This used scripted interview reasoning and one
synthetic unknown answer followed by explicit Finish.

Step 16 now includes PostgreSQL parity for the unchanged ten development queries:
all **50 top-five chunk IDs and their order** matched SQLite, with score differences
approximately `1e-6` or less. Source Hit@1/3/5 is **0.90/0.90/1.00**, MRR@5 **0.925**.
These project-authored source labels are not a held-out human passage-quality
benchmark. See the [RAG evidence](../src/interview-service/docs/ms3-rag-evaluation.md)
and [container/cloud record](../src/interview-service/docs/ms3-cloud-verification.md).

With the scoped backend invocation grant in place, the private Cloud Run
application-to-interview lifecycle passed **all nine checks**. Redeploying both
services to new revisions preserved the application, saved state, report, revision
and call count: **all five GET-only persistence checks passed**. The earlier failed
reservation also recovered with its original application/link at revision zero
and zero model calls. Private access remained enforced, and the existing public
API was unchanged. This cloud verification used **scripted reasoning with real
frozen RAG**, not paid Gemini inference.

A separate **two-answer direct live Gemini engine walkthrough completed**, with
both answers assessed and judgment warnings retained. It was not a Gemini run
through the application API or Cloud Run. The
[cloud/live record](../src/interview-service/docs/ms3-cloud-verification.md)
separates these results, preserves earlier failures and documents their limits.

Steps **11b and 16 are complete for Yicheng’s MS3 backend/RAG scope**. Team review
and merge into `milestone3`, confirmation of the intended staff caller’s private
API access, the presentation/walkthrough and course submission remain separate.
This does not declare teammate-owned training, pipeline or whole-milestone
requirements complete, nor establish general judgment quality.

**The critical path is 10 → 12 → 13 → 14.** Until the service answers a `curl`, three of the five
objectives have nowhere to live. If that is not done by **Tuesday night**, say so early.

Steps 3–9 block nothing in that path, so training and the API proceed in parallel.

**Quiz 5 is Thursday 12 November, the same day MS3 is due. Wednesday night is the real deadline —
so as of Monday 9 November there are three working days: Mon 9, Tue 10, Wed 11.**

---

# Reference — each step, and why

## 1. Create the `milestone3` branch

```bash
git checkout milestone2 && git pull
git checkout -b milestone3 && git push -u origin milestone3
```

Nobody commits to `milestone3` directly. Work on `yourname/what-youre-doing` and open a PR into it,
same rule as `milestone2`.

**Why.** It is the branch that gets graded and it does not exist yet. Everything below lands on it.

**Serves the flow:** nothing directly. Housekeeping.

## 2. Fix the application schema

Write down the exact fields an application has, once, before any code reads or writes them.

- The **six free-text questions** in `docs/user-flows.md`
- The **structured fields**, taken from the model's top-importance features, with wording from the
  GALI workbook's Data Dictionary sheet
- **Not** founder country of birth, founder residence, founder second-job country, founder 2 age, or
  demographic group — a founder cannot change these and should not be ranked on them
- **`fins_profit_m1` stays undecided** until step 6. Treat it as optional in the schema.

**Why.** The API, the database and the model all have to agree on what an application is. Deciding
this once is cheaper than reconciling three versions of it on Wednesday.

**Serves the flow:** founder step 1, "fills in the application." This *is* the application.

## 3. Add experiment tracking to `train.py`

Log to Weights & Biases: the hyperparameters already in `fit()`, train AUC, test AUC, `n_features`,
the top-feature importances, and the decay curve.

Notes: one open run at a time — logging follows whichever run is open and never replays earlier
events into a run opened later. Use `log` for curves and `summary` for the numbers that belong in
the comparison table. The API key is a secret: not in the compose file, not in git.

**Why.** Today, "which data and which settings produced 0.679?" is answered by a file someone
remembered to copy into `docs/evidence/`. Steps 4–6 produce three models. Three AUCs with no record
of which is which is not a result.

**Serves the flow:** reviewer step 2, "ranked by score." The score comes from a model, and we have to
be able to say which one.

## 4. Run the baseline

Reproduce the current 0.880 train / 0.679 test as run 1, now recorded.

**Why.** Steps 5 and 6 are changes. A change needs something to be measured against.

**Serves the flow:** as step 3.

## 5. Run it regularized

`l2_regularization` is already 1.0 with early stopping on a 15% validation split. Tune harder and
report what the train–test gap does.

**Why.** The TF asked for this. A model scoring 0.880 on data it has seen and 0.679 on data it has
not is memorising; the gap is the honest measure of how much we actually know.

**Serves the flow:** reviewer step 2. A reviewer trusting a ranked list deserves a model that
generalises, not one that recognises.

## 6. Run it without `fins_profit_m1`

Drop the feature and report how much AUC remains.

**Why.** It carries roughly 7× the importance of the next feature and is partly circular — being
profitable is part of what the label measures. A model that mostly says *ventures that already make
money tend to survive* is true and close to useless to an accelerator, whose job is finding the ones
that will.

**This step decides a product question.** If the AUC barely moves, the field comes off the
application form. If it moves a lot, our form's most important question is also its most circular
one, and we say that out loud rather than hoping nobody asks.

**Serves the flow:** founder step 1 and reviewer step 2 at once. It decides what we ask for, and
what the rank means.

## 7. Choose the model to ship

Pick one of the three runs, name it, and record why. Screenshot the comparison across all three.

**Why.** The deployed service loads exactly one model. Which one is a decision with a reason, not
whichever file was most recently written.

**Serves the flow:** reviewer step 2.

## 8. Submit one training run on Vertex AI

One run is explicitly sufficient. Choose a route and record why:

- **Package** — upload the training code; Vertex installs dependencies and runs it. If we go this
  way: installing dependencies does not bring our own modules, so any team module the training
  imports has to be inside the submitted package.
- **Custom container** — we ship the image. We already build containers, so this reuses what exists.

Confirm the run appears in the tracker, from Vertex, and screenshot it.

**Why.** Training currently needs one of our laptops awake. Retraining is going to be a routine
event — new data each year, and MS5 requires it to be automatic — so it has to run somewhere that is
not a person's machine.

**Serves the flow:** nothing directly today. It is what makes the ranking maintainable rather than a
one-time artifact.

## 9. Build the pipeline

A KFP pipeline: preprocess → train → evaluate. Compile to YAML, then submit.

Wire it by **connections, not order**. Each step reads the previous step's `.output`, and that
reference is simultaneously the data handoff and the dependency. Nothing runs until it is submitted.

**Why.** `docker-compose` with `depends_on` only sequences steps while a person is sitting at a
machine. A pipeline is the same sequence, described once, that runs on its own.

**Serves the flow:** nothing directly. It is the retraining path the product needs by MS5.

## 10. Write the API service

`src/api-service/` — `pyproject.toml` managed with `uv`, a `Dockerfile`, and the FastAPI app.

Two endpoints:

**`POST /applications`** — the one that matters. Accepts an application, loads the chosen model,
scores it, stores the record, returns the record with its score out of 100.

**`GET /applications?limit=X`** — the reviewer's queue, ranked by score descending.

Two decisions to make while writing it, not after:

- **Where the model file comes from** — baked into the image at build time, or read from the bucket
  at startup. Baking it in is simpler and fine for MS3. Say which, because *"what configuration
  controls the deployment"* is an oral question.
- **Where applications are stored** — Postgres already exists for the interview service's pgvector.
  Reuse it. Do not add a second store this week.

Use Pydantic models for request and response. That is not polish: it is what makes FastAPI generate
the OpenAPI documentation that satisfies the "API should be documented" requirement.

**Why.** The frontend cannot read the database and the model lives in another container. The API is
the door between them, and `POST /applications` is the only place in the system where the model is
actually exposed to anyone.

**Serves the flow:** founder step 2, "submits — the model scores it immediately," and reviewer step
2, "opens the queue." These two endpoints *are* those two steps.

## 11. Test the API

At minimum, one test on `POST /applications`: the response carries a score, the score is in range,
and a missing required field is rejected.

Use a **stand-in model**, not the real one, so the test is fast and depends on nothing outside the
repo. Assert the response's *shape*, never its quality — a stand-in with random weights establishes
nothing about answer quality.

Be able to say out loud what the test verifies. MS3 asks: *"Pick one endpoint — how is this endpoint
tested?"*

**Why.** An endpoint that has never been tested is an endpoint we are guessing about. And the fast
test has to stay fast and self-contained, or it stops being run.

**Serves the flow:** founder step 2. If submitting silently fails, the founder's application is gone
and nobody finds out.

## 12. Build and push the image

Build locally, confirm the container answers on its published port, tag for **Artifact Registry** in
`ac215-aaron`, push.

**Why.** Cloud Run runs an image from a registry. This is the handoff.

**Serves the flow:** nothing directly.

## 13. Deploy to Cloud Run

- Deploy the image as a Cloud Run **service**
- **Identity:** attach a service account with only what the service needs — read the model from the
  bucket, reach Postgres. Not the project default.
- **Access:** must be reachable by the teaching staff. Public is simplest; if that is a concern, the
  requirements page says to discuss authentication options with the TF.
- Record the exact deploy command and every setting changed from default — region, memory,
  concurrency, minimum instances, environment variables.

**Why.** This is the hinge of the whole milestone. It is also what the requirements mean by
"document the deployment configuration and how to redeploy" — that record is the deliverable, not a
by-product.

**Serves the flow:** every step. Until this exists, no founder and no reviewer can reach anything.

## 14. Verify from outside

`curl` the deployed URL from a machine outside the VPC and keep the output.

**Why.** "It works" and "it works from somewhere that is not our network" are different claims, and
only the second one is what the TF will do.

**Serves the flow:** every step.

## 15. Add logging

Use Python's `logging` to stdout. On Cloud Run, stdout reaches **Cloud Logging** automatically — no
client library needed.

Log one line per request: which endpoint, the outcome, how long it took, and the score produced.
**Log no application content** — the free-text answers are a founder's own words.

Then write down what is monitored and the exact path to the logs in the console.

**Why.** MS3's oral question is *"what would you check first if your API, deployed service, model or
pipeline stopped working?"* Without this there is nowhere to check. Today, container output
disappears when the container stops.

**Serves the flow:** every step, after the fact. When a founder says the interview froze, this is how
we find out what actually happened.

## 16. Close the RAG feedback from MS2

**Original task:** commit a real query with its retrieved context and check retrieval
against a few labelled questions. Generated `rag.json` was ignored, so the evidence
needed a tracked, reviewable form.

**Implemented:** [the tracked query/context report](../src/interview-service/docs/ms3-rag-evaluation.md)
shows the actual query, every returned chunk ID/rank, short source excerpts,
URLs and content digests. Ten frozen project-authored labelled cases provide
source Hit@k/MRR, with misses retained. Full passage results remain local generated
artifacts rather than redistributed source documents. The
[container/cloud record](../src/interview-service/docs/ms3-cloud-verification.md)
adds real PostgreSQL parity for all 50 top-five chunk IDs/order. These development
checks do not claim independent held-out human passage labels.

**Why.** The TF asked for both. The labelled check doubles as an integration test for the interview
service.

**Serves the flow:** founder step 4, "does the interview." Retrieval supplies scoped
public context to the reasoning/controller, which selects questions. The labelled
checks evaluate retrieval; they do not by themselves establish question-selection
or applicant-assessment quality.

## 17. Add `uv.lock` files to the pipeline images

**Why.** The TF asked. A lockfile is the difference between "these dependencies" and "these exact
dependencies", which is what makes a training run reproducible — and reproducibility is objective 1's
word, not ours.

**Serves the flow:** nothing directly.

## 18. Clean up the repo structure

Delete `src/mcp-service/`. Fix `docs/pipeline.md`'s Quick Start, which starts `postgres` and
`chromadb` — neither is in `docker-compose.yml`. Keep `src/api-service/`, `src/ml-workflow/` and
`src/frontend-app/`.

`src/model-deploy/` and `src/deployment/` were kept on the assumption they would be filled this
week. They were not: deployment turned out to live in `scripts/deploy-api.sh` and the model is
baked into the API image, so neither folder has a job. Both are deleted. The TF's words were
"remove the empty folders", and keeping one on the promise of future content is how the deduction
happens twice.

**Why.** This is the MS2 deduction, −0.25 for structure and setup docs, and it is the only part of
the feedback that cost points.

**Serves the flow:** nothing directly.

## 19. Rewrite the README

Four sections, named on the requirements page, plus one more that is required outright:

- **How to reproduce a training run** — tracker setup and the Vertex AI job configuration
- **How to deploy the service** — the Cloud Run configuration and the exact commands
- **How to run the ML pipeline** — compile and submit
- **How to reach the API** — the endpoints and an example call
- **What changed since MS2, highlighted** — easiest as a short section at the top listing the five
  new things

**Why.** It is an MS3 deliverable and it is also the MS2 deduction. Written once, counts twice. The
main README is still the course template.

**Serves the flow:** nothing directly. It is how a TF, or a new teammate, finds any of this.

## 20. Collect the evidence

Into `docs/evidence/`. Two are named on the requirements page and both are required:

- **A training run in the tracker**
- **The deployed service answering a request** — the `curl` call and its response

Plus: the three-run comparison, the pipeline graph, and the Cloud Logging view showing a logged
request.

**Why.** The requirements call this "evidence of a running system". A claim without a screenshot is
a claim.

**Serves the flow:** nothing directly.

## 21. Build the presentation

15 minutes with slides: what we built, why, and what is next. Be ready to open specific files in the
repo when asked.

**Why.** It is how the milestone is evaluated, and it is the one deliverable that lives nowhere in
the repo, so it is the one that gets forgotten.

**Serves the flow:** the presentation should walk the flow. That is what the TF asked for last time —
be exact about the flow rather than high-level.

## 22. Walk each other through it

One hour, the three of us, each explaining what they built to the other two.

**Why.** The oral check is of individuals, on any part of the project, and *"I didn't do that part"*
is not accepted. Three people who each know a third of the system will each lose the same marks.

## 23. Submit

Merge everything into `milestone3`. Confirm the repo is private and `@ac215harvard` is a
collaborator. Submit the full commit hash on Canvas **by 10:00 PM ET on 12 November**. One team
member submits for everyone.

---

# The split

| steps | owner | why them |
|---|---|---|
| 1–11, 17, 18, 19 | **Aaron Moruf** | the application and ranking half. Owns `data-processor`, `model-training`, compose and the docs — and the API in step 10 is what exposes his own model. |
| 11b, 16 | **Yicheng He** | the interview half. Owns `interview-service`; exposing it as endpoints is his own code, and the RAG items are his half of the MS2 feedback. |
| 12, 13, 14, 15 | **Aaron McDonald** | the infrastructure both halves sit on — Artifact Registry, Cloud Run, the service account, logging. One continuous piece of work, and he already holds broad project permissions. |
| 20, 21, 22, 23 | all three | evidence comes from whoever produced it; the presentation and the walkthrough are shared. |

**Two API surfaces, not one.** The application side (`POST /applications`,
`GET /applications?limit=X`) is new code and exposes the ranking model. The interview side (open an
interview, answer a question, read the report) largely exists in `interview-service` and needs
exposing. MS3 requires at least one endpoint documented and tested; the flow needs both.

**Sequencing.** Step 2 fixes the schema and goes first, because step 10 reads it. Steps 3–9 block
nothing on the deployment path, so the training work and the API proceed in parallel. Step 12 needs
step 10 finished, and steps 13–15 follow it — so the deployment work starts only once the image
exists. The critical path is **10 → 12 → 13 → 14**: until the service answers a `curl`, three of the
five objectives have nowhere to live.

---

# Risks

1. **Quiz 5 is Thursday 12 November, the same day MS3 is due.** Treat Wednesday night as the real
   deadline.
2. **Deployment is a single point of failure.** Three of the five objectives die with it. Start it
   early — a first Cloud Run deploy reliably turns up an IAM surprise.
3. **The presentation is not in the repo.** Easiest deliverable to forget entirely.
4. **IAM is too broad.** One member holds `roles/editor` and the VM uses the project default service
   account. A purpose-built service account for the Cloud Run service is the minimum fix, and it is
   also a good answer to an oral question.
5. **The GCP trial runs out in early December**, during MS5. Vertex AI jobs and a Cloud Run service
   both draw on it. Stop the VM when it is not in use.
6. **The credentials fix in PR #11 has never run on the VM.** Worth one run before we rely on it.
