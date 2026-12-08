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

# The client's address. With nothing set, it is whoever connects to nginx,
# which is right when nginx is the first thing the internet reaches. Behind
# another proxy (Railway's edge, a load balancer), list that proxy's
# addresses in TRUSTED_EDGE_CIDRS (comma- or space-separated CIDRs; Railway:
# 100.64.0.0/10) and nginx takes the client from the X-Real-IP header it
# sends, but only on connections from those addresses.
REAL_IP_FROM=""
for cidr in $(echo "${TRUSTED_EDGE_CIDRS:-}" | tr ',' ' '); do
  case "$cidr" in
    *[!0-9A-Fa-f:./]*)
      echo "TRUSTED_EDGE_CIDRS: invalid entry" >&2
      exit 1
      ;;
  esac
  REAL_IP_FROM="${REAL_IP_FROM}    set_real_ip_from ${cidr};
"
done
export REAL_IP_FROM

# Only substitute our env vars, not nginx variables like $uri, $host, etc.
envsubst '${PORT} ${BACKEND_URL} ${RESOLVER} ${REAL_IP_FROM}' \
  < /etc/nginx/nginx.conf.template \
  > /etc/nginx/conf.d/default.conf

exec nginx -g 'daemon off;'
