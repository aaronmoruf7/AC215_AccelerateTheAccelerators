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
The request used existing application-default credentials; no credential values are included here.
It started no jobs or model calls. The metadata does not independently link this pipeline to a
particular W&B run, metric file, source revision or deployed model digest. Those provenance links
remain unverified by this check. A successful `evaluate` task also does not prove deployment gating:
its boolean output is not consumed by a conditional deployment step in the current pipeline.
