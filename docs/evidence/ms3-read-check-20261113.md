# MS3 read-check: deployed response and pipeline status

Checked 13 November 2026. These are read-only observations, not a new deployment, training run,
interview or model-quality evaluation. The repository baseline was `aacdf8238027364b369eebcbe8e1655294b7b702`.

## Deployed service response

![Actual public Swagger GET /health execution, HTTP 200 and response body](api-health-response-20261113.png)

- Page: https://api-service-117015234674.us-east1.run.app/docs
- Request: `GET https://api-service-117015234674.us-east1.run.app/health`
- Captured: **2026-11-13 13:29:31 UTC (08:29:31 EST)**.
- Response: **HTTP 200**, `{"status":"ok","model_loaded":true,"model_variant":"form","n_features":25}`.
- Method: headless Chrome with Playwright opened the real Swagger page, expanded `GET /health`,
  clicked **Try it out** and **Execute**, and captured the operation panel. All non-GET browser
  requests were blocked; none were attempted. No response substitution or rendered-content
  replacement was used. No credentials were required, displayed or committed.
- PNG SHA-256: `9333d33340ebc7055fe9f59383a1fc5d2778826b86dd9f65a7580278412da101`.

The image shows a service response, rather than only a Cloud Run console configuration page.
It verifies reachability and the health endpoint's loaded-model report at that time. It does not
prove prediction quality, identify the model artifact by digest, test persistence, or exercise the
private interview backend. Earlier prediction, restart and end-to-end checks remain in
[cloud-run-deploy.md](cloud-run-deploy.md) and [cloud-end-to-end.md](cloud-end-to-end.md).

## Vertex pipeline metadata

A separate authenticated, read-only Vertex REST metadata request on 13 November inspected:

`projects/117015234674/locations/us-east1/pipelineJobs/accelerator-ranker-20261111212709`

| Saved item | State | Start (UTC, 12 November) | End (UTC, 12 November) |
|---|---|---|---|
| Pipeline | `PIPELINE_STATE_SUCCEEDED` | 02:27:11.611055 | 02:33:11.975711 |
| `process` | `SUCCEEDED` | 02:27:12.518927 | 02:30:26.598145 |
| `train` | `SUCCEEDED` | 02:30:27.113531 | 02:32:09.547190 |
| `evaluate` | `SUCCEEDED` | 02:32:10.027755 | 02:33:11.792587 |

This corroborates the saved pipeline execution shown in [vertex-pipeline-run.jpg](vertex-pipeline-run.jpg).
The requests used existing application-default credentials; no credential values are included here.
They started no jobs or model calls.

### Training artifact cross-check

A further read-only check at **2026-11-13 13:46:22 UTC** followed the pipeline's recorded `train`
output (`system.Model` artifact `8226208670828128071`) to:

```text
gs://ac215-accelerator-data/pipeline-root/117015234674/accelerator-ranker-20261111212709/train_-4146750860833062912/model/form/metrics.json
```

That object returned HTTP 200. All metric values it reports match the committed
[metrics-form.json](metrics-form.json), including test AUC **0.7138**, train AUC **0.7929**,
6,019 training rows, 2,982 test rows, 25 features, hyperparameters and precision/lift values.
The JSON files are not identical: their `provenance` differs, and the committed file also contains
local explanatory `why` and `dropped_features` fields absent from the fetched object.
The fetched metrics response SHA-256 is
`2993284b507805d4e3442316fcecde3e5b827c9c2966086ac409354d1537b33b`.

The pipeline also identifies training CustomJob `4963423292846243840`. Reading that job confirmed
`JOB_STATE_SUCCEEDED`, an `e2-standard-4` worker and execution from **2026-11-12 02:31:28 to
02:32:07 UTC**. The evaluation task consumed the same model artifact and recorded boolean `true`
against `minimum_auc=0.65`. This links the documented metrics to an actual completed Vertex
training run, rather than only a local training result.

A read-only Cloud Logging query for this CustomJob (checked at **13:47:02 UTC** on 13 November)
found an explicit worker message that **W&B tracking was skipped because `WANDB_API_KEY` was
absent**. The existing W&B runs screenshot therefore documents separate experiments, not tracking
of this Vertex pipeline training execution. No secret value was read or recorded.

Remaining provenance limits: the training job records the mutable image tag
`model-training:latest`; its metrics record has null Git commit/branch. These checks do not
establish the exact training image digest/source revision or the identity of the model artifact
baked into the deployed API. A successful `evaluate` task and its `true` output
also do not establish deployment enforcement: the current pipeline has no conditional deployment
step consuming that boolean.
