# Accelerate the Accelerators

**Ranking accelerator applications on outcomes, so reviewers know who to read first — and
interviewing the ones worth an interview.**

**It is live. Open http://34.23.98.253** — [`/apply`](http://34.23.98.253/apply) is the
founder's side and needs no account; [`/review`](http://34.23.98.253/review) is the reviewer's
and asks for a password. Running on Google Kubernetes Engine, deployed by merging to `main`.
How that works: [`k8s/README.md`](k8s/README.md).

**Milestone 4's design document** is still the place to understand the system:
[`docs/application-design.md`](docs/application-design.md) — screens, solution and technical
architecture, data flow, one sequence, the API contract and the code layout.

To run the whole thing on your own machine instead, one command does it — and it
needs no Google Cloud account, no credentials and no dataset:

```sh
./scripts/demo-up.sh
```

Then open **http://localhost:3000** (the app), with the application API on
**http://localhost:9000** and the interview service on **http://localhost:8000**.
For a queue worth reading, add eight synthetic applications:
`python scripts/seed-demo-applications.py`.

That starts the three long-running services against the released model, which
ships in [`demo/model/`](demo/model/README.md) precisely so a clone runs without
access to anything of ours. **Rebuilding the model from raw data is the part you
cannot run**: it begins with `data-collector`, which reads the GALI dataset from
a private bucket, because that dataset is licensed and cannot be redistributed.
With access to that bucket, `docker compose up --build` runs the full pipeline
— collect, preprocess, train — and then serves what it just trained.

How the tests run and how to run them by hand: [`docs/testing.md`](docs/testing.md). What is not tested, and why: [`docs/test-coverage-gaps.md`](docs/test-coverage-gaps.md).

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

## What Milestone 5 added

| | |
|---|---|
| **The app is deployed, publicly** | **http://34.23.98.253** — [`/apply`](http://34.23.98.253/apply) and [`/review`](http://34.23.98.253/review). Three services on Google Kubernetes Engine: `frontend-app` and `api-service` at two replicas each, `interview-service` at one. Only the front end has an address; the other two are `ClusterIP` with `EXTERNAL-IP <none>`, so nginx's proxy is the only way in. Manifests and the reasoning: [`k8s/`](k8s/). |
| **Kubernetes instead of Cloud Run** | Plain manifests, no Helm and no Terraform, because there is one environment and a reader can see exactly what is applied. Cloud SQL is reached through a `cloud-sql-proxy` sidecar on `127.0.0.1:5432` in both pods that need the database, authorized by Workload Identity rather than a key file. [`k8s/setup.sh`](k8s/setup.sh) pipes the secrets from Secret Manager into the cluster without them ever touching disk. |
| **Continuous deployment** | Merging to `main` deploys. The `deploy` job in [`ci.yml`](.github/workflows/ci.yml) runs only after lint, tests and every image build pass, authenticates to Google Cloud with **Workload Identity Federation** — no service-account key anywhere in GitHub — applies the manifests, waits on all three rollouts and then verifies `/api/health` reports `model_loaded: true`. A red deploy is a failed check, not a silently broken site. |
| **Automated retraining** | [`retrain.yml`](.github/workflows/retrain.yml) submits the Vertex pipeline on a push that touches the data processor, the training code or the pipeline itself, every Monday morning, and on request. The pipeline's own evaluate step is the gate. |
| **The model has provenance** | `src/api-service/build.sh` now pulls a named, versioned **W&B artifact** instead of copying whatever was last trained on somebody's laptop, and [`fetch_model.py`](src/api-service/fetch_model.py) refuses to build an image around a model scoring below the threshold. The running container reports which artifact it came from at `/models/form/model_source.json`. |
| **The validation threshold, written down** | [`docs/model-validation.md`](docs/model-validation.md) — test AUC ≥ 0.65, why AUC and not accuracy, why 0.65 against the 0.714 the `form` variant reaches, where it is enforced, and what is warned about but deliberately not gated. |
| **A sign-in on the reviewer side** | MS4's honest gap. The reviewer's data sits behind a sign-in page; the founder side stays open, because it has to be. It began as HTTP basic auth and became a real page on 8 December — the browser's pop-up could not name the product, could not say *that password was wrong*, and could not be signed out of. One shared team password, not accounts. |

