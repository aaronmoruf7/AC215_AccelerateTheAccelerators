# Frontend App

The only thing a person opens. Plain HTML, CSS and JavaScript behind nginx — no framework, no
bundler, no `node_modules`.

```bash
./scripts/demo-up.sh             # from the repo root, using the released model
open http://localhost:3000       # the founder's front door
```

## Two experiences, not one app with tabs

A founder and a reviewer are different people with different jobs, so they get different front
doors. There is no shared navigation, and nothing on a founder's page links to a reviewer's.

| route | who | what it does |
|---|---|---|
| `/apply` | founder | the application form — six written questions and the structured fields |
| `/apply/done` | founder | confirmation. **Never shows the score.** |
| `/interview/<link>` | founder | answer, skip or finish the written interview |
| `/review` | reviewer | the ranked queue, highest score first |
| `/review/<id>` | reviewer | read the application, open the invitation and inspect the interview summary |

`/` redirects to `/apply`. A reviewer is given `/review` directly.

**The founder never sees their score.** `POST /applications` returns it, because the same endpoint
serves the reviewer's tooling, but the confirmation screen does not render the field. That decision
is recorded in [`docs/user-flows.md`](../../docs/user-flows.md) rather than left to memory.

## The cut-off is the reviewer's, not the model's

The queue asks for more rows than the reviewer has capacity for and draws a line at their number.
Everything below the line is still there to read. Nothing is hidden, and nothing is rejected —
the ranking only says where to start.

## Check the interview from the queue

1. Submit a synthetic application at `/apply`. For faster data entry, use **Fill with example**
   at `/apply?demo=1` and change the venture name. The recording fixture for Gantry with
   `?demo=1` on the reviewer page has its own scripted report and bypasses the reviewer API.
2. Sign in at **`/review`** without the demo parameter. Use the reviewer password configured
   for this environment. Open the venture and click **Open interview**. This reserves or
   retrieves the same invitation for that application and starts preparation if needed.
   If reservation fails, **Retry invitation** reuses the saved request.
3. Open the founder link in another tab, start the interview and answer one question.
   Click **Refresh summary** in the review tab. Check **Questions asked**, **Answers recorded**
   and **Answers assessed** separately. A recorded answer can be awaiting assessment.
4. End the interview in the founder tab. Refresh the summary again and check for **Final
   assessment**. Expand **Supporting quotes** under a finding and compare the exact text with
   **Full transcript**. See **Activity and evidence by topic** for unresolved questions.
   The credential-free demo exercises the service and storage with scripted reasoning.
   It does not measure live Gemini quality.

## How the browser reads evidence

nginx serves the browser files and forwards `/api/` to the application API. It checks the
reviewer cookie for reads of the queue, application details and reviewer summary. This is
a shared reviewer login. The backend must stay private. The browser never contacts the
interview service directly.

**Refresh summary** reads `GET /api/interviews/{id}` and
`GET /api/interviews/{id}/reviewer` using the application's interview ID. No model call
or new reservation occurs. The session and revision must agree before a transcript and
summary can appear together. A reviewer can refresh if an answer arrives between reads.

Findings require eligible source quotes. The view distinguishes superseded or unmatched
quotes, skipped answers and missing assessments. If the summary is unavailable, the
transcript opens with a notice. An expired reviewer session requires sign-in again.
A missing summary never promotes raw historical conclusions from the full report.

## Files

| File | Role |
|---|---|
| `index.html` | Browser shell and script order |
| `app.js` | Routes, application form, interview actions, reviewer sign-in and queue |
| `reviewer.js` | Renders the saved reviewer summary with escaped evidence and topic details |
| `demo-fixture.js` | Opt-in recording example |
| `style.css` | Shared styles |
| `config.js`, `docker-entrypoint.sh`, `nginx.conf` | Runtime API address, same-origin proxy and reviewer checks |
| `tests/` | Run `node --test tests/*.test.mjs` in this directory |
| `mockup/` | Earlier wireframes |

## The mock-ups

`mockup/` holds the Milestone 1 screens. **They describe an earlier design** — they frame the queue
around a large unrankable middle band, with the interview resolving ties inside it. The flow
decided on 5 November is different: one ranked list, read from the top, as far down as capacity
allows. [`docs/user-flows.md`](../../docs/user-flows.md) is the source of truth; the screens above
follow it, and the mock-ups are kept only as a record of how the design moved.
