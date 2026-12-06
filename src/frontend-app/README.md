# Frontend App

The only thing a person opens. Plain HTML, CSS and JavaScript behind nginx — no framework, no
bundler, no `node_modules`.

```bash
docker compose up --build        # from the repo root
open http://localhost:3000       # the founder's front door
```

## Two experiences, not one app with tabs

A founder and a reviewer are different people with different jobs, so they get different front
doors. There is no shared navigation, and nothing on a founder's page links to a reviewer's.

| route | who | what it does |
|---|---|---|
| `/apply` | founder | the application form — six written questions and the structured fields |
| `/apply/done` | founder | confirmation. **Never shows the score.** |
| `/interview/<link>` | founder | their written interview *(mount point — see below)* |
| `/review` | reviewer | the ranked queue, highest score first |
| `/review/<id>` | reviewer | one venture: its score, the founder's own words, what the model read |

`/` redirects to `/apply`. A reviewer is given `/review` directly.

**The founder never sees their score.** `POST /applications` returns it, because the same endpoint
serves the reviewer's tooling, but the confirmation screen does not render the field. That decision
is recorded in [`docs/user-flows.md`](../../docs/user-flows.md) rather than left to memory.

## The cut-off is the reviewer's, not the model's

The queue asks for more rows than the reviewer has capacity for and draws a line at their number.
Everything below the line is still there to read. Nothing is hidden, and nothing is rejected —
the ranking only says where to start.

## One origin, so no CORS

nginx serves the pages *and* proxies both backends:

```
/              → the app
/api/          → api-service:8080      the application API
/interview-api/→ app:8000              the interview service
```

The browser only ever talks to `localhost:3000`, so neither backend needs CORS configured, and
nothing has to change when the hostnames differ in Milestone 5. The proxy targets are substituted
into the nginx config at container start from `API_UPSTREAM` and `INTERVIEW_UPSTREAM`, so the same
image runs locally and in the cloud.

## Files

| | |
|---|---|
| `index.html` | the shell: header, mount point, nothing else |
| `app.js` | router and all five views |
| `style.css` | one stylesheet |
| `config.js` | rewritten at container start with the API addresses |
| `nginx.conf` | routing fallback and the two proxies (a template; `envsubst` fills it) |
| `docker-entrypoint.sh` | writes the config, then starts nginx |
| `mockup/` | the Milestone 1/2 wireframes, kept for the design document |

## Known gaps

- **No login.** `/review` is just a URL. Milestone 4 does not require authentication and we chose
  not to build it; a reviewer sign-in is the obvious next thing.
- **The interview is not wired in.** `/interview/<link>` and the interview panel on a venture's page
  are mount points. The interview UI lives in
  [`src/interview-service`](../interview-service) and is served by that service today; moving it
  here is a change to that component and needs its owner's agreement.
- **The reviewer's view of an interview is not live.** The founder answers, the reviewer reads it
  afterwards. There is no server-push anywhere in the stack.

## The mock-ups

`mockup/` holds the Milestone 1 screens. **They describe an earlier design** — they frame the queue
around a large unrankable middle band, with the interview resolving ties inside it. The flow
decided on 5 November is different: one ranked list, read from the top, as far down as capacity
allows. [`docs/user-flows.md`](../../docs/user-flows.md) is the source of truth; the screens above
follow it, and the mock-ups are kept only as a record of how the design moved.
