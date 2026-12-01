# Testing

## Tools

| tool | what it does |
|---|---|
| **pytest** | runs the unit, integration and system tests in each component's `tests/` folder |
| **pytest-cov** (coverage.py) | measures statement coverage; settings in the repo-root `.coveragerc` (test files are excluded) |
| **ruff** | lints every Python component (rules `E4,E7,E9,F`, line length 100) |
| **uv** | installs each component's locked dependencies from its own `uv.lock` |
| **GitHub Actions** | `.github/workflows/ci.yml` runs all of the above on every push and pull request |

## What CI does

1. **Lint** — ruff over all of `src/`.
2. **Build** — `uv sync --locked` and byte-compile for every Python component.
3. **Test** — pytest with coverage for each component that has tests. The run summary shows the
   pass/fail line and coverage per component; the job **fails if coverage is under 50%**.
   Coverage XML and JUnit XML are uploaded as artifacts.

Components with no tests yet (`data-collector`, `data-processor`) report "no tests yet" and do
not fail; their tests are picked up automatically as soon as they land in `tests/`.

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

## Current numbers

| component | tests | coverage |
|---|---|---|
| `api-service` | 84 pass, 2 skip | 94% |
| `interview-service` | 796 pass, 4 skip | 92% |
