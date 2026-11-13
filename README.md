# Accelerate the Accelerators

**Ranking accelerator applications on outcomes, so reviewers know who to read first — and
interviewing the ones worth an interview.**

An accelerator receives far more applications than anyone can read carefully. 1,284 in a round is
normal, and they are read in the order they arrived. Attention runs out before the pile does.

This project does two things about that:

1. **Ranks applications** by a model trained on what actually happened to 9,567 ventures that
   applied to real accelerators between 2013 and 2019. The rank is a reading order — it says where
   a reviewer's attention is worth spending. It is not an admission decision and it gates nothing.
2. **Interviews the ones a reviewer picks**, with an LLM that chooses each question from what that
   application left unresolved, and hands back the founder's own words as evidence against a
   rubric.

Both halves and the flow between them are specified in [`docs/user-flows.md`](docs/user-flows.md).

**AC215 / APCOMP 215, Harvard SEAS, Fall 2026.** Aaron Moruf, Yicheng He, Aaron McDonald.

---

## What changed since Milestone 2

| | |
|---|---|
| **A working API** | `src/api-service/` — application scoring/queue plus durable interview lifecycle and saved reports. 88 offline API tests with both components installed; the interview component passes 800 tests. The ranking model is exposed here. |
| **Interview integration** | [HTTP contract and demo](src/interview-service/docs/ms3-interview-integration.md): preserve the six written answers, reserve once, prepare/start/answer explicitly, and recover saved work after response loss. |
| **RAG evidence** | [Real MiniLM retrieval and labelled evaluation](src/interview-service/docs/ms3-rag-evaluation.md): ten development queries with actual passages/provenance. PostgreSQL matched all 50 top-five chunk IDs/order from SQLite; source Hit@5 1.00 and MRR@5 0.925 remain development metrics. |
| **Container verification** | [Actual VM evidence](src/interview-service/docs/ms3-cloud-verification.md): real HTTP application-to-interview flow, PostgreSQL 17.6/pgvector 0.8.0 and unchanged application/state/report after service restart. Scripted reasoning; no Gemini quality claim. |
| **Private cloud verification** | The authenticated Cloud Run application-to-interview lifecycle passed all nine checks. After both services were redeployed to new revisions, all five GET-only persistence checks passed. Scripted reasoning with real frozen RAG; private access and the existing public API were preserved. |
| **The application schema** | [`docs/application-schema.md`](docs/application-schema.md) — 20 structured fields and six free-text questions, every name and option taken from the model's own columns and the GALI data dictionary. |
| **Experiment tracking** | `train.py` logs to Weights & Biases, and now **saves the model** — it previously wrote only `metrics.json`, so there was no artifact to serve. |
| **Six training variants** | An ablation, each adding one decision to the last. [`docs/model-findings.md`](docs/model-findings.md) says what each decision cost. |
| **Vertex AI training** | `src/model-training/submit_vertex.py` — the same container, run on Google's machines instead of a laptop. |
| **A Vertex AI pipeline** | `src/ml-workflow/pipeline.py` — process → train → evaluate, with a test-AUC threshold result; deployment enforcement is not wired in. |
| **Deployed on Cloud Run** | The API is public at https://api-service-117015234674.us-east1.run.app, with applications stored in Cloud SQL so they survive a restart. One script deploys and redeploys it: `scripts/deploy-api.sh`. See [How the service is deployed](#how-the-service-is-deployed). |
| **Structured logging** | One line per request to stdout, which Cloud Run collects into Cloud Logging with no client library. |
| **Lockfiles** | `uv.lock` for all six services. `.gitignore` had been silently ignoring them. |
| **Removed** | `src/mcp-service/`, `src/model-deploy/` and `src/deployment/` — all three held only a template README. Deployment lives in `scripts/deploy-api.sh`, and the model is baked into the API image, so none of them had a job. |

**Yicheng’s MS3 backend/RAG scope — steps 11b and 16 — is implemented and verified.**
The integration source was merged into `milestone3` through
[PR15](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/pull/15).
The private cloud test used scripted interview reasoning with real RAG. A separate
two-answer direct Gemini engine walkthrough also completed, with retained judgment
warnings; it was not Gemini running through Cloud Run. See the
[current cloud and live verification record](src/interview-service/docs/ms3-cloud-verification.md).

