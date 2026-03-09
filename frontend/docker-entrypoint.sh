#!/bin/sh
# Only substitute our env vars, not nginx variables like $uri, $host, etc.
envsubst '${PORT} ${BACKEND_URL}' \
  < /etc/nginx/nginx.conf.template \
  > /etc/nginx/conf.d/default.conf

exec nginx -g 'daemon off;'
