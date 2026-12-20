#!/bin/sh
# Starts a service that speaks only plain HTTP behind its TLS front (the Caddyfile beside this file), both in the
# service's container:
#
#   behind-tls.sh <the port the service listens on, on the loopback address> <the service's command>
#
# SERVICE_HOST, where set, is the name the front asks the service under, for a service that answers on its loopback
# address only to a name of that address; otherwise the service is asked under the name the request names.
#
# When either of the two ends, the other is ended too and the container ends with it, so that Docker starts both
# again: the service never stays without its front, nor the front without its service. docs/adr/0030.
set -eu

here=$(dirname "$0")
SERVICE_PORT=$1
shift
SERVICE_HOST=${SERVICE_HOST:-"{host}"}
# The front keeps nothing, but looks for a folder of its own to write to: /tmp/tls-front, which a container with a
# read-only file system gives it as temporary space.
export SERVICE_PORT SERVICE_HOST XDG_DATA_HOME=/tmp/tls-front XDG_CONFIG_HOME=/tmp/tls-front

"$here/caddy" run --config "$here/Caddyfile" --adapter caddyfile &
front=$!
"$@" &
service=$!

trap 'kill -TERM "$front" "$service" 2>/dev/null || true' TERM INT
while kill -0 "$front" 2>/dev/null && kill -0 "$service" 2>/dev/null; do
	sleep 1
done
kill -TERM "$front" "$service" 2>/dev/null || true
status=0
wait "$service" || status=$?
wait "$front" || true
exit "$status"
