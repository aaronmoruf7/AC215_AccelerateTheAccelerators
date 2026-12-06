#!/usr/bin/env bash
# Deploy the application API to Cloud Run, with its data in Cloud SQL.
#
#     ./scripts/deploy-api.sh            # first time: set up, then build, push, deploy
#     ./scripts/deploy-api.sh deploy     # after a retrain: build, push, deploy
#     ./scripts/deploy-api.sh setup      # only the one-time infrastructure
#
# Every setup step checks before it creates, so running the whole thing twice is
# safe -- the second run just redeploys.
#
# Why Cloud SQL and not the SQLite default: Cloud Run throws containers away and
# starts new ones whenever it likes. A SQLite file inside the container goes with
# it, and every submitted application disappears. It would demo fine and be broken.
#
# What setup creates, once, all in ac215-aaron / us-east1:
#
#   Cloud SQL        accelerator-db       Postgres 17, db-f1-micro
#                                         database `interviewer`, user `interviewer`
#                                         (shared with the interview service, as locally)
#   Secret Manager   accelerator-db-password   the generated password, on its own
#                    api-database-url          the DATABASE_URL the API reads
#   Service account  api-service@ac215-aaron.iam.gserviceaccount.com
#                    roles/cloudsql.client, and secretAccessor on api-database-url
#                    only. Nothing else: the model is baked into the image, so the
#                    service reads nothing from the bucket.
#
# The password is generated here and goes straight into Secret Manager. It is
# never written to a file, never printed, and never in this repo.
#
# Needs: gcloud auth login, Docker running, and a trained model in
# data/models/form (see src/api-service/build.sh for how to train one).
set -euo pipefail

# Pinned, not read from GOOGLE_CLOUD_PROJECT -- see scripts/push-images.sh for the
# time that variable pointed somewhere else and nearly cost us. Override with
# AC215_PROJECT, which nothing sets by accident.
PROJECT="${AC215_PROJECT:-ac215-aaron}"
REGION="${GOOGLE_CLOUD_REGION:-us-east1}"
REPO="${ARTIFACT_REPO:-accelerator}"

SERVICE=api-service
INSTANCE=accelerator-db
DB_NAME=interviewer
DB_USER=interviewer
PASSWORD_SECRET=accelerator-db-password
URL_SECRET=api-database-url
SA_NAME=api-service
SA="$SA_NAME@$PROJECT.iam.gserviceaccount.com"

# The interview backend. It is deliberately private -- anonymous requests to it
# return 403 -- and this API is the public front door that calls it with a Google
# identity token. INTERVIEW_AUTH_MODE=iam makes the gateway mint that token, and
# the audience must be the receiving service's bare HTTPS URL. Without these the
# gateway falls back to http://localhost:8002, cannot reach anything, and every
# interview comes back "interview_unavailable" while still saving the link.
INTERVIEW_SERVICE=interview-ms3-preview
INTERVIEW_URL="${INTERVIEW_SERVICE_URL:-https://interview-ms3-preview-hiv6rq5i5a-ue.a.run.app}"
CONNECTION="$PROJECT:$REGION:$INSTANCE"
HOST="$REGION-docker.pkg.dev"
IMAGE="$HOST/$PROJECT/$REPO/$SERVICE"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

PHASE="${1:-all}"
case "$PHASE" in
  all|setup|deploy) ;;
  *) echo "usage: $0 [all|setup|deploy]" >&2; exit 2 ;;
esac

g() { gcloud --project="$PROJECT" --quiet "$@"; }

# IAM changes this account was not allowed to make, saved for a project owner.
# roles/editor can create every resource here but cannot change who may use them,
# so on a team where only one person is Owner, three grants go through them.
NEEDS_OWNER=()

# Make an IAM change, or save it for an owner if this account is not allowed to.
grant() {
  local out n
  for n in 1 2 3 4 5 6; do
    if out="$(g "$@" 2>&1)"; then return 0; fi
    if grep -q "setIamPolicy\|PERMISSION_DENIED" <<<"$out"; then
      NEEDS_OWNER+=("gcloud --project=$PROJECT $*")
      return 0
    fi
    # A new service account takes a few seconds to become visible to IAM, and a
    # binding made in that window fails with "does not exist".
    echo "   not ready yet, retrying in 10s ($n/6)"
    sleep 10
  done
  echo "$out" >&2
  return 1
}