**Still open, and visible in the repo:** the interview service runs in demo mode — its questions are
templates, and one of them says so. The route to real Gemini is written and tested, but the service's
image cannot currently be rebuilt from this repository, which is
[issue #50](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/issues/50). It is tracked, not forgotten. The
coverage gate is now 70% per component.

## What Milestone 4 added

| | |
|---|---|
| **A front end** | `src/frontend-app/` — one nginx container, two separate experiences. A founder applies and answers interview questions; a reviewer reads the ranked queue, invites, reads the interview and decides. No shared navigation: nothing on a founder's page links to a reviewer's. Plain HTML, CSS and JavaScript — no bundler, no `node_modules`, nothing to build before it runs. |
| **The design document** | [`docs/application-design.md`](docs/application-design.md) — the screens and flows with real screenshots, the solution and technical architectures, the data flow, one interview end to end as a sequence, the API contract and the code layout. Four hand-drawn SVG diagrams in [`docs/diagrams/`](docs/diagrams). |
| **One origin, one backend** | nginx serves the pages and proxies `/api/`, so the browser talks to a single address and there is no CORS configuration anywhere. Nothing reaches the interview service directly — the API service forwards to it server-side, with a Google-signed IAM token when deployed. |
| **The interview a reviewer can audit** | `GET /interviews/{id}/reviewer` returns the interpretations, concerns and information gaps, each one linked back to the exact words the founder said. A judgement can always be traced to its source. |
| **Continuous integration** | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) — ruff, a build of every Python component, and pytest with coverage on every push and pull request. The job fails under 70%. |
| **System tests** | [`.github/workflows/interviewer.yml`](.github/workflows/interviewer.yml) — Playwright against a real process *and* against the built container, plus saved state surviving a restart, so a packaging mistake cannot pass. |
| **Tests for the label** | `src/data-processor/tests/` — 25 tests (24 passing, 1 expected-to-fail on purpose — see known issues), including the regression a reviewer asked for by name: revenue is measured in dollars gained, not multiples. |
| **Test documentation** | [`docs/testing.md`](docs/testing.md) — which tools, what each workflow does, how to run everything by hand, and the measured numbers. |

Current coverage, measured 15 December 2026: `api-service` 93%, `interview-service` 91%,
`data-processor` 98%, `model-training` 89%, `data-collector` 98%, `ml-workflow` 74%. Every Python
component is in the CI `test` matrix and held to 70% on its own. What is still uncovered, and why,
is in [`docs/test-coverage-gaps.md`](docs/test-coverage-gaps.md).

At Milestone 4 the front end was not deployed, and that paragraph said so. It is deployed now —
http://34.23.98.253 — and it turned out to be exactly what was predicted: the same image, with
`API_UPSTREAM` pointed at the API at start-up. The one surprise is written up in
[`k8s/README.md`](k8s/README.md): nginx resolves names differently from every other client in a
pod, so it needs the service's fully-qualified name.

### Earlier milestones, briefly

