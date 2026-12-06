# Google Cloud and Gemini

For the new online-research/strategy/evidence-review engine, follow
[the investigation guide](investigation.md). It uses the same ADC/project setup
below; `INTERVIEWER_ORCHESTRATION=investigation_v1` enables it for new Google live
sessions. Search is a separate grounded request; it does not change the frozen RAG
corpus. The older baseline described below remains available.

## Earlier legacy-engine result — 19 October 2026

Access to the team project `ac215-aaron` now works. ADC refresh, project billing and API checks passed, the ADC quota project was set, and real `gemini-3.8-flash` calls completed Prepare → Start → Answer → follow-up planning → Finish using the pinned local MiniLM corpus. No further credential setup is needed on this Mac unless the login expires or permissions change. This verifies local application → Google inference; it is not a GCP-hosted deployment or confirmation of course-credit balance.

The first live attempts exposed schema and patch-contract mismatches that the simulator could not establish. The adapter now requires explicit complete records on the wire, while patch collections contain only changed records. Rejected proposals preserve accepted state and receive bounded validation feedback on an explicit retry. API completion and state acceptance are recorded separately. The browser saves its session ID before paid preparation and reconciles saved answers after interrupted responses.

The first fresh end-to-end run passed all execution and historical-view checks but selected `no_lookup`, so its strict combined smoke result remains false on the RAG-exercised check. A separate accepted live preparation did retrieve and cite a public original. Manual review also found overconfident interpretation and premature requirement closure; evidence-scope prompts were tightened, and semantic quality remains a human-review task. The final session under those 19 October prompts subsequently completed with real RAG after explicit planner recovery, and its 15 history checks and 15 browser checks passed. Source/schema failures remain recorded; this is not a claim of first-pass reliability or validated model judgment. See [verification](verification.md) for exact attempts, artifacts and current limits.

## Start here if you do not know where the course credits are

