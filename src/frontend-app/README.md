# Frontend App

Web UI for the reviewer: the ranked queue, and the interview result for a single venture.

## Mock-up

`mockup/` holds the two screens the app is being built towards. Open the `.html` files in a
browser, or look at the `.png` versions.

| screen | what it shows |
|---|---|
| `reviewer-queue` | the whole cycle's applications, ordered by score. Applications with too little information are marked **not scored** rather than guessed at. |
| `interview` | one venture, before and after its interview. Four questions, what each one established, and the score it moved to. |

⚠️ **These mock-ups predate the flow.** They were drawn for Milestone 1 and they frame the queue
around a large unrankable band in the middle, with the interview resolving ties there. The flow
decided on 5 November is different: the reviewer **reads from the top of the list** and interviews
as many as cohort capacity allows — the model's job is to decide which few are worth the reviewer's
time, not to flag ties. [`docs/user-flows.md`](../../docs/user-flows.md) is the source of truth, and
the Milestone 4 screens follow it rather than these.

Together they are the product in two pictures: **the model orders the pile, and the interview
resolves the ones the model could not separate.**

The first screen is the Milestone 1 design. The second was added for Milestone 2, after the team
merged with the interview work, because the Milestone 1 design predated it and showed only
screening.

The interview side also has its own wireframes, written by the component's author, in
`src/interview-service/docs/wireframe.md`.

## Status

**Not built yet, and not in Milestone 3's scope.** MS3 is a backend milestone — training,
deployment, pipeline, monitoring, API — and the reviewer frontend is Milestone 4's deliverable. This
folder holds the mock-ups it will be built to, so the design is settled before the code starts.

Until then both halves are reachable without it:

- `api-service` serves the queue and a single application as JSON, with interactive docs at `/docs`
- `interview-service` serves its own UI for the interview half

## Still to build (Milestone 4)

A JavaScript app with its own `package.json`, `Dockerfile` and `tests/`, calling `api-service` for
the ranked queue and one application, and `interview-service` for what an interview established.
