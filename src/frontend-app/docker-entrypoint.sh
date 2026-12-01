#!/bin/sh
# Where the backends live is a deploy-time fact, not a build-time one: the same
# image runs against Compose now and against Cloud Run in Milestone 5. So the
# proxy targets are substituted into the nginx config at start, and the browser
# config is written then too.
set -eu

: "${API_UPSTREAM:=http://api-service:8080}"
: "${INTERVIEW_UPSTREAM:=http://app:8000}"
: "${RESOLVER:=127.0.0.11}"
: "${API_BASE:=/api}"
: "${INTERVIEW_BASE:=/interview-api}"

export API_UPSTREAM INTERVIEW_UPSTREAM RESOLVER

envsubst '${API_UPSTREAM} ${INTERVIEW_UPSTREAM} ${RESOLVER}' \
  < /etc/nginx/templates/default.conf.template \
  > /etc/nginx/conf.d/default.conf

cat > /usr/share/nginx/html/config.js <<CONFIG
window.APP_CONFIG = {
  apiBase: "${API_BASE}",
  interviewBase: "${INTERVIEW_BASE}"
};
CONFIG

echo "frontend-app: api -> ${API_UPSTREAM}, interview -> ${INTERVIEW_UPSTREAM}, dns ${RESOLVER}"
exec nginx -g "daemon off;"
