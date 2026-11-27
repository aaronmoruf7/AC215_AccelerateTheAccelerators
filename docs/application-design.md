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

*To be written — the technologies, frameworks and patterns, and why each was chosen.*

---

## 5. Data flow

*To be written — raw data in, score and interview out.*

---

## 6. Sequence: a founder submits an application

*To be written — who calls what, in order, for one user flow.*

---

## 7. API contract

*To be written — every endpoint, what it takes, what it returns.*

---

## 8. Code organization

*To be written — how the repository separates frontend, backend and data science code.*
