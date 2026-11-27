# Application design

How this application is put together: what it does, what the pieces are, how data moves through
them, and how the code is arranged.

Written for someone who has never seen this project before.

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

Screenshots below are the running application talking to the deployed API — not
mock-ups.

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

**4. Read what the interview produced.** What it established, concerns, what is still
open — split between *asked and unresolved* and *never asked*, because those mean
opposite things about a venture. The full exchange sits behind a disclosure as the
evidence to check.

**5. Decide.** The application records the decision. It does not make it.

### Usability

| | |
|---|---|
| Loading | a spinner on every fetch; the interview says when it is waking a sleeping service |
| Errors | the server's own sentence, shown in place, with the action still retryable |
| Empty | "No applications yet" rather than a blank table |
| Width | desktop first; single-column below 760px |

### The earlier mock-ups

`src/frontend-app/mockup/` holds the Milestone 1 wireframes. They are kept as a record
of how the design moved, **not as a description of this application.** They frame the
queue around a large unrankable middle band with the interview resolving ties inside
it. The flow settled on 5 November is different: one ranked list, read from the top,
as far down as capacity allows.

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

**2. One origin, through nginx.**
nginx serves the pages *and* proxies `/api/` to the API service. The browser therefore talks to a
single address, which means **no CORS configuration anywhere in the stack**, and one certificate
instead of several. This is the reverse-proxy argument from the lecture, applied.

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
| **api-service** | `/health`, `POST GET /applications`, `GET /applications/{id}`, and the eight `/interviews/*` routes — create, read, `prepare`, `start`, `answers`, `retry`, `finish`, `report` | the browser |
| **interview-service** | about twenty routes under `/sessions/*`, plus `/question-maps`, `/profiles`, and its own research surface (`/trace`, `/evaluations`, `/graph`, `/explanations`) | only the API service |

The two services use different words for the same thing on purpose. Our product calls it an
**interview**; the interview service calls it a **session**. `/interviews/*` is a facade over
`/sessions/*`, so the product's vocabulary does not leak the internals, and the interview service
can change its own API without the browser noticing.

Most of the interview service's routes we do not use at all. They are its own research surface,
and section 7 lists only the contract we actually depend on.

### Still to deploy

**The front end is not yet deployed.** It runs locally under Docker Compose against the deployed
API — which is what the screenshots in section 2 show, and it works end to end. Deploying it is a
deployment step rather than a change to the application: it is the same container image, pointed at
the same API, with `API_UPSTREAM` set at start-up. It is the next thing to finish.

---

## 5. Data flow

Where the data actually goes — from a licensed spreadsheet nobody has opened, to a sentence a
reviewer reads.

![Data flow](diagrams/data-flow.svg)

Milestone 4 asks for *ingestion → preprocessing → model/inference → API → frontend*. That line
describes the top two bands. It leaves out the interview, which is most of what this product does,
so the diagram has a third band.

### Training — occasional, and finished before anyone applies

The GALI dataset arrives as a 27MB spreadsheet. It is licensed and describes identifiable
companies, so it never enters git: it lives in the bucket and git holds only a `.dvc` file that
records which version is the right one.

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

When a reviewer invites someone, the api-service reads **the six written answers** out of the
database and hands them to the interview service word for word. The interview service decides what
to ask from what those answers left unresolved, and asks Gemini to put the question. The founder
answers; it asks again. It stops after 12 questions or 20 minutes, or when the founder ends it.

The founder never talks to the interview service directly — every question and answer goes through
the frontend and the api-service, as section 4 describes.

When it ends, the interview service produces the report — the claims in the founder's own words,
the concerns, and what is still open — and that is what reaches the reviewer.

## 6. Sequence: one interview, from invitation to report

The three diagrams above show what talks to what. This one shows **what happens, in what order**,
for one journey — reading top to bottom.

Each column is one participant, and the dashed line under it is that participant over time. A
solid arrow is a call; a dashed arrow is what comes back.

We chose the interview rather than the simpler application form, because it is the only flow that
touches every participant.

![Sequence: one interview](diagrams/sequence-interview.svg)

### What the picture is there to show

**The founder and the reviewer never reach the interview service.** Every call goes through the
api-service, in both directions. That is why the question travels back along three arrows rather
than one — it is not a drawing quirk, it is the architecture.

**The answers are read once, at the start.** The six written answers are fetched from the database
when the interview is reserved, not on every question. After that the interview service is working
from its own copy.

**The loop is the interview.** Everything inside the frame repeats: the interview service asks
Gemini what to ask, the question comes back out to the founder, the answer goes back in. It stops
at 12 questions, 20 minutes, or when the founder ends it.

**The one place this fails in practice is marked in red.** If the interview service is asleep when
the founder opens the link, `read the session` can take longer than the api-service's 30-second
read timeout, and the founder gets a 504. The front end now retries once and says it is waking a
service.

### The simpler flow, in words

Submitting an application is short enough not to need a drawing: the browser posts the form to the
api-service, which checks its shape, scores it with the model already in memory, writes one row to
the database, and returns a confirmation. One request, no second service, milliseconds.

---

## 7. API contract

*To be written — every endpoint, what it takes, what it returns.*

---

## 8. Code organization

*To be written — how the repository separates frontend, backend and data science code.*