1. Open the course Canvas page, Ed discussion board, or other course website. Check setup instructions, announcements, and assignments for “Google Cloud”, “GCP”, “credits”, or “coupon”. Search your school email for those terms too. If a teammate already has a course VM, ask them for its project ID and who manages the linked billing account; the team may already have the needed project. These are suggested places to look, not a claim that this course issued a coupon. This repository has no access to the course's instructions.
2. The usual Google education-credit flow is a link from the instructor to verify your student email, followed by an email containing a coupon. Open the coupon's **Redeem now** link while signed in to the Google account you intend to use. Google adds the credit to a **Cloud Billing account named for the course**. If you cannot find a link or coupon, ask the instructor/TA: “Where are our Google Cloud course credits, and should we redeem an individual coupon or use a team project?” Do not start an unrelated free trial just to find the course credit. [Google's student redemption steps](https://docs.cloud.google.com/billing/docs/how-to/edu-grants).
3. In [Google Cloud Console](https://console.cloud.google.com/), open **Billing** and choose the course billing account. Confirm the grant is present, has credit remaining, and has not expired. If the course supplies a team project instead, ask its owner which billing account it uses. Merely seeing an account or a project does not prove the course credit covers its charges.
4. Use the project selector at the top of the console. Select the team's project, or create a course project if the instructor's setup instructions call for one. Copy its **Project ID**. It is a string such as `ac215-team-example`, different from the friendly project name, numeric project number, Google account email, and billing account ID. Project IDs are permanent after creation. [Project identifiers](https://docs.cloud.google.com/resource-manager/docs/creating-managing-projects).
5. With that project selected, open **Billing** and verify it is linked to the intended course billing account. If it is not, use the console's billing-linking flow only if you have the required permission, or ask the project/billing owner to do it. Do not replace another team's billing configuration. [Verify a project's billing](https://docs.cloud.google.com/billing/docs/how-to/verify-billing-enabled), [linking permissions and steps](https://docs.cloud.google.com/billing/docs/how-to/modify-project).

The three pieces serve different purposes: your **Google account** signs you in; the **project** selects API resources and IAM permissions; the **linked billing account** pays for usage and holds course credits. The application needs the project ID. It does not need the coupon, password, billing-account secret, or a credential file pasted into chat.

Google's education-credit documentation describes course credits as Cloud Billing credits usable for Google Cloud services, with a separate billing account per course and a one-year expiry after redemption. That supports using the Google Cloud Gemini endpoint as a possible course-funded path. Confirm the actual course grant, linked billing account, remaining balance, API/model access, and any school restrictions before making paid requests; this repository cannot verify your account's eligibility. An AI Studio key or a different promotional credit is not evidence that the course billing account will cover a request. [Education credits](https://docs.cloud.google.com/billing/docs/how-to/edu-grants).

The application can stay on your laptop while Gemini runs through Google Cloud, or the application itself can be hosted on GCP. These are separate choices. Running the existing OpenAI adapter on a Google VM still sends inference requests to OpenAI and does not move that inference bill to Google Cloud.

## Implemented provider boundary

`INTERVIEW_MODE=demo` remains the scripted, no-key default. `INTERVIEW_MODE=live` uses the explicitly selected `INTERVIEWER_LLM_PROVIDER`: `openai` by default, or `google_vertex`. The optional Google adapter implements the existing `initialize`, `update`, and `plan` port; the controller, evidence checks, retrieval, and report builder remain shared. No provider failure silently selects another provider or the simulator.

The `google` dependency extra installs the Google Gen AI SDK; the lockfile currently pins 1.75.0. The adapter explicitly selects its Google Cloud endpoint using the SDK's `vertexai=True` compatibility parameter, with a pinned project/location and Application Default Credentials (ADC). Current Google documentation calls the service Gemini Enterprise Agent Platform. The runtime identifier stays `google_vertex` so existing integration code has a stable name. SDK imports and transports are lazy. [Google Gen AI SDK](https://googleapis.github.io/python-genai/).

New Google sessions use runtime **1.1.5**: `gemini-3.5-flash` at `medium` effort, one SDK attempt with a 180-second transport timeout, and up to twelve consequential obligations per durable review batch. Runtime 1.1.3 introduced the model/deadline changes; 1.1.4 introduced batching. Version 1.1.5 additionally routes to model-written refinement once the required initial research attempt and public corpus lookup are recorded and new public passages await review, avoiding a redundant strategy request and its review. All evidence/acceptance gates and the **24-call per-cycle budget** remain unchanged. Preparation is cycle zero; a new saved founder answer starts a new cycle, while Retry never resets its budget. Existing sessions keep their saved runtime; `GEMINI_MODEL` remains an explicit override.

The 1.1.4 live run accepted a graph, collected public research and RAG, and accepted a reviewed refinement, but exhausted its preparation-cycle budget before the opening strategy could be reviewed. The fresh 1.1.5 run stopped at r42 with 13/24 preparation calls used: after an initial HTTP 429 and one explicit bounded resume, a missing-ID-prefix violation and identified semantic overclaims were repaired, but the third repaired review batch returned HTTP 504 after 178.20 seconds. Its first two completed batches remain saved. This fresh run accepted no graph and reached no opening question, research/RAG or evaluation, so direct initial refinement has not yet been exercised live. Paid testing ended at that checkpoint. Batching improved several observed request times but did not eliminate deadline failures or establish judgment quality. See [recorded failures, current checks and proposed next work](verification.md#full-loop-recovery-diagnosis--23-october-2026).

The adapter sends a Google-compatible JSON response schema: fixed values use enum, every declared object field is required, and nullable values and empty lists remain valid. This prevents omitted collections from silently defaulting away referenced records. Complete fields do not require a full-state patch: unchanged records are omitted from patch collections. A scoped citation-ID index accompanies the request; every returned citation is checked locally against actual session passages. The result is still validated against the same Pydantic `UpdateBundle`/`PlanBundle` contracts and state guards. `include_thoughts=false` is enforced; raw thought parts are excluded from fallback parsing. Visible explanations come from saved evidence and structured state. They do not reveal or claim to reproduce hidden model reasoning. Token usage, latency, and a response ID are recorded; raw provider response/error bodies are not saved. [Structured output](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/capabilities/control-generated-output).

Project, location, model, effort, timeout/retries, and prompts are copied into each new session's snapshots. Changing environment variables or configuration affects new sessions; existing sessions keep their runtime. Credentials remain external and can rotate. The final report remains a deterministic builder, so `summarizer_model` is reserved configuration rather than a third model call.

## Run locally with Google inference

These are reproducible setup steps for another teammate or machine; this Mac has already completed them for `ac215-aaron`. First complete the billing/project checks above. Your app and retrieval database can remain on the Mac for this first test; no VM or Docker is needed.

**Install the Google Cloud CLI.** If Homebrew is already installed, Google's documented macOS command is below. The current cask name is `gcloud-cli`. On an Apple silicon Mac, Homebrew is commonly available at `/opt/homebrew/bin/brew`; use that full path if `brew` is not on your shell's PATH. Open a new terminal if the installer asks you to refresh PATH. Google's archive installer also has an ARM64 option. [Homebrew installation](https://docs.cloud.google.com/sdk/docs/downloads-homebrew), [official installer](https://docs.cloud.google.com/sdk/docs/install-sdk).

```sh
brew update
brew install --cask gcloud-cli
gcloud --version
gcloud init
```

`gcloud init` opens a sign-in flow and lets you select a project. Sign in with the account that has access to the course/team project. Set the same actual project ID explicitly, replacing the placeholder:

```sh
export GOOGLE_CLOUD_PROJECT='your-actual-course-project-id'
gcloud config set project "$GOOGLE_CLOUD_PROJECT"
gcloud projects describe "$GOOGLE_CLOUD_PROJECT"
gcloud billing projects describe "$GOOGLE_CLOUD_PROJECT" \
  --format='yaml(projectId,billingEnabled,billingAccountName)'
```

The billing result should show `billingEnabled: true` and the intended course billing account. This confirms the link, not the credit balance or eligibility. Compare it with Billing in the console. A permission error means the account may need additional access; it does not establish that the project has no credits. [CLI project lookup](https://docs.cloud.google.com/sdk/gcloud/reference/projects/describe), [CLI billing lookup](https://docs.cloud.google.com/sdk/gcloud/reference/billing/projects/describe).

**Enable the API and obtain access.** The Cloud API service name remains `aiplatform.googleapis.com`. If you are authorized to enable it, run:

```sh
gcloud services enable aiplatform.googleapis.com --project="$GOOGLE_CLOUD_PROJECT"
```

For inference, ask the project administrator for `roles/aiplatform.user` (or equivalent narrowly scoped permissions). Enabling an API requires `serviceusage.services.enable`, available through `roles/serviceusage.serviceUsageAdmin`; inference access alone does not imply API-administration access. If the course administrator already enabled the API, no enable action is needed. [Project setup and inference role](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/start), [service enablement permissions](https://docs.cloud.google.com/service-usage/docs/enable-disable).

**Set up the Python application's login.** The CLI login and Application Default Credentials (ADC) are separate. Sign in with the intended account again for ADC, then set its quota project to this same course project:

```sh
gcloud auth application-default login
gcloud auth application-default set-quota-project "$GOOGLE_CLOUD_PROJECT"
```

The quota-project command needs `serviceusage.services.use` on that project; ask for `roles/serviceusage.serviceUsageConsumer` if this permission is missing. Setting a quota project does not link a billing account or redeem credits. Changing the CLI's active account/project does not automatically change an existing ADC login. Do not print tokens or copy ADC files into the repository. [Local ADC setup](https://docs.cloud.google.com/docs/authentication/set-up-adc-local-dev-environment), [quota-project command](https://docs.cloud.google.com/sdk/gcloud/reference/auth/application-default/set-quota-project), [Service Usage permissions](https://docs.cloud.google.com/service-usage/docs/access-control).

**Configure this repository.** From the repository root, install the locked optional dependencies and export the settings. If using this prepared workspace's local uv binary, substitute `.tools/bin/uv` for `uv`.

```sh
uv sync --frozen --extra google --extra embeddings

export INTERVIEW_MODE=live
export INTERVIEWER_LLM_PROVIDER=google_vertex
export GOOGLE_CLOUD_LOCATION=global
export GEMINI_MODEL=gemini-3.5-flash
export EMBEDDING_BACKEND=sentence_transformers
export DATABASE_URL="sqlite:///$PWD/data/runtime/live-smoke.sqlite"
export CORPUS_RELEASE_MANIFEST="$PWD/data/releases/ms2-local-v2.json"

PYTHONPATH=src .venv/bin/python scripts/google_preflight.py \
  --release "$CORPUS_RELEASE_MANIFEST"
```

Use the team's actual reviewed release if it differs from `ms2-local-v2`; its manifest and matching snapshot subtree must both exist. The preflight command makes no network/model calls by default and does not read credential files. It checks configuration, dependency/CLI availability and the release's local files. It does not certify authentication, credit coverage, IAM, model access, or generation. To explicitly allow ADC refresh and read-only billing/API checks, rerun it with `--cloud-checks`. Tokens and raw credential/error bodies are never printed. Billing/API checks use the CLI identity; ADC refresh uses the ADC identity, so use the intended account for both.

After the project/billing checks and agreed test budget are satisfied, the following command **does make billable Gemini calls**. It verifies the frozen release, indexes it into the separate `live-smoke.sqlite` database, and runs Prepare → Start → Answer → Finish:

```sh
PYTHONPATH=src .venv/bin/python scripts/live_smoke.py \
  --release "$CORPUS_RELEASE_MANIFEST" \
  --output evidence/live_smoke-v2.json
```

Use a fresh output filename for each attempt. The smoke script refuses an existing path unless `--overwrite` is explicitly supplied; preserve failures for comparison. Inspect `passed`, `checks`, and the saved session. A successful integration run is not an assessment of interview quality or course-credit eligibility. To use the browser afterward, start `PYTHONPATH=src .venv/bin/uvicorn interviewer.api:app --host 127.0.0.1 --port 8000`, open `http://localhost:8000`, and create a new live session; browser preparation/answers also make billable calls.

No `OPENAI_API_KEY` is required. `.env` is loaded by Compose, not automatically by these shell commands. Do not put ADC files or service-account keys in the source tree. A failed live stage stays visible and can be retried after access is fixed; a missing pinned project requires a new session. Add `--extra postgres` and an appropriate `DATABASE_URL` only when moving this test to the team's PostgreSQL setup.

## Hosting choices

For a small class demo, a Compute Engine VM running the existing three-service Compose topology is the most direct adaptation of this repository: app, ingestion job, and PostgreSQL/pgvector with persistent volumes. This is an architectural recommendation, not a verified deployment. Use an attached service account with the necessary access for ADC. To include the optional adapter in the image, set these values in the VM's `.env` before building:

```dotenv
INTERVIEW_MODE=live
INTERVIEWER_LLM_PROVIDER=google_vertex
WITH_GOOGLE=true
GOOGLE_CLOUD_PROJECT=your-course-project-id
GOOGLE_CLOUD_LOCATION=global
GEMINI_MODEL=gemini-3.5-flash
```

Then run `docker compose up --build`. Compose still binds the app to VM loopback; use an SSH tunnel for a private demo. The repository has no production authentication. Publishing a shared service needs the team's access controls. Local host ADC is not automatically copied into a Docker container; an attached VM service account avoids adding credentials to the image.

Cloud Run is a possible next deployment layer, but the current Compose file is not a Cloud Run deployment definition:

- The image now listens on `0.0.0.0:$PORT`, defaulting to port 8000 locally. Cloud Run supplies `PORT`; its local filesystem is ephemeral. Do not use local SQLite or a database sidecar as durable application state. Give model calls/retries enough request time and account for embedding-model startup memory/downloads. [Cloud Run container contract](https://docs.cloud.google.com/run/docs/container-contract).
- Use an external PostgreSQL database such as Cloud SQL with pgvector, set `DATABASE_URL`, and configure service-account/network access. Cloud SQL documents pgvector support, but this repository's adapter still needs an end-to-end Cloud SQL test. [Cloud SQL vector support](https://docs.cloud.google.com/sql/docs/postgres/ai-overview), [Cloud Run connections](https://docs.cloud.google.com/sql/docs/postgres/connect-run).
- Run `python -m interviewer.ingest --collect` as a separate job against that database before serving interviews. Retain collected source snapshots in durable storage if needed for audit; the current filesystem collector does not implement a Cloud Storage adapter. Cloud Run jobs should exit after completion. [Cloud Run jobs contract](https://docs.cloud.google.com/run/docs/container-contract).
- Plan an embedding cache/image strategy, identity/access controls, secret injection, and database connection limits before scaling. These are integration tasks; no Terraform, GCP resources, public endpoint, or deployment was created here.

## What has been verified

Fake-client tests cover typed initialize/update/plan requests, pinned configuration, ADC client options, refusal/truncation/errors, no-thought output handling, lazy imports, and unchanged demo/OpenAI selection. The locked SDK accepts the request configuration locally. Run `.venv/bin/pytest tests/test_google_provider.py tests/test_providers.py -q`.

Real Google inference and local ADC/project access are now verified as described above. Course-credit eligibility/balance and a GCP-hosted deployment are not verified. Docker/Compose and PostgreSQL/pgvector remain unverified in this environment. Semantic embeddings with the pinned MiniLM model were verified locally on SQLite. See [verification](verification.md) for the complete project evidence and [integration](integration.md) for trimming or embedding this code in the team's workflow.

To repeat the real API check, reuse the local frozen corpus with
`scripts/live_smoke.py --release data/releases/ms2-local-v2.json`. Set a prepared
`DATABASE_URL`, provider/project/location and ADC first. The check now proceeds
through explicit Finish and verifies the saved report, frozen pre/post
evaluations, comparison, actual public-original retrieval and configured live
model metadata. Its artifact contains `session`, `checks` and `passed`, and an
incomplete run exits nonzero. No container or cloud hosting is necessary for
this first inference check. The [local runbook](local-demo.md) lists the required
project/access information and the subsequent teammate-owned VM verification.

## Using the two local browser instances

The scripted demo can run on port 8000 while a separate live instance runs on 8001. Set the Google environment above and use a dedicated database, then:

```sh
export DATABASE_URL="sqlite:///$PWD/data/runtime/live-smoke-access-20261019.sqlite"
PYTHONPATH=src .venv/bin/uvicorn interviewer.api:app --host 127.0.0.1 --port 8001
```

Open `http://127.0.0.1:8001/?new=1` for a new live interview. Select **Untimed** for the first demonstration: the legacy engine uses updater/planner calls, while `investigation_v1` also performs assessment, review and strategy stages with a variable call count. Timed mode includes processing latency. Inspect `/api/health` to verify `live` and `google_vertex`; seeing port 8000 does not mean Gemini is enabled. Opening saved graphs, strategy, replay and evaluations makes no additional model calls. The contrasting-answer launcher remains a separately labeled scripted demonstration and is unavailable in live mode.

Do not change a saved session's pinned runtime/prompts to retrofit a fix. Start a new session for revised prompts; retry an existing failed session only to resume its preserved stage under its original configuration. The live smoke uses a fixed synthetic answer that may not address the generated opening; inspect the actual question, contract and assessment, not only the execution check. An overall false result due solely to `public_original_retrieved` means the model chose not to exercise RAG in that run, not that generation failed.
