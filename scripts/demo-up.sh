#!/usr/bin/env bash
# Bring the whole application up locally, with no Google Cloud at all.
#
# `docker compose up --build` is the documented way to run this project, and it
# is the right one when the pipeline needs to run. But it starts with
# data-collector, which asks the bucket how big the GALI file is before deciding
# whether to download it -- so it needs credentials even when the file is
# already on disk. That is a bad first command to type in front of an audience.
#
# This script skips the three pipeline stages and starts only the long-running
# services, against the data and the model already in ./data. Nothing here
# touches the network except pulling base images the first time.
#
#   ./scripts/demo-up.sh          start everything, wait until it answers
#   ./scripts/demo-up.sh down     stop it, keep the database
#   ./scripts/demo-up.sh reset    stop it and wipe the database too
set -euo pipefail
cd "$(dirname "$0")/.."

case "${1:-up}" in
  down)  docker compose stop frontend-app api-service app db; exit 0 ;;
  reset) docker compose down -v; exit 0 ;;
  up)    ;;
  *)     echo "usage: $0 [up|down|reset]" >&2; exit 2 ;;
esac

# A clean clone has no ./data at all, so seed the model from the copy that
# ships in the repo. A model produced by an actual training run is always
# preferred -- it is the one whose provenance you can trace -- so this only
# fills a gap, never overwrites.
#
# data/processed is deliberately NOT required: nothing in the serving path
# reads it. Only data-processor writes it and model-training reads it, and
# this script runs neither. Demanding it here turned a working demo into a
# dead end on any machine without the licensed dataset.
if [ ! -e data/models/form/model.joblib ]; then
  if [ ! -e demo/model/form/model.joblib ]; then
    echo "missing: data/models/form/model.joblib, and no demo/model to fall back on" >&2
    echo "Run the pipeline to produce one:  docker compose up --build" >&2
    exit 1
  fi
  echo "==> no trained model on disk; using the one that ships in demo/model"
  mkdir -p data/models/form
  cp demo/model/form/model.joblib demo/model/form/metrics.json data/models/form/
fi

echo "==> database and interview service"
# `app` pulls in db and ingest through its own depends_on. ingest re-fetches its
# public sources and tolerates one being unreachable; nothing here is GCP.
docker compose up -d --build db app

echo "==> api service and front end"
# --no-deps is the whole point: without it Compose insists on running
# data-collector -> data-processor -> model-training first.
docker compose up -d --build --no-deps api-service frontend-app

# The front end answers as soon as nginx starts, which is before the API has
# loaded the model -- so waiting on :3000 alone reports success too early.
# Wait for the API through the proxy, which is the path the browser takes and
# therefore the only one worth believing.
echo "==> waiting for the API to load the model and answer through the proxy"
ready=""
for _ in $(seq 1 90); do
  if curl -fs http://localhost:3000/api/health 2>/dev/null | grep -q '"model_loaded":true'; then
    ready=yes; break
  fi
  sleep 2
done
if [ -z "$ready" ]; then
  echo "" >&2
  echo "The API did not come up. What it said:" >&2
  docker compose logs --tail=20 api-service >&2
  exit 1
fi

echo ""
curl -fs http://localhost:3000/healthz > /dev/null \
  && echo "  front end      http://localhost:3000   (founder: /apply, reviewer: /review)" \
  || { echo "  front end      NOT ANSWERING on :3000" >&2; exit 1; }
curl -fs http://localhost:9000/health | grep -q '"status":"ok"' \
  && echo "  application API  http://localhost:9000/docs" \
  || echo "  application API  NOT ANSWERING on :9000" >&2
echo "  interview service http://localhost:8000"
echo ""
echo "Through the front end's proxy, which is the path the browser uses:"
curl -fs http://localhost:3000/api/health || echo "  proxy NOT working" >&2
echo ""
