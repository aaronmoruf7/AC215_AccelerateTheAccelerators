#!/bin/sh
# Where the backends live is a deploy-time fact, not a build-time one: the same
# image runs against Compose now and against Cloud Run in Milestone 5. So the
# proxy targets are substituted into the nginx config at start, and the browser
# config is written then too.
set -eu

: "${API_UPSTREAM:=http://api-service:8080}"
: "${RESOLVER:=127.0.0.11}"
: "${API_BASE:=/api}"

# The reviewer side is password-protected only when a password file is actually
# mounted. Without this, Compose and every test would start failing on a file
# that only exists in the cluster -- and nginx refuses to start at all if
# auth_basic_user_file names a missing path while auth is on.
#
# "off" is a literal nginx keyword here, not a string, which is why it is
# substituted into the config rather than handled with an `if`.
if [ -s /etc/nginx/reviewer.htpasswd ]; then
  REVIEWER_REALM='"Reviewer area"'
  AUTH_NOTE="reviewer pages require a password"
else
  REVIEWER_REALM=off
  AUTH_NOTE="reviewer pages are OPEN (no /etc/nginx/reviewer.htpasswd mounted)"
fi

export API_UPSTREAM RESOLVER REVIEWER_REALM

envsubst '${API_UPSTREAM} ${RESOLVER} ${REVIEWER_REALM}' \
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
