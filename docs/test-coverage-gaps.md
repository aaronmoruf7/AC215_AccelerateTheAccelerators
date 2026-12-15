# What is not tested, and why

Measured 2026-12-15 on `main`. Every number here
comes from this command, run inside each component's folder:

```bash
cd src/<component>
uv run --with pytest-cov pytest -q --cov=. --cov-config=../../.coveragerc --cov-report=term-missing
```

`--cov-report=term-missing` prints the uncovered line numbers. Where this page names a function, it
is the function those line numbers fall inside. CI fails any component in the `test` matrix that
drops below **70%**.

| component | in CI `test` matrix | coverage |
|---|---|---|
| api-service | yes | 93% (130 tests) |
| interview-service | yes | 91% (887 tests, 4 skipped) |
| data-processor | yes | 98% (25 tests, 1 deliberate xfail) |
| ml-workflow | yes | 74% (12 tests) |
| data-collector | yes | 98% (12 tests) |
| model-training | yes | 89% (40 tests) |
| frontend-app | **no** (own `node --test` job) | not measured in Python coverage |

Why each gap exists is one of four reasons: **not yet needed**, **hard to test** (it needs a cloud
service or a large model), **covered by a different kind of test**, or **genuinely missing**.

## api-service — 93%

| module | function | why it is not covered |
|---|---|---|
| `fetch_model.py` | `main` (lines 76-79, 94-96, 118, 146) | **Hard to test.** Error branches for a W&B download that fails or returns the wrong files. Needs W&B; the happy path is covered with a stub. |
| `interview_auth.py` | `fetch_google_id_token` (34-40) | **Hard to test.** Asks the GCP metadata server for an ID token. Only exists on Cloud Run/GKE. Covered in practice by `scripts/verify_interview_bridge.py` against the deployed service. |
| `store.py` | `reserve_interview_link`, `bind_interview_session` (110-116, 131-133) | **Genuinely missing.** The Postgres conflict branches (a link already reserved, a session already bound). Tests use SQLite and never race. |
| `interview_gateway.py`, `interview_routes.py`, `scoring.py`, `interview_context.py` | scattered single lines | Defensive branches: upstream timeouts, malformed upstream JSON. **Not yet needed** individually. |
| `scripts/verify_interview_bridge.py` | 364-383 (the CLI entry) | **Covered by a different kind of test**: it *is* the end-to-end check, run by hand against a deployment. |

## interview-service — 91%

Everything at 100% is omitted. The real gaps:

| module | function | why it is not covered |
|---|---|---|
| `src/interviewer/storage.py` (66%) | `PostgresStore`: `__init__`, `create`, `get`, `save`, `history`, `session_lock` | **Hard to test** without a Postgres server in CI. `SQLiteStore` implements the same `Storage` protocol and is fully tested; the Postgres one is exercised by `scripts/ms4_persistence.py` against Cloud SQL. |
| `src/interviewer/retrieval.py` (74%) | `SentenceTransformerEmbeddings.__init__`, Postgres paths in `RetrievalService.__init__`, `ingest_documents`, `ingest_snapshots`, `search` | **Hard to test.** Loads a sentence-transformers model (hundreds of MB) and pgvector. Tests use the `hash` embedding backend and SQLite. |
| `src/interviewer/ingest.py` (62%) | `extract_pdf`, `_sources_ok`, `main` | **Hard to test.** Fetches public sources over the network and parses PDFs. It runs on every `docker compose up` as the `ingest` service, which is where breakage shows. |
| `fetch_corpus.py` (68%) | `_download`, `_verify`, `main` | **Hard to test.** Network download of the corpus release and checksum failure paths. |
| `src/interviewer/corpus_release.py` (77%) | `main` (282-319) and validation error branches | **Not yet needed.** CLI wrapper; the release-building functions it calls are tested. |
| `scripts/ms4_persistence.py` (48%) | `request`, `main` | **Covered by a different kind of test**: an evidence script run against a live deployment. |
| `scripts/google_preflight.py` (78%), `scripts/export_handoff.py` (80%), `scripts/compare_baseline.py` (82%) | CLI `main` functions and error exits | **Not yet needed.** Operator scripts; their logic is tested, their argument handling is not. |
| `src/interviewer/google_provider.py`, `live_provider.py` | error branches for a Gemini call that fails | **Hard to test.** Needs a live Google model; the default `scripted_demo` provider is fully tested. |
| `src/interviewer/state.py`, `explanations.py`, `investigation.py`, others | scattered lines | Defensive validation (`raise ValueError` on malformed state). **Genuinely missing** in a few places, but each is a single guard. |

