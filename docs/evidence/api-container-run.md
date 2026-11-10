# Evidence: the API container answering requests

Captured 2026-11-09 00:54 EST against the image built by `src/api-service/build.sh`,
running locally with `docker run --rm -p 8080:8080 accelerator-api:local`.

Once Cloud Run is deployed (MS3 step 13) the same three calls go to the public URL and
this file gets a second section. The requests are identical; only the host changes.

## The image
```
accelerator-api:local   519MB   built 53 seconds ago
```

## `GET /health` -- which model is loaded
```
$ curl localhost:8080/health
{
    "status": "ok",
    "model_loaded": true,
    "model_variant": "form",
    "n_features": 25
}
```

## `POST /applications` -- a founder submits, and is scored at once
```
$ curl -X POST localhost:8080/applications -H "content-type: application/json" -d @application.json
{
    "id": "ec4fa334-504e-4d49-9aba-ad543de459cf",
    "venture_name": "Solar Kiosk Collective",
    "score": 43,
    "model_version": "form",
    "created_at": "2026-11-09T05:54:29.033219"
}
```

## `GET /applications?limit=5` -- the reviewer's queue, ranked
```
$ curl "localhost:8080/applications?limit=5"
[
    {
        "rank": 1,
        "id": "00a85392-7221-4ea3-a6e3-6fd13a4042b8",
        "venture_name": "Seed Share Trust",
        "score": 66,
        "created_at": "2026-11-09T05:54:28.886846"
    },
    {
        "rank": 2,
        "id": "22d0c093-14f0-41f9-af02-fcc58a8b72b7",
        "venture_name": "Solar Kiosk Collective",
        "score": 43,
        "created_at": "2026-11-09T05:54:11.609267"
    },
    {
        "rank": 3,
        "id": "ec4fa334-504e-4d49-9aba-ad543de459cf",
        "venture_name": "Solar Kiosk Collective",
        "score": 43,
        "created_at": "2026-11-09T05:54:29.033219"
    },
    {
        "rank": 4,
        "id": "9fb861e6-0904-4c15-ae56-08f5b95425da",
        "venture_name": "Clinic Records Co",
        "score": 41,
        "created_at": "2026-11-09T05:54:28.835303"
    }
]
```

## What this run shows, and the problem in it

Read the scores above against the applications that produced them:

| venture | revenue | staff | ROI reported | score |
|---|---|---|---|---|
| Seed Share Trust -- nonprofit | $0 | 1 | Not applicable (nonprofit) | 66 |
| Solar Kiosk Collective | $48k | 4 FT + 6 PT | 0% - 5% | 43 |
| Clinic Records Co | $320k | 19 | More than 20% | 41 |

The $0-revenue nonprofit outranks the $320k venture with nineteen staff. That is not a bug in
this service -- it is the label doing exactly what it was written to do. `label = grew AND
(profitable OR nonprofit)` waives the profitability condition for nonprofits, so they clear a
lower bar by construction: 50.2% positive against 37.8% for for-profits.

See [model-findings.md](model-findings.md) section 4 for the mechanism and three options.
