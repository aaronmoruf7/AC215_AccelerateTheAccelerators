# Environment setup

Two environments: Docker locally for development, and a VM on Google Cloud.
Everything below has been run and verified on 2026-10-18.

## Local

Docker Desktop on macOS (Apple Silicon).

```bash
docker --version          # Docker version 29.7.2
docker run --rm hello-world
docker run --rm python:3.12-slim python -c "import sys; print(sys.version)"
```

## Google Cloud

**Project:** `ac215-aaron` (project number 117015234674)
**Billing:** account `0128FB-D21AB4-6A4821`, a Google Cloud free trial ($300, expires 3 March 2027).
Until 2 December 2026 this was the course's education credit, account `01722D-4477F6-BEB884`, which
ran out and closed.
**Budget alert:** $100/month, notifying at 25% / 50% / 90% / 100%. It measures **gross** spend —
promotional credits are deliberately excluded from the scope, because a budget that subtracts the
credit reads $0 until the credit is gone and so never warns you.

### Install and authenticate

```bash
brew install --cask gcloud-cli
gcloud auth login
gcloud config set project ac215-aaron
```

### APIs enabled

`compute` · `run` · `aiplatform` · `artifactregistry` · `storage`

```bash
gcloud services enable compute.googleapis.com run.googleapis.com \
  aiplatform.googleapis.com artifactregistry.googleapis.com
```

### The VM

Container-Optimized OS, which ships with Docker already installed.

```bash
gcloud compute instances create ac215-dev \
  --project=ac215-aaron --zone=us-east1-b --machine-type=e2-medium \
  --image-family=cos-stable --image-project=cos-cloud \
  --boot-disk-size=50GB --boot-disk-type=pd-balanced \
  --scopes=cloud-platform --labels=course=ac215,purpose=milestone2
```

Connect and run a container:

```bash
gcloud compute ssh ac215-dev --zone=us-east1-b
docker run --rm hello-world
```

Docker on the VM is 27.5.1.

### ⚠️ Stop the VM when you are not using it

An `e2-medium` left running costs roughly $25/month against the credits.

```bash
gcloud compute instances stop  ac215-dev --zone=us-east1-b
gcloud compute instances start ac215-dev --zone=us-east1-b
```

## How containers get cloud credentials

**No key file is stored anywhere.** The VM is created with `--scopes=cloud-platform` and has a
service account attached to it. Any container running on that VM can ask the machine's own metadata
server who it is, and receive a token that expires after about an hour.

```bash
docker run --rm curlimages/curl:8.11.1 -s -H "Metadata-Flavor: Google" \
  http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/email
# -> 117015234674-compute@developer.gserviceaccount.com

docker run --rm curlimages/curl:8.11.1 -s -H "Metadata-Flavor: Google" \
  http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/token
# -> {"access_token":"ya29...","expires_in":3599,...}
```

That address only resolves inside Google Cloud. The Google client libraries call it automatically, so
application code never handles a credential.

Running the same containers **locally** is different: a laptop is not a machine Google recognises, so
local runs mount a service account key file and point `GOOGLE_APPLICATION_CREDENTIALS` at it. The key
file lives outside the repository and is listed in `.gitignore`.

⚠️ The VM currently uses the project's **default** service account, whose permissions are wider than
this project needs. Replace it with a service account scoped to just the buckets we use before MS5.
