# Application design

How this application is put together: what it does, what the pieces are, how data moves through
them, and how the code is arranged.

Written for someone who has never seen this project before.

This document describes the MS4 design with the current interview handoff and reviewer
flow. For MS5 deployment on GKE, see the [Kubernetes guide](../k8s/README.md).

---

## 1. What this application is

An accelerator is a programme that takes in early-stage companies, gives them money and mentoring
for a few months, and helps them grow. To get in, a founder fills out an application form.

**The problem is volume.** A single round can bring in more than a thousand applications. A human
reads them in the order they arrived, and attention runs out before the pile does. The person who
applied first gets a careful reader. The person who applied nine hundredth does not.

**What we built does two things:**

1. **It puts the pile in a reading order.** When a founder submits an application, a machine
   learning model scores it immediately — a number out of 100 — and the reviewer sees the
   applications sorted by that score, highest first.

2. **It interviews the ones worth interviewing.** An AI interviewer asks a founder follow-up
   questions, in writing, and records what their answers established — in the founder's own words,
   as evidence a human can read.

**What it does not do.** It does not accept or reject anyone. The score is a reading order, not a
verdict, and nothing in the system acts on it. A human reviewer makes every decision.

---

## 2. User interface and primary user flows

Two people use this, and they never meet. A **founder** applies and answers
questions. A **reviewer** reads and decides. They get separate front doors: no shared
navigation, and nothing on a founder's page links to a reviewer's.

Screenshots below are the running application, not mock-ups. The Milestone 1 wireframes
are further down, under *The earlier mock-ups*, so the two can be compared.

### The founder's flow

**1. Fill in the application** — `/apply`

Six written questions, and figures for the past year. The written answers are what the
interview later has something to ask about; the figures are what the model reads.

![The application form](screens/01-apply.jpg)

**2. Submit.** The model scores the application inside that same request — it takes
milliseconds, so there is no queue and no waiting screen. The founder sees a
confirmation and **never sees the score.** The API returns it, because the same
endpoint serves the reviewer's tooling, but this screen does not render it.

**3. If a reviewer invites them, do the interview** — `/interview/<link>`

One question at a time, each chosen from whatever the application left open. The
founder can answer, say they can't answer this one, or end the interview. It stops on
its own after 12 questions or 20 minutes.

![The interview](screens/02-interview.jpg)

**4. Wait.** Nothing is decided automatically.

### The reviewer's flow

**1. Open the queue** — `/review`

Every application in the cycle, highest score first. The reviewer types in how many
people they have capacity to interview, and the list draws a line there. Everything
below the line is still readable — the cut-off is theirs, not the model's.