The public API is accessible without a Google account; direct use of the separate
private preview requires an authorized caller. Presentation and course-submission
confirmation remain separate handoff work. This scoped completion does not declare the whole team’s
milestone complete or establish general interview/retrieval judgment quality.

**Five findings worth reading before anything else**, all in
[`docs/model-findings.md`](docs/model-findings.md):

- **The label was rebuilt, and it is the most consequential thing in the repo.** It used to read
  `grew AND sustained`, where "grew" meant revenue at least *doubled*. A multiple is the problem:
  doubling $1,200 is easy and doubling $320,000 is not, so the label quietly rewarded being small —
  the positive rate ran 50.3% at $1–1k of revenue down to 34.7% above $200k. The served model
  inherited it exactly, and `scripts/score-examples.py` showed a $1,200 hand-weaving business
  scoring **70** against a $320k clinic-software venture with 41 paying customers scoring **49**.
  The ranking was inverted at the top, which is the only part of a queue a reviewer reads.
- **It now asks for a real bar on any one of three things, set inside the venture's own region.**
  Outside capital raised, or revenue *gained in dollars*, each in the top quarter of its region — or
  three new full-time jobs. A Nairobi venture needs to raise **$24k**; a US venture needs
  **$200k**. The change moved test AUC **0.695 → 0.714**, lift at the top of the queue
  **1.56× → 1.90×**, the gap by legal status **6.1 → 1.5 points**, the spread across five countries
  **32.9 → 9.6 points**, and the worked examples now rank the $320k venture first.
  ⚠️ It is a trade: the slope by revenue reversed *and steepened*, so the label now favours larger
  ventures more than it used to favour small ones.
- **Two outright bugs were found in the old label before it was replaced.** A nonprofit answering
  "profit is not applicable to us" cleared the profitability test by construction — a 12-point
  advantage that was entirely the waiver, since those ventures *grew less*. And 566 rows answering
  "Unsure" on margin were scored as **failures**, 298 of which had grown. Missing evidence is not
  evidence; those rows are dropped.
- **A reviewer reading our top 20% finds 1.9× more good ventures** than reading in arbitrary order —
  63.9% against a 33.7% base rate. AUC asks how often a random good venture outranks a random bad
  one, which is not how anyone uses a queue, so `train.py` reports **precision@k** at 5/10/20/30%
  alongside it. Note that raw precision *fell* with the new label while lift rose sharply: precision
  tracks the base rate, so lift is the comparison that survives a change of label.
- **Excluding all 19 protected founder characteristics** — gender, age, country of birth, country of
  residence, previous job countries — costs **0.003** test AUC, and the `fair` variant has the
  *highest lift of any variant* at 1.95×. Fairness is free on the measure that matches use.
  Regularizing separately takes the train/test gap from **0.177 to 0.119** without moving test AUC.

**The shipped model is no longer the most accurate one, on purpose.** `baseline` scores 0.742 and
`form` scores 0.714. `form` trains on only the 25 fields the application form asks, and the others
expect 160–180 columns — so serving one of them would mean scoring every live request with 135+
values missing. The 0.028 buys a model whose inputs exist in production.

---

## Quick start

Prerequisites: Docker with Compose v2, and `gcloud` if you want the pipeline to fetch real data.