## data-processor — 98%

| module | function | why it is not covered |
|---|---|---|
| `process.py` | `build_label` line 197 (the `num()` fallback for a column the sheet lacks) | **Not yet needed.** The GALI release always has those columns. |
| `process.py` | `build_label` line 233 (legal-status gap print when only one status is present) | **Not yet needed.** Diagnostic print. |
| `process.py` | line 318 (`if __name__ == "__main__"`) | Entry point. `main()` itself is tested. |

One test is a deliberate `xfail`: a blank profit margin is documented as dropped and is no longer
dropped. It is a recorded decision, not a gap. See `docs/testing.md`.

## ml-workflow — 74%

| module | function | why it is not covered |
|---|---|---|
| `pipeline.py` | `evaluate` (171-185), inside `build_pipeline` | **Covered by a different kind of test.** It is a Kubeflow component body. It runs inside a Vertex AI container, not in the test process. The threshold itself has no unit test (**genuinely missing**). The real run is in `docs/evidence/pipeline-run.log`. |
| `pipeline.py` | `main` (249-294) | **Hard to test.** Compiles the pipeline and submits it to Vertex AI. Needs GCP credentials. |

## data-collector — 98%

`collect.py` has one function, `main`. The 12 tests in `tests/test_collect.py` replace
`storage.Client` with a fake, so nothing touches the licensed bucket. They cover the three failures
a newcomer actually hits — no credentials, no grant, no such object — and assert that each message
names the command or the document that fixes it, because the message is the feature. They also pin
the size-and-md5 skip that makes `docker compose up` cheap to rerun.

| module | function | why it is not covered |
|---|---|---|
| `collect.py` | the `__main__` guard | **Covered by a different kind of test.** The real download runs on every `docker compose up`; see `docs/evidence/full-stack-run.md`. |

## model-training — 89%

`train.py` is at 88% and `submit_vertex.py` at 97%, from 40 tests. Two of them pin claims the
model's credibility rests on: nothing recorded at follow-up may reach the features, and a category
seen only at test time becomes missing rather than silently shifting an encoding the model learned.
The Vertex tests put a fake `google.cloud.aiplatform` in place, which is the only way to assert what
we send Vertex without creating a billable job.

| module | function | why it is not covered |
|---|---|---|
| `train.py` | `tracker` (328-374) | **Hard to test.** Opens a Weights & Biases run. `_can_authenticate` is tested; the body needs a W&B account. |
| `train.py` | the W&B logging inside `run` | **Hard to test.** Same reason; `run` is tested with tracking turned off. |
| `submit_vertex.py` | the `__main__` guard | **Not yet needed.** |

Training is also checked by its outputs: `docs/model-validation.md` and the metrics in
`docs/evidence/metrics.json`.

## frontend-app — separate Node job

`app.js` is plain JavaScript with no build step. It is tested by `node --test tests/*.test.mjs`
(13 tests in `app.test.mjs` and `image-contents.test.mjs`), which runs in its own CI job and is not
counted in Python coverage. Those tests cover the pure helpers. DOM rendering and the network calls
in `app.js` are not unit tested; the screens are checked by hand (`docs/screens/`).
