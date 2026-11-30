# Standalone MS4 demo and verification

From `src/interview-service`, with Docker Engine and Compose available:

```sh
make ms4                       # http://localhost:8002
make ms4-stop                  # retains the named SQLite state volume
```

`make ms4 PORT=8004` changes the loopback host port. `make ms4-demo` is an alias
using the `MS4_PORT` variable. This additive
`compose.ms4.yaml` uses `Dockerfile.ms4`, locked base Python dependencies, the six
tracked authored cards, hash vectors and explicitly scripted reasoning. It needs
no source collection, embedding model download, GALI data, API key or Google
credentials. Building still downloads container layers and Python dependencies.
The existing semantic/Gemini commands remain separate: this demo establishes UI,
persistence and orchestration behavior, not model or semantic retrieval quality.
The shared repository Compose is unchanged. `down` retains data; explicitly
adding `--volumes` deletes the demo's saved sessions.

Local checks use Python 3.12, uv 0.13.1, Node 22 and pnpm 11.25.0:

```sh
make setup                    # uv sync --frozen
make lint
make test-coverage            # unit/integration tests; >=50% total, with branch measurement
make test-ui-state            # credential-free state/receipt/response helpers
make browser-setup            # frozen Playwright package, then Chromium installation
make test-browser             # starts a fresh local FastAPI process and temporary SQLite DB
```

The browser suite makes real HTTP requests to the scripted server, asserts mode
before writes, and blocks nonlocal browser traffic. It covers prepare/start,
exact answer persistence, finish, saved graph/report/reviewer restoration, mobile
layout, idempotent receipts, transport-loss reconciliation, stale revision
conflicts and delayed older/foreign saved responses. Delivery faults are injected
around real server requests and saved snapshots; the server still processes the
real answer. Tests do not judge Gemini reasoning.
`CHROME_PATH` optionally selects an already installed Chromium-compatible browser;
`INTERVIEWER_TEST_PYTHON` selects an existing test interpreter. A prestarted
isolated container can be checked with
`INTERVIEWER_E2E_URL=http://127.0.0.1:8002 make test-browser`.

The dedicated `.github/workflows/interviewer.yml` is path-filtered to the two
affected services and can run manually or as a reusable workflow. It runs
component lint, full lint for the two new API context/link modules and targeted
fatal-error lint for existing API bridge modules, unit/integration tests, pure
Node state/renderer tests, the real-server
browser suite, and a standalone container build/browser run. The API has a
separate >=50% coverage gate with branch measurement over its production modules; its dev-only
sibling dependency installs the interview component for bridge tests. Production
API installs continue to use `--no-dev` and the HTTP boundary. XML/HTML coverage
and browser diagnostics are uploaded even after a failure. Successful lifecycle
tests save representative opening/reviewer screenshots alongside failure traces.
The workflow also
creates a synthetic finished interview, restarts the container with its named
volume, and checks unchanged revision, model-call count, report and reviewer
hashes using GET only. This does not replace
or claim completion of the team's broader CI work.

CI separately installs the locked optional Google SDK and runs four contract
tests with fake clients/responses. These validate SDK request/response shapes,
safe error metadata and client configuration; they do not obtain credentials,
contact Google, or establish live model quality. The base container stays minimal.
Reproduce that distinct check from this component with:

```sh
uv run --frozen --extra google pytest -q \
  tests/test_google_provider.py::test_google_request_schema_is_accepted_by_locked_optional_sdk \
  tests/test_google_provider.py::test_real_sdk_error_extracts_only_bounded_allowlisted_diagnostics \
  tests/test_web_research.py::test_sdk_accepts_search_only_request_and_grounding_response \
  tests/test_web_research.py::test_vertex_client_uses_adc_project_timeout_and_retry_settings
```

From `src/api-service`, reproduce the API check with:

```sh
uv sync --frozen
PYTHONPATH=.:../interview-service/src DATABASE_URL=sqlite:////tmp/interviewer-api-tests.sqlite \
  uv run --frozen pytest -q --cov --cov-branch --cov-report=xml --cov-report=html --cov-fail-under=50
```

Generated browser traces contain synthetic test answers only. No test is a live
model invocation. A configured workflow is not evidence that GitHub or Docker ran;
record the actual invocation and outcome alongside coverage when reporting results.

Local verification on 29 November 2026 used newly installed frozen environments:

| Check | Observed result |
| --- | --- |
| Component unit/integration suite | 817 passed, 4 optional Google SDK tests skipped; 90.32% total coverage with branches measured |
| Separate locked Google SDK contract check | All 4 previously skipped tests passed with fake clients/responses; no credentials or service calls |
| API and cross-service suite | 101 passed; 91.94% total coverage with branches measured |
| Node state and renderer suites | 14 passed |
| Browser against a fresh Python process | 7 passed |
| Browser against the built standalone container | 7 passed |
| Named-volume container restart | All 5 comparisons passed: session ID, revision, call count, report hash and reviewer hash |
| Lint | Component, new API modules and scoped existing API checks passed |

Both lockfiles passed offline consistency checks. A production API install using
`--frozen --no-dev --no-install-project` also succeeded from an isolated directory
without the sibling component, confirming the new dependency remains test-only.
The API now declares its own pytest root and paths so a nested checkout cannot
silently import another interview installation. Remote workflow results are
available through [PR #26](https://github.com/aaronmoruf7/AC215_AccelerateTheAccelerators/pull/26);
check the latest commit and its artifacts separately from this local record.
The container verification used real HTTP, scripted
reasoning and hash retrieval; it made no Gemini calls or corpus downloads.

Representative actual container views are available in the
[desktop reviewer screenshot](assets/ms4/scripted-demo-reviewer-desktop.png) and
[evidence graph screenshot](assets/ms4/scripted-demo-evidence-graph.png).
