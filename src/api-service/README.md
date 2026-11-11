# API Service

Applications in, scores out. This is the only place in the system where the ranking model is
exposed.

Three endpoints, each one a step in [`docs/user-flows.md`](../../docs/user-flows.md):

| endpoint | flow step |
|---|---|
| `POST /applications` | founder step 2 — submits, and is scored immediately |
| `GET /applications?limit=X` | reviewer step 2 — opens the queue, ranked by score |
| `GET /applications/{id}` | reviewer step 3 — opens one to read it |
| `GET /health` | the first thing to check when something has stopped working |

Interactive documentation is generated from the Pydantic models and served at `/docs`;
the OpenAPI definition is at `/openapi.json`.

## Run it

```bash
# 1. train a model first -- the API will not invent one
cd ../.. && DATA_DIR=$PWD/data/processed OUTPUT_DIR=$PWD/data/models \
  python src/model-training/train.py --variant form

# 2. build the image (copies the model in, fails if there is none)
cd src/api-service && ./build.sh

# 3. run it
docker run --rm -p 8080:8080 accelerator-api:local
curl localhost:8080/health
```

Without Docker:

```bash
MODEL_DIR=../../data/models MODEL_VARIANT=form \
  uvicorn api:app --port 8080
```

## Configuration

| variable | default | what it does |
|---|---|---|
| `MODEL_DIR` | `/models` | where the trained model bundles live |
| `MODEL_VARIANT` | `form` | which trained variant to serve |
| `DATABASE_URL` | `sqlite:///./applications.db` | SQLite locally; Postgres in deployment |
| `LOG_LEVEL` | `INFO` | |
| `PORT` | `8080` | Cloud Run sets this; it is not ours to choose |
| `PLATFORM` | this machine's | `build.sh` only. `linux/amd64` for Cloud Run |

## Deployment

On Cloud Run, with applications stored in Cloud SQL Postgres rather than the SQLite default — Cloud
Run discards containers, and a SQLite file inside one goes with it. `DATABASE_URL` comes from Secret
Manager in the Cloud SQL unix-socket form:

```
postgresql+psycopg://interviewer:<password>@/interviewer?host=/cloudsql/ac215-aaron:us-east1:accelerator-db
```

```bash
./scripts/deploy-api.sh deploy        # from the repo root: rebuild, push, redeploy
```

The configuration, the service account, and how to roll back are in the root README under
[How the service is deployed](../../README.md#how-the-service-is-deployed).

## Which model it serves, and why `form`

`src/model-training/train.py` trains six variants. The API serves **`form`** — trained on exactly
the 25 fields the application form collects.

That matters more than it sounds. The other variants train on 160–180 GALI columns, but the form
only ever asks 25 of them. Serving one of those would mean scoring a row with 135+ values missing on
every single request — training-serving skew built in on purpose. It is also the best model:

| variant | features | train AUC | test AUC | gap |
|---|---|---|---|---|
| `baseline` (what MS2 shipped) | 180 | 0.880 | 0.679 | 0.201 |
| `fair` — minus 19 protected characteristics | 161 | 0.873 | 0.676 | 0.197 |
| `tuned` — fair, regularized harder | 161 | 0.797 | 0.682 | 0.114 |
| `noprofit` — tuned, without `fins_profit_m1` | 160 | 0.807 | 0.667 | 0.140 |
| **`form` — only what the form asks** | **25** | 0.801 | **0.688** | **0.112** |
| `form_noprofit` | 24 | 0.766 | 0.673 | 0.093 |

Twenty-five questions beat 180 columns, with half the overfitting gap.

## What this service does not do

**It does not decide.** It ranks what is in front of a reviewer and records the decision the
reviewer makes. The score says where an expensive interview is worth spending; it is not an
admission recommendation, and nothing here gates anything. The cutoff in `GET /applications` is the
reviewer's own, set from the cohort capacity, and they can ask for more and scroll past it.

**It does not show the founder their score.** `POST /applications` returns the record so the
submitting client can confirm it was received. What a founder learns is whether they are invited to
an interview.

**It does not read the written answers into the model.** The six free-text answers are stored and
passed to the interview service, which picks each question from what the application leaves
unresolved. The ranking model has never seen free text and is not given any.

## Tests

```bash
uv run --group dev pytest tests/
```

Seventeen tests, under a second, no network and no real model. They use a stand-in that returns a
fixed probability, so they assert the response's **shape** — a score comes back, it is in range, bad
input is refused, the queue is ordered, the model is handed exactly the columns it was fitted on and
never the founder's words. They never assert that a score is *correct*: a stand-in establishes
nothing about answer quality. That is measured offline, against a real model, by the ablation in
`src/model-training`.

## Known issues

**Cold start is about 20 seconds**, almost all of it importing scikit-learn and pandas and
unpickling the model. On Cloud Run that is what the first request after an idle period will wait.
Setting minimum instances to 1 removes it and starts billing idle time — a deliberate trade, and one
to document rather than discover.

**The label makes nonprofits easier to rank highly.** See
[`docs/model-findings.md`](../../docs/model-findings.md). This is a property of the label, not of
this service, but it is visible here: submit a $0-revenue nonprofit and a $320k for-profit and the
nonprofit can score higher. Read that document before showing the queue to anyone.