The application image build also needs a trusted trained `form` model in its build context; `src/api-service/build.sh` stages it from `data/models/form`. Runtime training dependencies do not supply files for an earlier Docker build. The isolated frozen-corpus verification additionally needs the external manifest/snapshot bundle and embedding weights described in the [API runbook](src/api-service/README.md#isolated-http-postgresql-and-frozen-rag-verification). These generated assets are intentionally absent from Git.

```bash
docker compose up --build
```

That runs everything. Three batch stages in order, then two long-running services:

| | what it does | where it ends up |
|---|---|---|
| `data-collector` | fetches the GALI release from the bucket | `data/raw/` |
| `data-processor` | labels it, selects features, splits by year | `data/processed/` |
| `model-training` | trains the ranker, writes the model and its metrics | `data/models/` |
| `api-service` | serves the model — **http://localhost:9000** | |
| `interview-service` + `db` | the interview half and its Postgres | |

Check it is up:

```bash
curl localhost:9000/health
open http://localhost:9000/docs          # interactive API documentation
```

`./data` is gitignored. Nothing the pipeline writes is ever committed.

**On a laptop**, `data-collector` needs one extra step, because a laptop has no metadata server to
ask for credentials:

```bash
gcloud auth application-default login     # note: NOT just `gcloud auth login`
cp docker-compose.override.yml.example docker-compose.override.yml
```

Compose picks the override up automatically and `.gitignore` keeps it out of the repo. The two
`gcloud` commands are different things and only the second writes the file containers read — see
[`docs/pipeline.md`](docs/pipeline.md).

---

## Reproducing this without access to our project

Worth stating plainly, because most of this repo cannot be run by someone outside the team and it
should not look as though it can.

The GALI External Data Release is **licensed research data**. It is not in git, and the bucket it
lives in is private, so access is granted per Google account. Everything that starts from the raw
file therefore needs a grant first.

| | needs access to `ac215-aaron`? | |
|---|---|---|
| **The deployed API** | **No** | Public. `curl` it, or open `/docs` — see [How to reach the API](#how-to-reach-the-api) |
| **The evidence of every run** | **No** | [`docs/evidence/`](docs/evidence/) — the Vertex pipeline run, the W&B runs, the Cloud Run deploy, the logs, the end-to-end request |
| **The committed pipeline** | **No** | `cd src/ml-workflow && python pipeline.py` compiles `pipeline.yaml` offline, with no credentials |
| **The tests** | **No** | `uv run pytest` in `src/api-service` (84 pass, 2 skip) and `src/interview-service` (796 pass, 4 skip) |
| Fetching the data, training, building the API image | **Yes** | needs `objectViewer` on `gs://ac215-accelerator-data` |

So a reviewer can exercise the running system, read the proof of every run, compile the pipeline and
run the tests without us granting anything. **For the training half, ask us for bucket access** —
`data-collector` exits with a message telling you which of the two is missing, a login or a grant.

### The data is pinned by hash

`gali.dvc` at the repo root records the md5 and size of the exact file every run in this repo
trained on, with `gs://ac215-accelerator-data/dvc-store` as the DVC remote. A commit hash therefore
identifies the data as well as the code. With bucket access:

```bash
uv tool install "dvc[gs]"
dvc pull                                  # -> data/raw/GALI_External_DataRelease_2020.xlsx
```

That is the alternative to letting `data-collector` fetch it, and it is the one to use when you need
the *same bytes* rather than whatever is currently in the bucket. Details, and how to repin after a
new release, are in [`src/data-collector/README.md`](src/data-collector/README.md#data-versioning-dvc).

---

## How to reproduce a training run

Locally, all six variants with the comparison table at the end:

```bash
cd src/model-training
DATA_DIR=../../data/processed OUTPUT_DIR=../../data/models python train.py --all
```

One variant: `python train.py --variant form`. The variants are `baseline`, `fair`, `tuned`,
`noprofit`, `form` and `form_noprofit`; each is described in `train.py` and measured in
[`docs/model-findings.md`](docs/model-findings.md).

**With experiment tracking.** Log in once, then run as above:

```bash
wandb login                               # writes a credential to ~/.netrc
export WANDB_PROJECT=accelerate-the-accelerators
```

Training does not depend on the tracker. With no key set it prints a note and carries on, so the
Vertex job and the pipeline work whether or not tracking is configured. `WANDB_MODE=offline`
records a run locally that `wandb sync` uploads later.

**On Vertex AI**, which is where retraining belongs — it does not need anyone's laptop awake:

```bash
./scripts/push-images.sh                  # from the repo root: build both for linux/amd64, push
cd src/model-training
python submit_vertex.py --variant form    # returns once submitted; the job outlives it
```

`scripts/push-images.sh` creates the Artifact Registry repository if it is missing and builds
`--platform linux/amd64` — Vertex runs amd64, and an image built on an Apple Silicon Mac without
that flag pulls fine and then fails to start. `submit_vertex.py` takes the **custom container**
route rather than the package route, so there is one definition of the training environment, and so
we never hit the trap where installing dependencies does not bring your own modules.

---

## How to run the ML pipeline

```bash
cd src/ml-workflow
python pipeline.py                        # compile to pipeline.yaml -- offline, no credentials
python pipeline.py --submit               # compile, then submit it
```

Three steps: `process` → `train` → `evaluate`.

**Nothing in `pipeline.py` states an order.** Each step takes the previous step's `.output` as an
input, and that reference is simultaneously the data handoff and the dependency — the compiler
works the sequence out from the wiring. `evaluate` compares test AUC against a threshold set in
advance and returns a boolean. The current pipeline has no conditional deployment step, and
`scripts/deploy-api.sh` does not consume that result. A below-threshold result does not fail the
pipeline or prevent manual deployment; enforcing the policy remains follow-up work.

Compiling is offline. Nothing runs until it is submitted.

---

## How to reach the API

Base URL is `http://localhost:9000` locally, or https://api-service-117015234674.us-east1.run.app
on Cloud Run.

| endpoint | who | what it does |
|---|---|---|
| `POST /applications` | founder | submits an application; scored immediately, stored, record returned |
| `GET /applications?limit=X` | reviewer | the queue, ranked by score. `X` is the reviewer's own cutoff |
| `GET /applications/{id}` | reviewer | one application in full, including the six written answers |
| `GET /health` | ops | is the service up, and which model is loaded |

Interactive documentation at `/docs`, OpenAPI definition at `/openapi.json`, both generated from the
Pydantic models in `src/api-service/schema.py`.

```bash
curl localhost:9000/health

curl -X POST localhost:9000/applications \
  -H 'content-type: application/json' \
  -d @docs/evidence/example-application.json

curl "localhost:9000/applications?limit=20"
```

Captured runs: locally in [`docs/evidence/api-container-run.md`](docs/evidence/api-container-run.md),
and against Cloud Run in [`docs/evidence/cloud-run-deploy.md`](docs/evidence/cloud-run-deploy.md).
The [13 November read-check](docs/evidence/ms3-read-check-20261113.md) includes a genuine Swagger
`GET /health` response screenshot and separately verified Vertex pipeline status.

---

## How the service is deployed

Cloud Run, from an image in Artifact Registry, with its data in Cloud SQL. One script does all of it:

```bash
./scripts/deploy-api.sh            # first time: creates whatever is missing, then builds, pushes, deploys
./scripts/deploy-api.sh deploy     # after a retrain: rebuild, push, redeploy
```

**Live at https://api-service-117015234674.us-east1.run.app** — try
[`/health`](https://api-service-117015234674.us-east1.run.app/health), or
[`/docs`](https://api-service-117015234674.us-east1.run.app/docs) for the interactive documentation.

| | |
|---|---|
| **Service** | Cloud Run `api-service`, region `us-east1`, project `ac215-aaron` |
| **Image** | `us-east1-docker.pkg.dev/ac215-aaron/accelerator/api-service:<UTC timestamp>`, also tagged `:latest`. Built for `linux/amd64`. |
| **Database** | Cloud SQL `accelerator-db`: Postgres 17, `db-f1-micro`, `us-east1`. Database and user `interviewer`, shared with the interview service as it is locally. Reached through the unix socket Cloud Run mounts at `/cloudsql/ac215-aaron:us-east1:accelerator-db`, so there is no public IP allow-list to maintain. |
| **Runs as** | `api-service@ac215-aaron.iam.gserviceaccount.com`, with `roles/cloudsql.client` and `secretmanager.secretAccessor` on one secret. Not the default compute account, not `roles/editor`, and nothing on the bucket: the model is inside the image. |
| **`DATABASE_URL`** | Read from Secret Manager, secret `api-database-url`. The script generated the password and put it straight there; it has never been in a file or in this repo. It is also stored alone as `accelerator-db-password`, for when the interview service is deployed. |
| **Access** | Public (`allUsers` has `roles/run.invoker`), so the teaching staff need no Google account. |
| **Changed from Cloud Run's defaults** | `--memory=1Gi`, because scikit-learn, pandas and the model sit near the 512Mi default. `--max-instances=2`, because `db-f1-micro` allows about 25 connections, shared with the interview service. Everything else is default: 1 CPU, concurrency 80, minimum instances 0. |

The deploy command the script runs:

```bash
gcloud run deploy api-service \
  --image=us-east1-docker.pkg.dev/ac215-aaron/accelerator/api-service:<tag> \
  --region=us-east1 --project=ac215-aaron \
  --service-account=api-service@ac215-aaron.iam.gserviceaccount.com \
  --add-cloudsql-instances=ac215-aaron:us-east1:accelerator-db \
  --set-secrets=DATABASE_URL=api-database-url:latest \
  --set-env-vars="INTERVIEW_SERVICE_URL=https://interview-ms3-preview-hiv6rq5i5a-ue.a.run.app,INTERVIEW_AUTH_MODE=iam,INTERVIEW_TOKEN_AUDIENCE=https://interview-ms3-preview-hiv6rq5i5a-ue.a.run.app" \
  --memory=1Gi --max-instances=2
```

**Why Cloud SQL and not the SQLite default.** Cloud Run throws containers away and starts new ones
whenever it likes. A SQLite file inside the container goes with it, and every submitted application
disappears — it would demo fine and be broken. The check that catches this is to submit an
application, restart the service, and list the queue again; it is in
[`docs/evidence/cloud-run-deploy.md`](docs/evidence/cloud-run-deploy.md).

**Redeploying after a retrain.** The model is baked into the image, so a new model means a new image
and a new revision:

```bash
cd src/model-training
DATA_DIR=$PWD/../../data/processed OUTPUT_DIR=$PWD/../../data/models uv run python train.py --variant form
cd ../..
./scripts/deploy-api.sh deploy
```

Every deploy is a new revision pinned to its own dated image, so rolling back the image rolls back the
model with it:

```bash
gcloud run revisions list --service=api-service --region=us-east1 --project=ac215-aaron
gcloud run services update-traffic api-service --to-revisions=<revision>=100 \
  --region=us-east1 --project=ac215-aaron
```

**Who can run the script.** Anyone with `roles/editor` on the project can create everything it
needs, but `roles/editor` cannot change IAM. The first time through, three grants — the service
account's two roles and public access — need a project owner. The script checks which are already
in place and prints the exact commands for whichever are not, rather than failing halfway.

**Interview proxy prerequisite.** The public API's service account also needs
`roles/run.invoker` on the existing private `interview-ms3-preview` service. This grant was made
for the recorded end-to-end run; `scripts/deploy-api.sh` neither provisions the interview backend
nor checks or grants this permission. An operator can inspect the existing binding without changing IAM:

```bash
gcloud run services get-iam-policy interview-ms3-preview \
  --region=us-east1 --project=ac215-aaron \
  --flatten='bindings[].members' \
  --filter='bindings.role:roles/run.invoker AND bindings.members:serviceAccount:api-service@ac215-aaron.iam.gserviceaccount.com' \
  --format='table(bindings.role,bindings.members)'
```

If the binding is absent, ask an authorized IAM owner to grant this service account invoker access
on that backend before testing the interview flow. A healthy ranking API alone does not verify
this downstream permission. The backend checks the API's workload identity; the public API still
has no founder/reviewer authentication or per-user data isolation. Use synthetic applications for
this prototype, not confidential founder materials.

### Running the same image locally

```bash
cd src/api-service
./build.sh                                # copies the trained model in, then builds
docker run --rm -p 8080:8080 accelerator-api:local
```

`build.sh` fails loudly if there is no trained model, rather than producing an image that starts and
then refuses every request. The model is **baked into the image**, so rolling back the image rolls
back the model with it — and `models/` stays out of git, because a model binary belongs in an
artifact store, not a source tree.

| variable | default | what it does |
|---|---|---|
| `MODEL_VARIANT` | `form` | which trained variant to serve |
| `MODEL_DIR` | `/models` | where the model bundles live |
| `DATABASE_URL` | SQLite file | Postgres in deployment |
| `LOG_LEVEL` | `INFO` | |
| `PORT` | `8080` | **Cloud Run sets this. It is not ours to choose.** |

Known trade-off: **cold start is about 20 seconds**, almost all of it importing scikit-learn and
unpickling the model. On Cloud Run that is the wait on the first request after an idle period.
Setting minimum instances to 1 removes it and starts billing idle time.

---

## Monitoring

The service logs one line per request to **stdout** — route, status, duration, and the score
produced. On Cloud Run stdout is collected by **Cloud Logging** with no client library.

**No request body is logged.** The six free-text answers are a founder's own words.

```bash
docker compose logs -f api-service        # locally
gcloud logging read 'resource.type=cloud_run_revision' --limit=50 --project=ac215-aaron
```

**If something has stopped working, check in this order:** `GET /health` first — it says whether the
service is up and whether a model is loaded, which separates a deployment problem from a model
problem. Then Cloud Logging for the failing route. Then whether the model file is in the image at
all.

---

## Repository layout

```
docker-compose.yml              one command runs everything
docs/
  user-flows.md                 the two stakeholder flows, and the endpoints they imply
  application-schema.md         what an application is: every field, type and option
  model-findings.md             what the six training variants found
  ms3-plan.md                   the 23 steps of Milestone 3, and who owns each
  pipeline.md                   how the pipeline runs, and how each environment proves identity
  environment-setup.md          how the environment was built
  evidence/                     captured runs
src/
  data-collector/               fetch the GALI release from the bucket
  data-processor/               label, select features, split by year
  model-training/               six variants, tracking, and the Vertex AI job
  ml-workflow/                  the Vertex AI pipeline
  api-service/                  the application and ranking API
  interview-service/            the interview half: RAG corpus, question selection, grading
  frontend-app/                 mockups now; the React app is Milestone 4
scripts/
  deploy-api.sh                 deploy and redeploy the API on Cloud Run
  push-images.sh                build and push the pipeline images
  score-examples.py             score worked examples through the served bundle
```

Every component has its own `README.md`, and every component that runs Python has its own
`pyproject.toml` managed with `uv` and a committed `uv.lock`. The two gaps are deliberate:

| component | Dockerfile | tests |
|---|---|---|
| `api-service` | ✅ | ✅ 84 pass, 2 skip |
| `interview-service` | ✅ | ✅ 796 pass, 4 skip |
| `data-collector` | ✅ | — (an empty `tests/` placeholder) |
| `data-processor` | ✅ | — |
| `model-training` | ✅ | — |
| `ml-workflow` | — ships no image of its own | — |
| `frontend-app` | — mock-ups only, built in MS4 | — |

`ml-workflow` has no `Dockerfile` because it is a pipeline *definition*: it runs the
`data-processor` and `model-training` images, so giving it a third image would only add something
to keep in sync. `frontend-app` holds the mock-ups the Milestone 4 app is built to.

Tests cover the two long-running services: the API — which is the Milestone 3 testing requirement —
and the interview service. The batch steps are checked by their output instead: the pipeline's
`evaluate` step records whether test AUC meets its threshold, but does not block deployment. `build_label`
in `data-processor` is the gap worth closing next, because the label definition is the one piece of
this system a silent change would not show up anywhere else.

## Configuration and secrets

All configuration comes from environment variables. `.env.example` shows the shape; the real `.env`
stays local and is never committed, and neither are service account keys.

`.gitignore` blanket-ignores `*.json` because GCP key files have unpredictable names — so if a file
you wanted is missing after `git add`, that is why. Add a `!` exception rather than deleting the
rule, and check with `git check-ignore -v <file>`.

Containers get credentials from the machine they run on, not from a key file. The committed
`docker-compose.yml` names no credential path. See [`CLAUDE.md`](CLAUDE.md) for the full rules.

## Contributing

`milestone3` is the branch that gets graded and nobody commits to it directly. Branch, then open a
pull request:

```bash
git checkout milestone3 && git pull
git checkout -b yourname/what-youre-doing
gh pr create --base milestone3
```

Never commit data, files over 10MB, or secrets of any kind.
