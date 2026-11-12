# User flows — reviewer and founder

Decided 2026-11-05 with Aaron. This is the source for the MS3 API and the MS4 design document
(sequence diagram + API contract summary).

Two stakeholders. **Intake happens inside our app** — founders apply here, not through a separate
system, so the founder's flow feeds the reviewer's.

---

## Founder

1. **Fills in the application** in our app — structured fields plus six free-text questions (below).
2. **Submits.** The model scores the application **immediately**, inside the submit request.
   Prediction takes milliseconds, so no background job is needed.

   **The score is not shown to the founder.** Note what that does and does not mean today:
   `POST /applications` *does* return `score` in its response, because the same endpoint serves the
   reviewer's tooling and the score is what the queue is ordered by. Nothing displays it to a
   founder because the founder-facing UI is Milestone 4. When that UI is built it must not render
   the field — and if the API is ever called directly by a founder's client, the score needs moving
   out of this response and into a reviewer-only read. Recorded here so the decision is deliberate
   rather than discovered.
3. **If the reviewer picks them**, they receive an interview invitation.
4. **Does the interview.** One question at a time, each chosen from what their application left
   unresolved against the rubric.
5. **The interview ends on a budget** — 12 questions or 20 minutes.
6. **Done.** They wait for the reviewer's decision.

## Reviewer

1. **Applications are already in the database**, scored on submission.
2. **Opens the queue.** Ranked top to bottom by score. Score shown **out of 100**. By default only
   the top X are shown — **X is set by the reviewer from the cohort capacity** — and they can scroll
   past X. No filtering yet.
3. **Picks who to interview** from the top of the list. The app sends each one an invitation.
4. **(The founder does the interview.)**
5. **Reads what the interview produced** — per criterion, with the founder's own words as evidence.
6. **Decides.** The app records the decision. It does not make it.

---

## The application form

### Six free-text questions

Taken from YC's application (reconstructed from third-party sources — YC's own form is behind a
login, so wording is not guaranteed official). The last one is adapted to us.

1. What is your company going to make? Please describe your product and what it does or will do.
2. Why did you pick this idea to work on? Do you have domain expertise in this area? How do you know
   people need what you're making?
3. How do or will you make money? How much could you make?
4. Who are your competitors? What do you understand about your business that they don't?
5. How far along are you? Are people using your product?
6. What convinced you to apply to this accelerator?

**Why these exist.** Two reasons, and the second is the structural one:
- A form of only numbers does not read like an application to a founder.
- **The interview needs claims to test.** Its job is to assess fit against the rubric, and it picks
  each question from what the application leaves unresolved. If the founder never writes a sentence,
  there is no claim to probe. The worked example — founder writes "we have
  paying customers and strong retention", the interview asks for the retention number, the founder
  answers "eleven of the fourteen renewed" — requires question 5 to exist.

**These six are also the criteria.** The rubric's four criteria are still unwritten; whatever these
questions are about is what the rubric has to grade. Writing one is most of writing the other.

### Structured fields

Drawn from the model's top-importance features (`docs/evidence/metrics-form.json`), with the exact survey
wording available in the GALI workbook's **"Data Dictionary" sheet — 606 rows, one per variable,
with the original question text.** Do not invent wording; the trained model expects these fields.

**In:**
- Legal status; HQ country; sector; has a website
- Revenue last year; revenue since founding; target margin; financial goals
- Full-time employees; part-time employees
- Outside equity raised since founding; own money invested; total debt last year
- Number of additional founders
- The accelerator-benefit ranking: rank all seven benefits 1 (most important) to 7 (least).
  Two of the seven — business skills and direct funding — are in the top 25 features.

**Out, deliberately — a founder cannot change these and should not be ranked on them:**
- Founder 1's country of birth
- Where founder 1 lives
- Founder 1's second-job country
- Founder 2's age
- Demographic group served

**Pending the retrain:**
- `fins_profit_m1` (profit last year). Carries **7× the importance of the next feature** and is
  partly circular, since being profitable is part of the label. The TF asked for a run without it.
  If the AUC barely moves, it comes off the form. If it moves a lot, the form's most important
  question is also its most circular, and that has to be said out loud.
- Founder 2 and founder 3 education, and founder 2's prior nonprofit experience. Education is a
  choice but tracks privilege; decide once the fairness pass is done.

---

## Endpoints these flows imply

Draft. This is the MS3 API surface and the MS4 API contract summary.

| step | endpoint | notes |
|---|---|---|
| Founder submits | `POST /applications` | creates the record **and scores it** — this is the endpoint that exposes the model |
| Reviewer opens queue | `GET /applications?limit=X` | ranked by score descending, score out of 100 |
| Reviewer opens one | `GET /applications/{id}` | the full application, structured plus free text |
| Reviewer invites | `POST /interviews` | body carries the application id |
| Founder opens interview | `GET /interviews/{id}` | returns the current question |
| Founder answers | `POST /interviews/{id}/answers` | returns the next question, or ends on the budget |
| Reviewer reads result | `GET /interviews/{id}/report` | per criterion, with the founder's words as evidence |
| Reviewer decides | `POST /applications/{id}/decision` | records the decision; does not make it |

MS3 requires **at least one endpoint documented and tested**. `POST /applications` is the one to
lead with — it is where the model's prediction is actually exposed.
