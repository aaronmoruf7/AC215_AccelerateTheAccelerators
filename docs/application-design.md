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

*To be written — the screens, and the two journeys through them.*

---

## 3. Solution architecture

*To be written — the components and how they talk to each other.*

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