Milestone 3 built the API and the interview service, trained on Vertex AI, added a Vertex
pipeline with a deployment gate on test AUC, and deployed the API to Cloud Run backed by Cloud
SQL. The verification records are kept where they were written:
[interview integration](src/interview-service/docs/ms3-interview-integration.md),
[RAG evaluation](src/interview-service/docs/ms3-rag-evaluation.md) and
[cloud verification](src/interview-service/docs/ms3-cloud-verification.md).
Milestone 2 built the three pipeline containers and the application schema
([`docs/application-schema.md`](docs/application-schema.md) — 20 structured fields and six
free-text questions, every name taken from the model's own columns and the GALI data dictionary).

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

Prerequisites: Docker with Compose v2. Nothing else — no Google account, no
credentials, no dataset.

```bash
./scripts/demo-up.sh                               # the whole application, no GCP
python scripts/seed-demo-applications.py           # eight synthetic applications, so the
                                                   # queue has an ordering worth reading
```

Verified from a bare clone with no `./data` directory and no credentials: it
seeds the released model from [`demo/model/`](demo/model/README.md), starts the
database, the interview service, the API and the front end, and waits until the
API reports the model loaded *through the front end's proxy* — the path a
browser takes, and therefore the only one worth believing. Then it prints the
three addresses. `./scripts/demo-up.sh down` stops it; `reset` also wipes the
database.

**The one thing you cannot run without us is rebuilding the model from raw
data.** That is `docker compose up --build`, which begins with `data-collector`
reading the GALI dataset from a private bucket — the dataset is licensed and
cannot be redistributed. It needs credentials even when the file is already in
`./data`, because it asks the bucket how large the file is before deciding
whether to download it. With access, that one command runs the full pipeline and
then serves what it just trained; `data-collector` exits with a message naming
which of the two is missing, a login or a grant.

The isolated frozen-corpus verification also needs assets that are not in git —
the manifest/snapshot bundle and embedding weights described in the
[API runbook](src/api-service/README.md#isolated-http-postgresql-and-frozen-rag-verification). Three batch stages in order, then three long-running services:

| | what it does | where it ends up |
|---|---|---|
| `data-collector` | fetches the GALI release from the bucket | `data/raw/` |
| `data-processor` | labels it, selects features, splits by year | `data/processed/` |
| `model-training` | trains the ranker, writes the model and its metrics | `data/models/` |
| `interview-service` + `db` | the interview half and its Postgres | **http://localhost:8000** |
| `api-service` | scores applications, serves the queue, fronts the interview | **http://localhost:9000** |
| `frontend-app` | the only thing a person opens | **http://localhost:3000** |

Open **http://localhost:3000** and you are on the founder's application form. The reviewer's
queue is at `/review`. Check the services directly:

```bash
curl localhost:3000/healthz             # the front end
curl localhost:9000/health              # the application API
open http://localhost:9000/docs         # interactive API documentation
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

Worth stating plainly, so that what needs a grant and what does not is never in doubt. The
application itself runs for anyone; only retraining it from raw data does not.

The GALI External Data Release is **licensed research data**. It is not in git, and the bucket it
lives in is private, so access is granted per Google account. Everything that starts from the raw
file therefore needs a grant first.

| | needs access to `ac215-aaron`? | |
|---|---|---|
| **The deployed API** | **No** | Public. `curl` it, or open `/docs` — see [How to reach the API](#how-to-reach-the-api) |
| **The evidence of every run** | **No** | [`docs/evidence/`](docs/evidence/) — the Vertex pipeline run, the W&B runs, the Cloud Run deploy, the logs, the end-to-end request |
| **The committed pipeline** | **No** | `cd src/ml-workflow && python pipeline.py` compiles `pipeline.yaml` offline, with no credentials |
| **The tests** | **No** | `uv run pytest` in `src/api-service` (84 pass, 2 skip) and `src/interview-service` (796 pass, 4 skip). CI runs them on every push; tools and manual steps in [`docs/testing.md`](docs/testing.md) |
| **The application, locally** | **No** | `./scripts/demo-up.sh` — the released model ships in [`demo/model/`](demo/model/README.md) for exactly this reason |
| **Building the API image** | **No** | `docker build src/api-service` works from a clean clone; `build.sh` stages a release only for a deployed build |
| Fetching the data, and training a new model | **Yes** | needs `objectViewer` on `gs://ac215-accelerator-data` |

So a reviewer can run the application, exercise the deployed system, read the proof of every run,
compile the pipeline and run the tests without us granting anything. **Only retraining needs bucket
access** — `data-collector` exits with a message telling you which of the two is missing, a login or
a grant.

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
works the sequence out from the wiring. `evaluate` is a gate, not a report: it compares test AUC
against a threshold set in advance and returns whether the model is fit to deploy.

Compiling is offline. Nothing runs until it is submitted.

---

## How to reach the API

**Deployed, the API has no public address of its own.** Only the front end does. nginx proxies
`/api/` to the API service inside the cluster, so the base URL is the front end's:
http://34.23.98.253/api/ — the path a browser actually takes. `api-service` is a ClusterIP service
and cannot be reached from outside the cluster at all.

Locally the API is directly reachable at `http://localhost:9000`, and through the front end's proxy
at `http://localhost:3000/api/`.

> The Cloud Run deployment from Milestone 3 still answers at
> https://api-service-117015234674.us-east1.run.app, but it is the earlier deployment, not the one
> under test. Milestone 5 runs on GKE; see [How the application is deployed](#how-the-application-is-deployed).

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

---

## Usage examples

Recorded 2026-12-14 against the local stack, started with `./scripts/demo-up.sh`. Every row below is
**synthetic**, from `scripts/seed-demo-applications.py`. No GALI row appears, because that data is
licensed and describes identifiable ventures.

**Founder, at http://localhost:3000/apply.** One form: the venture's figures, its legal status and
country, and six written answers. Submitting stores the application and scores it straight away.

**Reviewer, at http://localhost:3000/review.** Sign in with the shared reviewer password (`reviewer`
locally). The queue is ranked by score, and each row opens the full application.

Is the API up, and which model is loaded:

```
$ curl localhost:9000/health
{"status":"ok","model_loaded":true,"model_variant":"form","n_features":25}
```

Submit an application:

```
$ curl -X POST localhost:9000/applications -H 'content-type: application/json' \
    -d @docs/evidence/example-application.json
{"id": "19605c0d-...", "venture_name": "Solar Kiosk Collective", "score": 43, "model_version": "form", ...}
```

Seed eight synthetic applications, then read the top of the queue:

```
$ python3 scripts/seed-demo-applications.py
by score, as the queue returns them:
   65  Anwa Crafts
   51  Maji Works
   50  Clinic Records Co
   ...
   33  Mazao Agritech

$ curl 'localhost:9000/applications?limit=3'
[{"rank":1,"venture_name":"Anwa Crafts","score":65,...},
 {"rank":2,"venture_name":"Maji Works","score":51,...},
 {"rank":3,"venture_name":"Clinic Records Co","score":50,...}]
```

The same queue through the front end's proxy is closed without the reviewer cookie:

```
$ curl -s -o /dev/null -w '%{http_code}\n' 'localhost:3000/api/applications?limit=3'
401
```

## Known issues and limitations

- **One shared reviewer password, not accounts.** `/review` is protected by a single secret
  (`src/api-service/reviewer_auth.py`). The cookie is checked by nginx. There is no per-reviewer
  identity, so the system cannot say who made a decision. `/apply` is open to anyone, by design.
- **The interview runs in demo mode by default.** `GET /api/health` on the interview service reports
  `"reasoning_provider":"scripted_demo"`. Its questions are templates from
  `src/interview-service/src/interviewer/demo_provider.py`, and some contain the word "illustrative". The Gemini route is
  written and tested but is not the default.
- **One deliberate `xfail` test** in `src/data-processor/tests/test_build_label.py`. A blank profit
  margin is documented as dropped and is no longer dropped. Fixing it would change the training rows,
  so it is recorded as a decision (see [`docs/testing.md`](docs/testing.md)).
- **`MODEL_SOURCE=disk` builds are not reproducible.** `src/api-service/build.sh` defaults to pulling
  a versioned W&B artifact. With `MODEL_SOURCE=disk` it copies whichever model the build machine
  trained last, and nothing in the image identifies that model.
- **Cold starts.** After an idle period the first request is slow while the API loads the model and
  the interview service loads sentence-transformers.
- **Gaps in test coverage** are listed, with reasons, in
  [`docs/test-coverage-gaps.md`](docs/test-coverage-gaps.md).

---

## How the application is deployed

**Kubernetes, on Google Kubernetes Engine, at http://34.23.98.253.** All three services run in
the `accelerator` namespace of a cluster called `accelerator` in `us-east1-b`, two
`e2-standard-2` nodes. The manifests are plain YAML in [`k8s/`](k8s/) — no Helm, no Terraform,
because there is one environment and a reader should be able to see exactly what is applied.

| | |
|---|---|
| **What has an address** | `frontend-app` only, through a `LoadBalancer` service. `api-service` and `interview-service` are `ClusterIP` and report `EXTERNAL-IP <none>`: nothing outside the cluster can reach them. nginx in the front-end pod proxies `/api/` to the API service, which forwards to the interview service server-side. |
| **Replicas** | `frontend-app` 2, `api-service` 2, `interview-service` 1. The interview service loads sentence-transformers at start-up, which makes it the memory-heavy pod; it is deliberately single-replica so the rest of the cluster fits alongside it. |
| **The database** | The same Cloud SQL instance as before. Cloud Run mounted a unix socket for us; Kubernetes has no equivalent, so both pods that need Postgres run a `cloud-sql-proxy:2.14.1` sidecar listening on `127.0.0.1:5432`, and `setup.sh` rewrites the stored connection URLs from socket form to TCP form on the way into the cluster. |
| **Credentials** | **No key files.** The Kubernetes service account is annotated onto a Google service account through **Workload Identity**, so the proxy authorizes because of where it runs — its logs say `Authorizing with Application Default Credentials`. |
| **Secrets** | [`k8s/setup.sh`](k8s/setup.sh) pipes them from Secret Manager straight into Kubernetes secrets through a pipe, so they are never written to a file or committed anywhere. |
| **The reviewer sign-in** | One Kubernetes secret, `reviewer-session`, holding the password api-service checks and the opaque token it issues as an HttpOnly cookie. nginx recognises that cookie and refuses reviewer API calls without it, so the edge still does the turning away. **An unset token means closed, not open**: the entrypoint substitutes a random value rather than leaving the comparison empty, which would match a request carrying no cookie at all. Compose supplies local-only defaults so a clean clone has a working reviewer side. |

Set the cluster up once, then deploy:

```bash
bash k8s/setup.sh     # cluster, namespace, Workload Identity, secrets. Idempotent
bash k8s/deploy.sh    # apply the manifests and wait on the rollouts
```

In normal use neither is run by hand: **merging to `main` deploys.** The reasoning behind each
piece, and the known gaps, are in [`k8s/README.md`](k8s/README.md).

### Continuous deployment

The `deploy` job in [`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on a push to
`main`, and only after lint, every image build, the Python tests and the front-end tests have
passed. It then:

1. authenticates to Google Cloud with **Workload Identity Federation** — GitHub presents a
   short-lived OIDC token, so there is no service-account key stored in the repository or its
   secrets. The pool's attribute condition is pinned to this one repository, which is what stops
   any other repository from presenting a valid token;
2. builds and pushes the front-end image tagged with the commit SHA;
3. applies every manifest and sets the new image on the front-end deployment;
4. waits on all three rollouts, then checks `/api/health` returns `model_loaded: true`.

[`scripts/setup-cicd.sh`](scripts/setup-cicd.sh) creates the pool, the provider and the
deploying service account, and prints the roles it grants.

**`api-service` is deliberately not rebuilt by CI.** CI builds that image with a *placeholder*
model to prove the Dockerfile assembles; shipping that to the cluster would replace a real model
with a stub. A new model is published as a W&B artifact and the image is rebuilt from it
explicitly — see [`docs/model-validation.md`](docs/model-validation.md).

### Scaling

```bash
kubectl scale deployment/frontend-app -n accelerator --replicas=4
kubectl get pods -n accelerator -w
```

A recorded run, from two replicas up to four and back down to two, with the real output and the
scaling events: [`docs/evidence/kubernetes-scaling.md`](docs/evidence/kubernetes-scaling.md).

### Before this: Cloud Run

Milestones 3 and 4 deployed the API to Cloud Run, and the script below still works. It is kept
because the Cloud Run service is what the design document's screenshots were taken against, and
because the comparison is the clearest way to explain what Kubernetes changed.

Cloud Run, from an image in Artifact Registry, with its data in Cloud SQL. One script does all of it:

```bash
./scripts/deploy-api.sh            # first time: creates whatever is missing, then builds, pushes, deploys
./scripts/deploy-api.sh deploy     # after a retrain: rebuild, push, redeploy
```

**Deployed to https://api-service-117015234674.us-east1.run.app.** It returned 500 for a day when
the education credit ran out on 1 December and the billing account closed; moving the project to a
new billing account brought `/health` and `/docs` back with no redeploy, because nothing about the
service itself had changed. Locally, `/docs` is at http://localhost:9000/docs.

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

### Running the same image locally

```bash
cd src/api-service
./build.sh                                # copies the trained model in, then builds
docker run --rm -p 8080:8080 accelerator-api:local
```

`build.sh` pulls the model from a **named W&B artifact** by default (`MODEL_SOURCE=wandb`,
`MODEL_VERSION=latest`); `MODEL_SOURCE=disk` uses a locally trained one instead. Either way it
fails loudly rather than producing an image that starts and then refuses every request — and
`fetch_model.py` additionally refuses any artifact whose test AUC is below the threshold in
[`docs/model-validation.md`](docs/model-validation.md). The image records what it was given at
`/models/<variant>/model_source.json`, so a deployed container can say which artifact it is
serving. The model is **baked into the image**, so rolling back the image rolls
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
  application-design.md         Milestone 4: screens, architecture, data flow, sequence, contract
  diagrams/                     the four architecture diagrams, hand-authored SVG
  screens/                      screenshots of the four screens
  testing.md                    the tools, the two workflows, and how to run the tests by hand
  ms4-interviewer.md            running and inspecting the interview component on its own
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
  frontend-app/                 the app itself: nginx, static files, no build step
scripts/
  deploy-api.sh                 deploy and redeploy the API on Cloud Run
  push-images.sh                build and push the pipeline images
  score-examples.py             score worked examples through the served bundle
```

Every component has its own `README.md`, and every component that runs Python has its own
`pyproject.toml` managed with `uv` and a committed `uv.lock`. The two gaps are deliberate:

| component | Dockerfile | tests |
|---|---|---|
| `api-service` | ✅ | ✅ 130 pass, 93% |
| `interview-service` | ✅ | ✅ 887 pass, 4 skip, 91% |
| `data-processor` | ✅ | ✅ 25 pass, 1 xfail, 98% |
| `frontend-app` | ✅ | ✅ Playwright, via the interview component's browser suite |
| `data-collector` | ✅ | — (an empty `tests/` placeholder) |
| `model-training` | ✅ | — |
| `ml-workflow` | — ships no image of its own | — |

`ml-workflow` has no `Dockerfile` because it is a pipeline *definition*: it runs the
`data-processor` and `model-training` images, so giving it a third image would only add something
to keep in sync.

Continuous integration (`.github/workflows/ci.yml`) lints with ruff, builds every Python component
and runs the tests with coverage on every push and pull request, failing under 50%. Which tools we
use and how to run the tests by hand: [`docs/testing.md`](docs/testing.md).

Tests cover the three long-running services and the label. `build_label` was the gap worth closing,
because the label definition is the one piece of this system a silent change would not show up
anywhere else — it now has 15 tests — 14 passing and 1 expected-to-fail — including the regression for revenue being counted in dollars
gained rather than as a multiple. The two remaining batch steps are checked by their output: the
pipeline's `evaluate` step is a gate, so a model that misses the AUC threshold is never deployed.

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
