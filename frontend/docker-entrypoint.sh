#!/bin/sh
# Extract the nameserver from resolv.conf for nginx's resolver directive.
# This ensures nginx can re-resolve DNS for dynamic backends (e.g. Railway
# private networking where IPs change on redeploy).
RESOLVER=$(awk '/^nameserver/ {print $2; exit}' /etc/resolv.conf)
export RESOLVER

# Only substitute our env vars, not nginx variables like $uri, $host, etc.
envsubst '${PORT} ${BACKEND_URL} ${RESOLVER}' \
  < /etc/nginx/nginx.conf.template \
  > /etc/nginx/conf.d/default.conf

exec nginx -g 'daemon off;'