![The reviewer's queue](screens/03-queue.jpg)

**2. Read one** — `/review/<id>`

The score out of 100, which trained model produced it, the six answers in the
founder's own words, and the structured fields the model actually read.

![One venture](screens/04-venture.jpg)

**3. Invite to interview.** One button. It creates the invitation if there isn't one
and shows the link to send.

**4. Read what the interview produced.** Open **Reviewer summary** and expand
**Supporting quotes** to check a finding against the founder's words. **Refresh summary**
reads the latest saved interview. The view distinguishes questions asked, answers recorded
and answers assessed. A skipped question supplies no evidence. Even an assessed answer can
leave a topic open. Expand **Activity and evidence by topic** or **Full transcript** to see why.

**5. Decide.** The human reviewer decides whether to advance the venture.

### Usability

| | |
|---|---|
| Loading | a spinner on every fetch; the interview says when it is waking a sleeping service |
| Errors | the server's own sentence, shown in place, with the action still retryable |
| Empty | "No applications yet" rather than a blank table |
| Width | desktop first; single-column below 760px |

### The earlier mock-ups

These are the Milestone 1 wireframes, kept as a record of how the design moved — **not as a
description of this application.** The HTML they were rendered from is in
`src/frontend-app/mockup/`.

![Milestone 1 wireframe: the reviewer's queue](../src/frontend-app/mockup/reviewer-queue.png)

![Milestone 1 wireframe: the interview](../src/frontend-app/mockup/interview.png)

**What changed, and why.** The wireframe frames the queue around a large *unrankable middle band*,
with the interview used to resolve ties inside it. The flow settled on 5 November is simpler: one
ranked list, read from the top, as far down as the reviewer's stated capacity allows. The middle
band assumed the model could say "these are indistinguishable"; it cannot, and pretending otherwise
hid the ordering rather than explaining it. Compare it with the queue screenshot above — same job,
one fewer concept for a reviewer to learn.

---

## 3. Solution architecture

This is the whole system on one page, in the three bands the course uses: the **people** and what
they do, the **code** that runs, and the **things that get stored**.

![Solution architecture](diagrams/solution-architecture.svg)

Arrows are labelled with the *kind* of connection, not what they carry — a person clicking, a
command line, a web request, a database protocol.

### Process — four kinds of people, not one

| who | what they do |
|---|---|
| Developers | build and deploy the application |
| Data scientists | collect and process the data, train and evaluate models |
| Founders | apply, then answer interview questions |
| Reviewers | read the ranking, invite people to interview, decide |

Founders and reviewers are stacked as two separate boxes, not laid side by side, because they are
two different people doing two different jobs — not two steps one person takes. That is the same
split that gives them separate front doors in section 2. Both reach the system the same way, which
is why one arrow leaves the pair.

### Execution — four groups of running code

**ML Pipeline.** Four containers — data collector, data processor, model training, and the ML
workflow that runs them in order. **This is the part that is easy to misread:** it runs on its own,
ahead of time, not while a founder is typing. Its only job is to produce a trained model.

**Frontend.** One application, serving both front doors.

**Backend.** Two services. The API service scores an application and serves the reviewer's queue.
The interview service runs the written interview.

**LLMs.** Gemini, called over HTTPS. We do not host a language model ourselves — only the scoring
model is ours.

There is no notebooks group, because there are no notebooks in this repository. Everything that
touches the data is a container that can be re-run.

### State — five stores

Source control for the code, artifact registry for the container images, a data store for the GALI
dataset, a model store for trained models, and a database for applications and interviews.

### The one thing worth taking from this diagram

**The two halves run at different times and only meet in one place.**

The ML pipeline runs occasionally and writes a model to the model store. The backend runs
constantly and reads that model. Nothing trains when a founder hits submit — scoring an application
is a lookup against a model that was trained days earlier, which is why it takes milliseconds.

Section 4 takes this same picture and names the actual technologies in each box.

---

## 4. Technical architecture

The same system as section 3, with the real products, real ports and real image names in it, and a
dashed line showing what sits inside our Google Cloud project and what does not.

![Technical architecture](diagrams/technical-architecture.svg)

### What each piece is built with

| part | built with | why this one |
|---|---|---|
| Frontend | plain HTML, CSS and JavaScript behind **nginx** | five screens and no shared state worth a framework; no bundler means no `node_modules` and nothing to build before it runs |
| API service | **FastAPI** + uvicorn, Python 3.12 | the Pydantic schema that validates an application is the same object that documents the endpoint — one definition, not two |
| Interview service | FastAPI, calling **Gemini 3.5 Flash through Vertex AI** | Vertex keeps the call inside the same cloud project, so it uses the same credentials as everything else rather than a separate API key |
| Scoring model | **scikit-learn**, saved with joblib | the data is tabular and small; a gradient-boosted tree beats a neural network here and trains in seconds |
| Database | **Cloud SQL, PostgreSQL 17** | one database for applications and interviews, so a venture and its interview cannot drift apart |
| Pipeline | **Vertex AI Pipelines** (Kubeflow) | it runs the same container images a laptop runs, so the pipeline and a developer cannot diverge |
| Images | **Artifact Registry** | one place every image is pulled from, by both Cloud Run and the pipeline |
| Data | **GCS bucket**, raw file tracked by **DVC** | the GALI dataset is licensed and 27MB — it cannot go in git |
| Secrets | **Secret Manager** | database URLs reach the services as secret references, never as values in a config file |
| Deployment | **Cloud Run** | see below |

Dependencies everywhere are managed with **uv**, and every component has its own `Dockerfile` and
its own `pyproject.toml`.

### Design patterns

**1. Serverless, scaling to zero.**
Both services run on Cloud Run with no minimum instance. Nothing runs when nobody is using it, and
we pay for requests rather than for hours — which suits an application that is idle most of the
time.

The price of that pattern is a **cold start**: the first request after an idle period has to start
a container. Measured on our own services, that is **5.0 seconds cold against 0.34 seconds warm.**
It caused a real failure — the gateway inside the API service gives a read thirty seconds and
raised `504 interview_timeout` when a sleeping interview service took longer. The front end now
retries once on a 504 and says it is waking a service, and for the showcase we will set a minimum
instance so nothing is asleep.

Milestone 5 moves this onto Kubernetes, where the trade is the other way round: pods stay warm and
scale horizontally under real load. Scaling to zero is the right shape for the traffic we have
now, not a permanent choice.

**2. One origin, one backend, through nginx.**
nginx serves the pages *and* proxies `/api/` to the API service. The browser therefore talks to a
single address, which means **no CORS configuration anywhere in the stack**, and one certificate
instead of several. This is the reverse-proxy argument from the lecture, applied.

There is deliberately no second proxy path to the interview service, and no browser-reachable
address for it anywhere in the configuration. The interview service runs its own interface for its
browser tests — see [the interview component guide](ms4-interviewer.md) — but nothing in the
product points a user at it, so the rule in this section holds literally rather than by
convention.

**3. The model is baked into the API service image at build time.**
It is not downloaded from the bucket when the service starts. A running service therefore cannot
fail because storage is slow or a file moved, and the image you deployed is the exact model you
tested. The cost is that shipping a new model means building and deploying a new image — which is
the right trade for a model that changes rarely.

### Service-to-service authentication

The API service calls the interview service over HTTPS with a **Google-signed IAM identity token**,
not a shared secret. The interview service accepts nothing else, so it is not open to the internet
even though it has a public URL.

### Where the API calls live

The browser only ever talks to **one** service. Everything the interview does is reached through
the API service, which translates and forwards.

| service | endpoints | who calls it |
|---|---|---|
| **api-service** | `/health`, `POST GET /applications`, `GET /applications/{id}`, and the nine `/interviews/*` routes — create, read, `prepare`, `start`, `answers`, `retry`, `finish`, `report`, `reviewer` | the browser |
| **interview-service** | about twenty routes under `/sessions/*`, plus `/question-maps`, `/profiles`, and its own research surface (`/trace`, `/evaluations`, `/graph`, `/explanations`) | only the API service |

The two services use different words for the same thing on purpose. Our product calls it an
**interview**; the interview service calls it a **session**. `/interviews/*` is a facade over
`/sessions/*`, so the product's vocabulary does not leak the internals, and the interview service
can change its own API without the browser noticing.

Most of the interview service's routes we do not use at all. They are its own research surface,
and section 7 lists only the contract we actually depend on.

The signed-in reviewer reads `GET /api/interviews/{id}/reviewer` through nginx using the
application's interview ID. Findings carry exact quotes, while information gaps may have
no evidence yet. This endpoint reads saved state and makes no model call.

### Deployment at the MS4 checkpoint

**The front end is not yet deployed.** It runs locally under Docker Compose, which is what
Milestone 4 asks for — the front end at a documented local URL, with deployment left to Milestone
5. It is the same container image either way: `API_UPSTREAM` is set at start-up, so pointing it at
a deployed API is a deployment step, not a change to the application.

**The two deployed services went down and are back.** The course's $50 education credit ran out on
1 December 2026 and the billing account closed, so `api-service` and `interview-ms3-preview`
returned 500 and `accelerator-db` was suspended. On 2 December the project was moved to a new
billing account and both recovered without redeploying anything: `GET /health` answers
`model_loaded: true` and the reviewer queue returns its rows. Nothing about the services changed —
only what paid for them.

Nothing was lost in the outage either. The applications in that database were seeded demo rows that
`scripts/seed-demo-applications.py` regenerates, the GALI data is in the bucket under DVC, and the
models are both in the bucket and baked into the images in Artifact Registry. The rows written
before 1 December were still there afterwards.

A budget alert now measures **gross** spend rather than spend after credits are applied. That
distinction is the reason the first outage arrived without warning: a budget that subtracts the
credit reads $0 until the credit is gone, so it cannot warn you that it is going.

What this does mean for anyone reading today: **run it locally.** `docker compose up --build`
brings up the whole application, and section 2's screenshots are from exactly that.

---

## 5. Data flow

Where the data actually goes — from a licensed spreadsheet nobody has opened, to a sentence a
reviewer reads.

![Data flow](diagrams/data-flow.svg)

Milestone 4 asks for *ingestion → preprocessing → model/inference → API → frontend*. That line
describes the top two bands. It leaves out the interview, which is most of what this product does,
so the diagram has a third band.

### Training — occasional, and finished before anyone applies

**Ingestion** is `data-collector`: it fetches the GALI release — a 27MB spreadsheet — out of the
bucket into `data/raw/`. The dataset is licensed and describes identifiable companies, so it never
enters git. The bucket holds the file and git holds only a `.dvc` pointer recording which version
is the right one, which is what makes a training run reproducible months later.

`data-processor` cleans it, builds the label and splits it into train and test parquet.
`model-training` fits the model and sends its metrics to Weights & Biases. An `evaluate` step then
acts as a **gate** — a model below the AUC threshold does not proceed. If it passes, the model file
is **built into the api-service image.**

That last step is why there is no arrow from the bucket to the running service. The model is part
of the image, so the running service never fetches it, and the version you deployed is the version
you tested.

### Applying — once per application, in milliseconds

The form goes to the api-service, which checks its shape, scores it with the model already in
memory, and writes the application and its score as one row.

**The score goes into the database and not back to the founder.** The API returns it, because the
same endpoint serves the reviewer's tooling, but the confirmation screen does not render it.

### Interviewing — a loop, not a line

This is the band the required list does not have.

When a reviewer invites someone, the api-service sends **the six written answers** word for
word. It separately supplies the reported sector, venture name, additional founder count and
prior-year employee counts. The form has no stage field. Progress stays in the founder's words
so the service need not guess a stage from revenue or headcount. The ranking score stays out.

Preparation produces the first question. Live mode uses Gemini to decide which gaps to explore
and review proposed updates. The credential-free local demo uses a scripted interviewer.
The default profile allows up to 12 questions or 20 minutes. A founder can finish early.

The founder never talks to the interview service directly — every question and answer goes through
the frontend and the api-service, as section 4 describes.

During the interview the reviewer sees a provisional assessment. Once finished, the saved
post-interview evaluation supplies the final assessment. A finding must link to eligible
evidence. Exact quotes establish attribution, while the reviewer still needs to check the
interpretation. The full report remains available separately through the API.

## 6. Sequence: one interview

The diagram shows the live model path. It condenses preparation and review into the
question loop. A reviewer can also refresh the summary before the founder finishes.

![Sequence: one interview](diagrams/sequence-interview.svg)

Submitting an application needs no diagram: the browser posts the form, the api-service checks it,
scores it, saves one row, and returns a confirmation.

---

## 7. API contract

Everything the browser can ask for. All of it is on the **api-service**; the browser never calls
the interview service.

FastAPI generates a live, interactive version of this at **`/docs`** on the running service, from
the same code — so it cannot drift out of date the way this table can. Field-by-field definitions
are in [`docs/application-schema.md`](application-schema.md).

### Applications

| method | path | takes | returns |
|---|---|---|---|
| `POST` | `/applications` | the venture name, the **six written answers**, and the structured fields — legal status, country, sector, has-website, revenue band, profit band, employees, founder education, and the seven accelerator benefits ranked 1–7 | **201** · `id`, `venture_name`, `score` (0–100), `model_version`, `created_at` |
| `GET` | `/applications` | `limit` | a list of queue rows: `rank`, `id`, `venture_name`, `score`, `created_at` |
| `GET` | `/applications/{id}` | — | the above **plus** `answers` (the six, in the founder's words) and `features` (what the model actually read) |
| `GET` | `/health` | — | whether the service is up and a model is loaded |

`model_version` is on every scored response on purpose. A reviewer asking *"why did this venture
rank twelfth?"* starts there.

### Interviews

| method | path | takes | returns |
|---|---|---|---|
| `POST` | `/interviews` | `application_id`, `profile_id` | **201** on create, **200** if one already exists |
| `GET` | `/interviews/{id}` | — | where the interview stands |
| `POST` | `/interviews/{id}/prepare` | `expected_revision` | the updated interview |
| `POST` | `/interviews/{id}/start` | `expected_revision` | the first question |
| `POST` | `/interviews/{id}/answers` | `expected_revision`, `client_message_id`, `answer` | the next question |
| `POST` | `/interviews/{id}/retry` | `expected_revision` | resume an interrupted step |
| `POST` | `/interviews/{id}/finish` | `expected_revision` | the finished interview |
| `GET` | `/interviews/{id}/report` | — | `report` and `evaluations` |
| `GET` | `/interviews/{id}/reviewer` | — | findings with source links, open questions, activity and evidence eligibility |

### Two rules that run through all of it

**Actions on a session carry `expected_revision`.** The caller says which version of the interview it
thinks it is changing. If that number is stale the server returns **409** and changes nothing. This
is what stops a double-click, a refresh or a retry from recording an answer twice.

**An application has one invitation.** `POST /interviews` returns **201** for a new link
and **200** for an existing link. If reservation fails, **Retry invitation** reuses the same
application and saved payload. The reviewer gets a link to share only once a session exists.

### Errors

Errors come back as a JSON `detail` — a sentence for a human in most cases, and a list of field
problems when a submitted application fails validation. The front end shows the server's own
sentence rather than inventing its own.

A **504** means the gateway timed out. The front end retries once. A timeout alone cannot
tell us whether a write reached the interview service.

---

## 8. Code organization

One folder per component under `src/`. Each is a container with its own `Dockerfile` and its own
`pyproject.toml`, so one component's dependencies cannot break another's. This is the layout the
course prescribes, and `CLAUDE.md` holds it as a rule: no new top-level folders.

```
AC215_AccelerateTheAccelerators/
├── src/
│   ├── frontend-app/        the only thing a person opens
│   ├── api-service/         the application API — scoring, the queue, the interview facade
│   ├── interview-service/   the AI interviewer
│   ├── data-collector/      fetches the raw data
│   ├── data-processor/      cleans, labels and splits it
│   ├── model-training/      trains and evaluates
│   └── ml-workflow/         runs those three in order on Vertex AI
├── docs/                    this document, the schema, the diagrams, the findings
├── scripts/                 one-off and operational scripts
├── docker-compose.yml       brings the whole thing up locally
└── gali.dvc                 points at the dataset version; the data itself is in the bucket
```

### The three kinds of code are in separate folders

| | where | |
|---|---|---|
| **Frontend** | `src/frontend-app` | HTML, CSS, JavaScript. No Python, no build step |
| **Backend** | `src/api-service`, `src/interview-service` | FastAPI services |
| **Data science** | `src/data-processor`, `src/model-training`, `src/ml-workflow`, `src/data-collector` | the pipeline that produces the model |

Nothing crosses. The frontend holds no Python; the training code imports nothing from the API; the
API loads a model file and does not know how it was made.

### What is where today

| component | Python files | test files | coverage | Dockerfile | README |
|---|---|---|---|---|---|
| `api-service` | 9 | 8 | 93% | yes | yes |
| `interview-service` | 54 | 50 | 92% | yes | yes |
| `data-processor` | 1 | 2 | 60% | yes | yes |
| `frontend-app` | — (1,000 lines of JS) | 1 | 11 tests | yes | yes |
| `model-training` | 2 | 0 | — | yes | yes |
| `data-collector` | 1 | 0 | — | yes | yes |
| `ml-workflow` | 1 | 2 | 73% | no — it submits a job rather than running one | yes |

**Every component has a README.** Combined coverage across the tested components is **91.2%**
(7,645 of 8,380 statements), against Milestone 4's requirement of 50%. CI fails any component that
drops under 50% on its own.

**The gap a reviewer asked about is now closed.** `build_label` in the data processor — the piece
named in the Milestone 3 feedback — has 15 tests, including the regression that revenue is counted
in *dollars gained* rather than as a multiple, so a $1,200 business that doubles cannot outrank one
that adds $80,000.

One of those 15 is a deliberate `xfail(strict=True)`. A blank profit margin is documented as
dropped from the training set and is no longer being dropped: `PROFIT_UNKNOWN` matches the string
`"nan"`, which is what pandas 2 produced for an empty cell and pandas 3 does not. Fixing it changes
which rows train the model, so it is recorded as a decision rather than patched quietly — and
`strict=True` means the build fails if someone fixes the code and forgets to remove the marker.

**What is still untested:** `model-training`, `data-collector` and `ml-workflow`. They are checked
by their output instead — the pipeline's `evaluate` step is a gate, so a model that misses the AUC
threshold is never deployed.

### Two rules about what never enters the repository

**No data.** The GALI dataset is licensed and describes identifiable companies. Git holds
`gali.dvc` — a pointer to the version in the bucket — and never the spreadsheet.

**No secrets.** No keys, no `.env`, no tokens. `/secrets` sits beside the repository rather than
inside it, and the deployed services read their database URLs from Secret Manager. Containers get
their credentials from the machine they run on, so the committed compose file names no key file.

---

## Keeping this document true

It describes a system that is still moving. When these happen, change it here too:

| when | what to change |
|---|---|
| the front end is deployed | §4 "What is deployed, and what is not", and the red box in the technical architecture diagram |
| billing is restored and the services come back | §4 "What is deployed, and what is not" |
| the component file or test counts move | the table in §8 |
| Milestone 5 moves to Kubernetes | §4 design patterns, and the technical architecture diagram |
| the interview's behaviour changes | §5, and §2 if the screens change |
| the screens change | the screenshots in §2 |

`/docs` on the running api-service does not need maintaining — FastAPI builds it from the code.
