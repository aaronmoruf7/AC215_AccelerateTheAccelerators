# No build step: the app is plain HTML, CSS and JavaScript, so the image is
# nginx plus static files. Nothing to compile means nothing to go stale.
FROM nginx:1.27-alpine

# envsubst, for writing the proxy targets into the config at container start.
RUN apk add --no-cache gettext

COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY index.html style.css app.js config.js demo-fixture.js reviewer.js /usr/share/nginx/html/
COPY docker-entrypoint.sh /docker-entrypoint-custom.sh

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s \
  CMD wget -qO- http://127.0.0.1:8080/healthz || exit 1

ENTRYPOINT ["/docker-entrypoint-custom.sh"]
