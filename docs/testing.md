# Testing

## Tools

| tool | what it does |
|---|---|
| **pytest** | runs the unit, integration and system tests in each component's `tests/` folder |
| **pytest-cov** (coverage.py) | measures statement coverage; settings in the repo-root `.coveragerc` (test files are excluded) |
| **ruff** | lints every Python component (rules `E4,E7,E9,F`, line length 100) |
| **uv** | installs each component's locked dependencies from its own `uv.lock` |
| **GitHub Actions** | two workflows, described below |
| **Playwright** (+ pnpm) | drives a real Chromium against the interview component, in-process and against its container |

## The two workflows, and why there are two

**`.github/workflows/ci.yml` — every component, every push.** Lint, build and test with the
coverage gate. This is the one that owns the MS4 coverage requirement, and it covers *every*
component including the interview service.

**`.github/workflows/interviewer.yml` — system tests for the interview component.** Real browsers,
a real container, and saved state surviving a restart. It runs only when `src/interview-service/`
or `src/api-service/` changes.

They do not overlap. Lint, unit tests and the coverage gate live only in `ci.yml`; browser and
container tests live only in `interviewer.yml`. They used to do both, which meant the same checks
ran twice on every push.

## What `ci.yml` does

1. **Lint** — ruff over all of `src/`.
2. **Build** — `uv sync --locked` and byte-compile for every Python component.
3. **Test** — pytest with coverage for each component that has tests. The run summary shows the
   pass/fail line and coverage per component; the job **fails if coverage is under 50%**.
   Coverage XML and JUnit XML are uploaded as artifacts.

A component with no tests yet (`data-collector`) reports "no tests yet" and does not fail; its
tests are picked up automatically as soon as they land in `tests/`.

## What `interviewer.yml` does

1. **Mocked Google SDK contracts** — checks the request and error shapes against the real pinned
   SDK, with no credentials and no model call.
2. **Browser state tests** — the UI's state machine, in Node, with no server.
3. **Playwright against a real FastAPI process** — the full lifecycle, including recovery.
4. **Playwright against the built container** — the same flows over HTTP, so a packaging mistake
   cannot pass.
5. **Persistence across a restart** — record a synthetic interview, restart the container, verify
   it is still there.

Browser reports and the persistence record are uploaded as artifacts.

The frontend (`src/frontend-app`) is plain HTML/CSS/JS with no build step, so it is not linted:
adding ESLint would mean a Node toolchain for one file.

## Running the tests by hand

You need [uv](https://docs.astral.sh/uv/). Everything runs offline; no cloud credentials.

One component:

```bash
cd src/api-service
uv run pytest
```

One component, with coverage:

```bash
cd src/interview-service
uv run --with pytest-cov pytest --cov=. --cov-config=../../.coveragerc --cov-report=term
```

One test file or one test:

```bash
cd src/api-service
uv run pytest tests/test_api.py -k queue
```

Everything, the way CI does it:

```bash
uvx ruff@0.11.13 check --select E4,E7,E9,F --line-length 100 --target-version py310 src/
for d in api-service interview-service data-collector data-processor; do
  (cd src/$d && uv run --with pytest-cov pytest -q --cov=. --cov-config=../../.coveragerc)
done
```

## Running the interview component's system tests by hand

These need Docker and [pnpm](https://pnpm.io/). They take a few minutes.

```bash
cd src/interview-service
make test-ui-state                        # browser state machine, Node, no server

cd tests/browser
pnpm install --frozen-lockfile
pnpm exec playwright install --with-deps chromium
pnpm test                                 # real FastAPI process

cd ../..
docker compose -f compose.ms4.yaml up --build --wait
cd tests/browser && INTERVIEWER_E2E_URL=http://127.0.0.1:8002 pnpm test
cd ../.. && docker compose -f compose.ms4.yaml down
```

`compose.ms4.yaml` and `Dockerfile.ms4` exist **only for these tests** — a stripped build with
hash embeddings and SQLite that needs no GCP account, model key or licensed dataset, so the
browser tests can run in CI. They are not a second way to run the product: that is
`docker compose up --build` at the repository root, which runs this service against Postgres.

## Current numbers

Measured locally on 30 November 2026, the same way CI measures them.

| component | tests | coverage |
|---|---|---|
| `api-service` | 93 pass | 93% |
| `interview-service` | 850 pass, 4 skip | 92% |
| `data-processor` | 14 pass, 1 xfail | 60% |
| `data-collector` | none yet | — |

The `data-processor` xfail is deliberate: a blank profit margin is documented as dropped from
the training set and is no longer being dropped, because `PROFIT_UNKNOWN` matches the string
`"nan"` that pandas 2 produced for an empty cell and pandas 3 does not. Fixing it changes which
rows train the model, so it is recorded as a decision in `project/STATUS.md` rather than patched
quietly. `strict=True` means the test will fail the build if someone fixes the code and forgets
this note.
