# Testing

## Tools

| tool | what it does |
|---|---|
| **pytest** | runs the unit, integration and system tests in each component's `tests/` folder |
| **pytest-cov** (coverage.py) | measures statement coverage; settings in the repo-root `.coveragerc` (test files are excluded) |
| **ruff** | lints every Python component (rules `E4,E7,E9,F`, line length 100) |
| **ESLint** | lints the front end; flat config in `src/frontend-app/eslint.config.mjs`, run through `npx` |
| **node --test** | Node's built-in runner, for the front end's unit tests. No dependencies |
| **docker** | builds all six images in CI, so a Dockerfile cannot break while the other jobs stay green |
| **uv** | installs each component's locked dependencies from its own `uv.lock` |
| **GitHub Actions** | two workflows, described below |
| **Playwright** (+ pnpm) | drives a real Chromium against the interview component, in-process and against its container |

## The two workflows, and why there are two

**[`ci.yml`](../.github/workflows/ci.yml) runs on every pull request and push.** It runs lint,
builds and tests with coverage. A change confined to the front end still exercises the API.

**[`interviewer.yml`](../.github/workflows/interviewer.yml) runs the heavier system checks.**
Pushes and pull requests trigger it for changes to either service or the workflow itself.
It adds browser, container and restart coverage without repeating the integration suites.

### API integration on every pull request

The `Test api-service` job exercises both FastAPI apps in process. It submits an application,
prepares an interview, records an answer and reads the reviewer summary and report. It also
tests retries after lost responses. The tests use isolated databases, a stand-in scorer and
scripted reasoning. They do not contact Gemini or the deployed site.

The `Test interview-service` job covers the interview routes, evidence review and recovery
between review batches. Both jobs run the integration cases once as part of pytest. The
**Verify required API integration tests ran** step reads each job's JUnit report and publishes
counts in the Actions summary. A missing suite or skipped integration case fails the job,
even if the rest of pytest passes. Update the required module names in `ci.yml` if you rename
these files.

Run just these suites from the repository root with `uv`.

```bash
(cd src/api-service && uv run --locked pytest -q tests/test_interview_end_to_end.py)
(cd src/interview-service && uv run --locked pytest -q tests/test_integration.py \
  tests/test_consequential_integration.py tests/test_review_batching_integration.py)
```

For a frontend-only example, the [PR #54 run](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/actions/runs/49169511806)
recorded 3 bridge cases and 41 interview integration cases in its JUnit artifacts before
the explicit summary check was added.

## What `ci.yml` does

1. **Lint** — ruff over all of `src/`, and ESLint over the front end.
2. **Image** — `docker build` for all six images. `uv sync` proves the dependencies resolve; it
   does not prove the image builds. On 30 November the api-service Dockerfile still copied a file
   that had been deleted and every other job stayed green, which is why this job exists.
   `api-service` gets a placeholder `models/` directory first, because the trained model is not in
   git — enough to prove the image assembles. The images are never pushed and never run.
3. **Build** — `uv sync --locked` and byte-compile for every Python component.
4. **Test** — pytest with coverage for each component that has tests, and `node --test` for the
   front end. The run summary shows the
   pass/fail line and coverage per component; the job **fails if coverage is under 70%**.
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

The front end is linted too. It has no build step and no `node_modules`: ESLint runs straight from
`npx` against the flat config beside the code, and the rule set is deliberately small — the
mistakes that actually ship in a file with no compiler watching it. It found two blocks of dead
code the first time it ran.

To run it by hand:

```bash
cd src/frontend-app
npx --yes eslint@9.17.0 --no-config-lookup -c eslint.config.mjs app.js config.js reviewer.js
```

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

The front end's own tests:

```bash
cd src/frontend-app
node --test tests/*.test.mjs
```

They load `reviewer.js` and `app.js` inside a `vm` with a small DOM stub, because it is a classic browser script
with no build step and nothing to import. They cover the helpers where a quiet mistake would reach
a reviewer's screen: HTML escaping, the 1–7 ranking validation, money versus counts, and that the
root path sends a founder to the form. The reviewer tests check the proxy URL, read-only
refresh, evidence exclusions, stale revisions, sign-in errors, transcript fallback and
invitation retry. See the [two-tab walkthrough](../src/frontend-app/README.md#check-the-interview-from-the-queue)
to verify the UI with both services running.

Everything `ci.yml` does, in order, from the repository root:

```bash
# 1. lint
uvx ruff@0.11.13 check --select E4,E7,E9,F --line-length 100 --target-version py310 src/
(cd src/frontend-app && npx --yes eslint@9.17.0 --no-config-lookup -c eslint.config.mjs app.js config.js reviewer.js)

# 2. images -- api-service needs a models/ directory to copy, and it is not in git
mkdir -p src/api-service/models/form && touch src/api-service/models/form/README.txt
for c in api-service interview-service frontend-app data-collector data-processor model-training; do
  docker build -t "$c:ci" "src/$c" || echo "IMAGE FAILED: $c"
done

# 3. front-end tests
(cd src/frontend-app && node --test tests/*.test.mjs)

# 4. build and test every Python component
for d in api-service interview-service data-collector data-processor ml-workflow; do
  (cd "src/$d" && uv sync --locked -q \
     && uv run --with pytest-cov pytest -q --cov=. --cov-config=../../.coveragerc)
done
```

`data-collector` prints "no tests ran" rather than failing: pytest exits 5 when it collects
nothing, and CI treats that as "none yet" instead of a failure. Everything else must pass, and
each Python component must hold 70% coverage on its own (MS5). What is left uncovered, and why, is in [`test-coverage-gaps.md`](test-coverage-gaps.md).

Run the images step on a laptop and you will rebuild layers Docker has already cached; it is the
slow one, and the only one that needs Docker running.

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

Measured locally on 14 December 2026, the same way CI measures them. Combined coverage across
the three tested Python components is **91.6%** (7,904 of 8,633 statements), against Milestone
4's requirement of 50%. Each component is now held to Milestone 5's 70% on its own.

| component | tests | coverage |
|---|---|---|
| `api-service` | 130 pass | 93% |
| `interview-service` | 887 pass, 4 skip | 91% |
| `data-processor` | 25 pass, 1 xfail | 98% |
| `frontend-app` | 13 pass (`node --test`) | not counted toward the threshold |
| `ml-workflow` | 12 pass | 74% |
| `data-collector` | none yet | — |
| `model-training` | none yet | — |

The two with none are checked by their output instead: the pipeline's `evaluate` step is a gate, so
a model that misses the AUC threshold is never deployed.

The `data-processor` xfail is deliberate: a blank profit margin is documented as dropped from
the training set and is no longer being dropped, because `PROFIT_UNKNOWN` matches the string
`"nan"` that pandas 2 produced for an empty cell and pandas 3 does not. Fixing it changes which
rows train the model, so it is recorded as a decision in `project/STATUS.md` rather than patched
quietly. `strict=True` means the test will fail the build if someone fixes the code and forgets
this note.
