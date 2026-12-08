#!/bin/sh
# Where the backends live is a deploy-time fact, not a build-time one: the same
# image runs against Compose now and against Cloud Run in Milestone 5. So the
# proxy targets are substituted into the nginx config at start, and the browser
# config is written then too.
set -eu

: "${API_UPSTREAM:=http://api-service:8080}"
: "${RESOLVER:=127.0.0.11}"
: "${API_BASE:=/api}"

# The reviewer session secret, which nginx compares the cookie against.
#
# **This must never be substituted empty.** The config matches
# $cookie_reviewer_session against this value, and an empty value would match a
# request carrying no cookie at all -- opening the queue to anyone. So when no
# secret is configured we substitute a fresh random value that nobody holds.
# The result is that reviewer data is unreadable until a secret is set, rather
# than readable by everyone. "Closed" is the only safe reading of "unconfigured".
#
# The same value is given to api-service as REVIEWER_SESSION_TOKEN: it issues
# the cookie, nginx recognises it. They must match, and the Kubernetes manifest
# feeds both from one secret for that reason.
if [ -n "${REVIEWER_SESSION_TOKEN:-}" ]; then
  REVIEWER_TOKEN="$REVIEWER_SESSION_TOKEN"
  AUTH_NOTE="reviewer data requires sign-in"
else
  # /dev/urandom via od, because a stock nginx image has no uuidgen.
  REVIEWER_TOKEN="unset-$(od -An -tx1 -N16 /dev/urandom | tr -d ' \n')"
  AUTH_NOTE="reviewer data is CLOSED (no REVIEWER_SESSION_TOKEN set; nobody can sign in)"
fi

export API_UPSTREAM RESOLVER REVIEWER_TOKEN

envsubst '${API_UPSTREAM} ${RESOLVER} ${REVIEWER_TOKEN}' \
  < /etc/nginx/templates/default.conf.template \
  > /etc/nginx/conf.d/default.conf

cat > /usr/share/nginx/html/config.js <<CONFIG
window.APP_CONFIG = {
  apiBase: "${API_BASE}"
};
CONFIG

echo "frontend-app: api -> ${API_UPSTREAM}, dns ${RESOLVER}"
echo "frontend-app: ${AUTH_NOTE}"
exec nginx -g "daemon off;"
