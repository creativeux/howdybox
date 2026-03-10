#!/bin/sh
# Extract the nameserver from resolv.conf for nginx's resolver directive.
# This ensures nginx can re-resolve DNS for dynamic backends (e.g. Railway
# private networking where IPs change on redeploy).
# Wrap IPv6 addresses in square brackets for nginx resolver syntax.
RAW_NS=$(awk '/^nameserver/ {print $2; exit}' /etc/resolv.conf)
case "$RAW_NS" in
  *:*) RESOLVER="[$RAW_NS]" ;;
  *)   RESOLVER="$RAW_NS" ;;
esac
export RESOLVER

# Only substitute our env vars, not nginx variables like $uri, $host, etc.
envsubst '${PORT} ${BACKEND_URL} ${RESOLVER}' \
  < /etc/nginx/nginx.conf.template \
  > /etc/nginx/conf.d/default.conf

exec nginx -g 'daemon off;'
