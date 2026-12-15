# Scaling the front end up and down on GKE

Recorded 2026-12-15 05:11 UTC against the `accelerator` cluster (`us-east1-b`, namespace
`accelerator`). The front end is scaled because it is the public service. The interview service
is private (ClusterIP, anonymous requests get 403) and deliberately single-replica.

To rerun it, connect once, then use the commands below as they are:

```bash
gcloud container clusters get-credentials accelerator --zone us-east1-b --project ac215-aaron
```

## Before: two replicas

```
$ kubectl get deployment frontend-app -n accelerator
NAME           READY   UP-TO-DATE   AVAILABLE   AGE
frontend-app   2/2     2            2           9d
```

## Scale up to four

```
$ kubectl scale deployment/frontend-app -n accelerator --replicas=4
deployment.apps/frontend-app scaled

$ kubectl rollout status deployment/frontend-app -n accelerator --timeout=180s
Waiting for deployment "frontend-app" rollout to finish: 2 of 4 updated replicas are available...
Waiting for deployment "frontend-app" rollout to finish: 3 of 4 updated replicas are available...
deployment "frontend-app" successfully rolled out

$ kubectl get deployment frontend-app -n accelerator
NAME           READY   UP-TO-DATE   AVAILABLE   AGE
frontend-app   4/4     4            4           9d

$ kubectl get pods -n accelerator -l app=frontend-app -o wide
NAME                            READY   STATUS    RESTARTS   AGE     IP           NODE
frontend-app-85c6d8bc8d-cjkqv   1/1     Running   0          3m56s   10.32.1.17   gke-accelerator-main-94179b0b-a2eg
frontend-app-85c6d8bc8d-dzcp4   1/1     Running   0          4m      10.32.0.22   gke-accelerator-main-94179b0b-j3i1
frontend-app-85c6d8bc8d-hl68d   1/1     Running   0          12s     10.32.1.18   gke-accelerator-main-94179b0b-a2eg
frontend-app-85c6d8bc8d-nlp6f   1/1     Running   0          12s     10.32.0.23   gke-accelerator-main-94179b0b-j3i1

$ curl -s -o /dev/null -w '%{http_code}\n' http://34.23.98.253/
200
```

Two new pods were ready within about 12 seconds. The scheduler placed them on both nodes, two on
each. The site kept answering throughout.

## Scale back down to two

```
$ kubectl scale deployment/frontend-app -n accelerator --replicas=2
deployment.apps/frontend-app scaled

$ kubectl rollout status deployment/frontend-app -n accelerator --timeout=180s
deployment "frontend-app" successfully rolled out

$ kubectl get deployment frontend-app -n accelerator
NAME           READY   UP-TO-DATE   AVAILABLE   AGE
frontend-app   2/2     2            2           9d

$ kubectl get pods -n accelerator -l app=frontend-app
NAME                            READY   STATUS      RESTARTS   AGE
frontend-app-85c6d8bc8d-cjkqv   1/1     Running     0          3m57s
frontend-app-85c6d8bc8d-dzcp4   1/1     Running     0          4m1s
frontend-app-85c6d8bc8d-hl68d   0/1     Completed   0          13s
frontend-app-85c6d8bc8d-nlp6f   0/1     Completed   0          13s

$ curl -s -o /dev/null -w '%{http_code}\n' http://34.23.98.253/
200
```

Kubernetes removed the two newest pods and kept the two original ones. `Completed` is those two
pods shutting down; seconds later they are gone.

## The scaling events, from Kubernetes itself

```
$ kubectl describe deployment frontend-app -n accelerator
...
Replicas:               2 desired | 2 updated | 2 total | 2 available | 0 unavailable
...
Events:
  Type    Reason             Age   From                   Message
  Normal  ScalingReplicaSet  14s   deployment-controller  Scaled up replica set frontend-app-85c6d8bc8d from 2 to 4
  Normal  ScalingReplicaSet  2s    deployment-controller  Scaled down replica set frontend-app-85c6d8bc8d from 4 to 2

$ kubectl get events -n accelerator --field-selector involvedObject.kind=ReplicaSet --sort-by=.lastTimestamp
LAST SEEN   TYPE     REASON             OBJECT                              MESSAGE
13s         Normal   SuccessfulCreate   replicaset/frontend-app-85c6d8bc8d  Created pod: frontend-app-85c6d8bc8d-hl68d
13s         Normal   SuccessfulCreate   replicaset/frontend-app-85c6d8bc8d  Created pod: frontend-app-85c6d8bc8d-nlp6f
1s          Normal   SuccessfulDelete   replicaset/frontend-app-85c6d8bc8d  Deleted pod: frontend-app-85c6d8bc8d-nlp6f
1s          Normal   SuccessfulDelete   replicaset/frontend-app-85c6d8bc8d  Deleted pod: frontend-app-85c6d8bc8d-hl68d
```

The deployment controller logged both directions: 2 → 4, then 4 → 2. The cluster finished where it
started, at the two replicas `k8s/` declares, so the next deploy changes nothing.

Note: `kubectl` against GKE needs `gke-gcloud-auth-plugin`
(`gcloud components install gke-gcloud-auth-plugin`). With a Homebrew install of gcloud it lands in
`/opt/homebrew/share/google-cloud-sdk/bin`, which may need adding to `PATH`.
