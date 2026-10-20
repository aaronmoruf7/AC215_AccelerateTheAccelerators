# Frontend App

Web UI for the reviewer: the ranked queue, and the interview result for a single venture.

## Mock-up

`mockup/` holds the two screens the app is being built towards. Open the `.html` files in a
browser, or look at the `.png` versions.

| screen | what it shows |
|---|---|
| `reviewer-queue` | the whole cycle's applications, ordered. The large band in the middle is the one a human could not rank; the obvious yes and obvious no piles are small. Applications with too little information are marked **not scored** rather than guessed at. |
| `interview` | one venture from that band, before and after its interview. Four questions, what each one established, and the score it moved to. |

Together they are the product in two pictures: **the model orders the pile, and the interview
resolves the ones the model could not separate.**

The first screen is the Milestone 1 design. The second was added for Milestone 2, after the team
merged with the interview work, because the Milestone 1 design predated it and showed only
screening.

The interview side also has its own wireframes, written by the component's author, in
`src/interview-service/docs/wireframe.md`.

## Still to build

A JavaScript app with its own `package.json`, `Dockerfile` and `tests/`, talking to
`api-service`. The working app skeleton for Milestone 2 lives in `src/interview-service`, which
serves its own UI.