# ensure_role ROLE MEMBER GROUP RESOURCE [flags]
#   e.g. ensure_role roles/run.invoker allUsers "run services" api-service --region=us-east1
# Checks the policy first, so a rerun does not ask an owner for a grant that is
# already there.
ensure_role() {
  local role="$1" member="$2" group="$3" resource="$4"
  shift 4
  # shellcheck disable=SC2086  # $group is two words for "run services", on purpose
  if g $group get-iam-policy "$resource" "$@" --flatten='bindings[].members' \
       --format='value(bindings.role,bindings.members)' 2>/dev/null \
     | awk -v r="$role" -v m="$member" '$1 == r && $2 == m { f = 1 } END { exit !f }'; then
    echo "   $member has $role"
    return 0
  fi
  # A project policy may hold conditional bindings, and gcloud then refuses to
  # add one without being told which condition. These have none.
  if [[ "$group" == projects ]]; then set -- "$@" --condition=None; fi
  # shellcheck disable=SC2086
  grant $group add-iam-policy-binding "$resource" "$@" --member="$member" --role="$role"
}

owner_report() {
  [[ ${#NEEDS_OWNER[@]} -eq 0 ]] && return 0
  echo
  echo "!! $(gcloud config get-value account 2>/dev/null) is not allowed to change IAM in $PROJECT."
  echo "!! A project owner needs to run these once:"
  echo
  printf '   %s\n' "${NEEDS_OWNER[@]}"
  echo
  echo "!! then run: ./scripts/deploy-api.sh deploy"
  return 1
}

# The value goes in on stdin: never on a command line, never on disk.
put_secret() {
  local name="$1" value="$2"
  if g secrets describe "$name" >/dev/null 2>&1; then
    printf '%s' "$value" | g secrets versions add "$name" --data-file=- >/dev/null
  else
    printf '%s' "$value" | g secrets create "$name" --replication-policy=automatic --data-file=- >/dev/null
  fi
}

setup() {
  echo "== APIs"
  g services enable run.googleapis.com sqladmin.googleapis.com \
    secretmanager.googleapis.com artifactregistry.googleapis.com

  echo "== Cloud SQL instance $INSTANCE"
  if g sql instances describe "$INSTANCE" >/dev/null 2>&1; then
    echo "   exists"
  else
    echo "   creating -- this takes 5 to 10 minutes"
    # Postgres 16 and later default to the Enterprise Plus edition, which has no
    # shared-core machines. db-f1-micro needs plain Enterprise.
    # --async and then wait ourselves: gcloud's own wait gives up before a slow
    # create finishes, and the next step needs the instance to exist.
    g sql instances create "$INSTANCE" \
      --database-version=POSTGRES_17 --edition=enterprise --tier=db-f1-micro \
      --region="$REGION" --storage-size=10 --storage-auto-increase --async >/dev/null
  fi
  until [[ "$(g sql instances describe "$INSTANCE" --format='value(state)')" == RUNNABLE ]]; do
    echo "   waiting for $INSTANCE to be RUNNABLE"
    sleep 20
  done

  g sql databases describe "$DB_NAME" --instance="$INSTANCE" >/dev/null 2>&1 \
    || g sql databases create "$DB_NAME" --instance="$INSTANCE"

  echo "== database user and secrets"
  if g secrets describe "$URL_SECRET" >/dev/null 2>&1; then
    echo "   $URL_SECRET exists -- keeping the current password"
  else
    # Hex, so nothing in it needs escaping inside a URL.
    local password users
    password="$(openssl rand -hex 24)"
    users="$(g sql users list --instance="$INSTANCE" --format='value(name)')"
    if grep -qx "$DB_USER" <<<"$users"; then
      g sql users set-password "$DB_USER" --instance="$INSTANCE" --password="$password" >/dev/null
    else
      g sql users create "$DB_USER" --instance="$INSTANCE" --password="$password" >/dev/null
    fi
    put_secret "$PASSWORD_SECRET" "$password"
    # The unix-socket form. Cloud Run mounts the instance at /cloudsql/<connection
    # name> when the service is deployed with --add-cloudsql-instances, so there is
    # no host, no port, and no public IP allow-list to maintain.
    put_secret "$URL_SECRET" \
      "postgresql+psycopg://$DB_USER:$password@/$DB_NAME?host=/cloudsql/$CONNECTION"
    unset password
    echo "   generated a password; stored as $PASSWORD_SECRET and $URL_SECRET"
  fi

  echo "== service account $SA"
  g iam service-accounts describe "$SA" >/dev/null 2>&1 \
    || g iam service-accounts create "$SA_NAME" \
         --display-name="Application API on Cloud Run"
  ensure_role roles/cloudsql.client "serviceAccount:$SA" projects "$PROJECT"
  ensure_role roles/secretmanager.secretAccessor "serviceAccount:$SA" secrets "$URL_SECRET"

  echo "== Artifact Registry repository $REPO"
  g artifacts repositories describe "$REPO" --location="$REGION" >/dev/null 2>&1 \
    || g artifacts repositories create "$REPO" \
         --repository-format=docker --location="$REGION" \
         --description="Container images for the accelerator ranking tool"
}

deploy() {
  # A dated tag as well as :latest, so every Cloud Run revision names the exact
  # image it runs. Rolling back the image rolls back the model with it.
  local tag url
  tag="$(date -u +%Y%m%d-%H%M%S)"

  echo "== build $IMAGE:$tag"
  gcloud auth configure-docker "$HOST" --quiet
  PLATFORM=linux/amd64 TAG="$IMAGE:$tag" "$ROOT/src/api-service/build.sh"
  docker tag "$IMAGE:$tag" "$IMAGE:latest"

  echo "== push"
  docker push "$IMAGE:$tag"
  docker push "$IMAGE:latest"

  echo "== deploy $SERVICE"
  # Settings changed from Cloud Run's defaults, and why:
  #   --memory=1Gi        scikit-learn + pandas + the model sit near the 512Mi default
  #   --max-instances=2   db-f1-micro allows about 25 connections, shared with the
  #                       interview service; each instance may pool up to 15
  # Everything else is default: 1 CPU, concurrency 80, min instances 0 (so a
  # request after an idle period waits for a cold start; see README).
  g run deploy "$SERVICE" \
    --image="$IMAGE:$tag" \
    --region="$REGION" \
    --service-account="$SA" \
    --add-cloudsql-instances="$CONNECTION" \
    --set-secrets="DATABASE_URL=$URL_SECRET:latest" \
    --set-env-vars="INTERVIEW_SERVICE_URL=$INTERVIEW_URL,INTERVIEW_AUTH_MODE=iam,INTERVIEW_TOKEN_AUDIENCE=$INTERVIEW_URL" \
    --memory=1Gi \
    --max-instances=2 \
    || DEPLOY_STATUS=$?

  # Public, so the teaching staff can call it without a Google account. Done as
  # its own step rather than --allow-unauthenticated so that it is checked on
  # every run, and so that it still happens when the deploy above failed only
  # because the service account was not yet allowed to read the secret: the
  # service exists by then, and an owner can make every grant in one sitting.
  echo "== public access"
  ensure_role roles/run.invoker allUsers "run services" "$SERVICE" --region="$REGION"

  if [[ $DEPLOY_STATUS -ne 0 ]]; then
    echo "deploy failed (exit $DEPLOY_STATUS)" >&2
    return 0
  fi
  url="$(g run services describe "$SERVICE" --region="$REGION" --format='value(status.url)')"
  echo
  echo "deployed $IMAGE:$tag"
  echo "url:      $url"
  echo "check it: curl $url/health"
}

echo "project $PROJECT   region $REGION   service $SERVICE"
# Not `deploy || ...`: bash switches off `set -e` inside a function called that
# way, and a failed build would then carry on and push nothing.
DEPLOY_STATUS=0
if [[ "$PHASE" != deploy ]]; then setup; fi
if [[ "$PHASE" != setup ]]; then deploy; fi
owner_report || DEPLOY_STATUS=1
exit "$DEPLOY_STATUS"
