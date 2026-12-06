# Kubernetes deployment

Three services on GKE, one public address.

```
                    internet
                       │
                       ▼
        ┌──────────────────────────────┐
        │  Service frontend-app        │  LoadBalancer, a real public IP
        │  type: LoadBalancer :80      │
        └──────────────┬───────────────┘
                       ▼
        ┌──────────────────────────────┐
        │  frontend-app   ×2           │  nginx: serves the pages,
        │                              │  proxies /api/ onward
        └──────────────┬───────────────┘
                       │  http://api-service:8080
                       ▼
        ┌──────────────────────────────┐
        │  api-service    ×2           │  scoring, queue, decisions
        │  + cloud-sql-proxy sidecar   │
        └──────────────┬───────────────┘
                       │  http://interview-service:8000
                       ▼
        ┌──────────────────────────────┐
        │  interview-service  ×1       │  ClusterIP only: no public
        │  + cloud-sql-proxy sidecar   │  address at all
        └──────────────┬───────────────┘
                       │
                       ▼          both sidecars, Workload Identity
              Cloud SQL  accelerator-db
              databases: interviewer, interview_ms3_preview
```

The browser only ever talks to the front end. The API and the interview service
are `ClusterIP` services, so neither has an address outside the cluster — which
is the same rule the interview service already enforces on Cloud Run by
returning 403 to anonymous requests, expressed as network topology instead.

## It is running

```
public URL   http://34.23.98.253
founder      http://34.23.98.253/apply
reviewer     http://34.23.98.253/review
```

`api-service` and `interview-service` have no external address at all —
`kubectl get svc -n accelerator` shows `<none>` for both.

## Deploy it

```bash
./k8s/setup.sh                      # once: credentials, IAM, secrets, ConfigMap
./k8s/deploy.sh --build-frontend    # first time: the front-end image is not in the registry yet
./k8s/deploy.sh                     # after that
```

`deploy.sh` waits for all three rollouts and then checks
`http://<ip>/api/health` for `model_loaded:true` through the front end's own
proxy, which is the path a browser takes. It prints the founder and reviewer
URLs when that passes, and the command to read the API logs when it does not.

## The three things that are different from Cloud Run

**Cloud SQL.** Cloud Run takes `--add-cloudsql-instances` and mounts a unix
socket. Kubernetes has no equivalent, so each pod that needs the database runs a
`cloud-sql-proxy` sidecar listening on `127.0.0.1:5432`. The URLs in Secret
Manager are in the socket form Cloud Run needs, so `setup.sh` rewrites them to
TCP before creating the Kubernetes secrets. The two forms are not
interchangeable, and getting this wrong produces a pod that starts and then
fails on the first query.

**Credentials.** No key files. The Kubernetes service account
`accelerator/accelerator-app` is bound to the Google service account
`gke-accelerator@ac215-aaron` by Workload Identity, so the sidecars ask the
metadata server for a token and get one because of *where they are running*.
Nothing to rotate, nothing that can be committed by accident.

**DNS for the nginx proxy.** nginx resolves a literal upstream name once at
start-up and refuses to boot if it is not up yet, so the config holds the
upstream in a variable — which then needs a `resolver`. Under Compose that is
Docker's embedded DNS at `127.0.0.11`; here it is kube-dns, whose address is
assigned when the cluster is built. `setup.sh` discovers it and writes it into
the `frontend-config` ConfigMap.

That has a second half which cost an hour to find. `API_UPSTREAM` must be the
**fully qualified** service name,
`http://api-service.accelerator.svc.cluster.local:8080`, not `http://api-service:8080`.
nginx's resolver does not read the search domains in `/etc/resolv.conf`, so
every other client in the pod can reach the short name while nginx alone asks
kube-dns for a bare `api-service` and gets back:

```
[error] api-service could not be resolved (3: Host not found)
```

The symptom is the confusing part: the pages serve with 200 and only `/api/`
returns 502, so the front end looks healthy and the API looks down.

## Scaling

The front end is the deployment to scale: each replica is tens of megabytes, so
it can go up and come back down without the cluster running out of room. The
interview service cannot — it loads an embedding model and is the reason the
nodes are sized the way they are.

```bash
kubectl scale deployment/frontend-app -n accelerator --replicas=5
kubectl get pods -n accelerator -l app=frontend-app
kubectl scale deployment/frontend-app -n accelerator --replicas=2
```

See `docs/evidence/kubernetes-scaling.md` for the recorded demonstration.

## The cluster

```
name       accelerator
zone       us-east1-b        zonal, so GKE's free tier covers the management fee
nodes      2 × e2-standard-2 about $3.20/day
identity   workload identity enabled at creation
```

**Why not `e2-medium`.** That was the first attempt and nothing would schedule
on it: `0/2 nodes are available: 2 Insufficient cpu, 2 Insufficient memory`. An
`e2-medium` offers 940m of allocatable CPU, and GKE's own system pods — kube-dns,
metrics-server, the logging and metrics agents — already request 736m and 834m
of it on the two nodes. There was never room for an application. `e2-standard-2`
gives 1930m allocatable, which leaves about half of each node free.

Created with:

```bash
gcloud container clusters create accelerator \
  --project=ac215-aaron --zone=us-east1-b \
  --num-nodes=2 --machine-type=e2-medium --disk-size=32 \
  --workload-pool=ac215-aaron.svc.id.goog \
  --release-channel=regular --no-enable-basic-auth
```

Teardown is one command, because everything is in one namespace:

```bash
kubectl delete namespace accelerator
gcloud container clusters delete accelerator --zone=us-east1-b --project=ac215-aaron
```

## Known gaps

- **HTTP, not HTTPS.** The public address is a bare IP. A managed certificate
  needs a domain name, which we do not own.
- **The interview service runs in demo mode** (`INTERVIEW_MODE: demo`), as it
  does on Cloud Run today. Its questions are templates and one contains the word
  "illustrative". Decide this before the showcase.
- **No authentication.** `/apply` and `/review` are separated by route, not by a
  role check. Nothing links a founder to the reviewer address, but nothing stops
  someone who types it.
- **The api-service image carries the model baked in**, staged from local disk
  by `src/api-service/build.sh`. Until that becomes a pull from the W&B
  artifact, the image tag identifies the model but does not prove which training
  run produced it.
