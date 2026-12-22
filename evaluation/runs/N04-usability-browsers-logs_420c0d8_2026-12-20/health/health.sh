#!/bin/bash
# N04, health endpoint: present, what it reports with a component stopped, where it answers from.
. "$(dirname "$0")/../env.sh"
inside() {  # the health route asked from inside a container of the project: $1 service, $2 address
  $C exec -T "$1" python -c "
import ssl, sys, urllib.request as u, urllib.error as e
try:
    r = u.urlopen('$2', context=ssl.create_default_context(cafile='/run/secrets/internal_ca'), timeout=10)
    print('  from', '$1', '$2', '->', r.status, r.read().decode())
except e.HTTPError as x:
    print('  from', '$1', '$2', '->', x.code, x.read().decode()[:80])
except Exception as x:
    print('  from', '$1', '$2', '-> no answer:', type(x).__name__, str(x)[:120])
" 2>&1
}
outside() { printf '  from the host %s -> ' "$*"; curl -sS -o /dev/null -m 10 -w '%{http_code}\n' "$@" 2>&1 | tail -1; }
state() { echo "  docker: api $(docker inspect -f '{{.State.Status}}/{{if .State.Health}}{{.State.Health.Status}}{{end}}' wikiverify-api-1), postgres $(docker inspect -f '{{.State.Status}}' wikiverify-postgres-1), worker $(docker inspect -f '{{.State.Status}}' wikiverify-worker-1), ollama $(docker inspect -f '{{.State.Status}}' wikiverify-ollama-1)"; }

echo "== 1. published ports of the project"
docker ps --filter label=com.docker.compose.project=wikiverify --format '  {{.Names}} {{.Ports}}'
echo "== 2. from this host"
outside --cacert "$CA" https://localhost/api/health
outside --cacert "$CA" https://localhost/health
outside --cacert "$CA" https://localhost/api/health/
outside --cacert "$CA" https://localhost/api//health
outside --cacert "$CA" https://localhost/api/%68ealth
outside --cacert "$CA" --path-as-is https://localhost/api/x/../health
outside http://localhost/api/health
outside http://localhost/health
outside --cacert "$CA" https://127.0.0.1/api/health -H 'Host: localhost' -k
for port in 8000; do outside -k https://localhost:$port/health; outside http://localhost:$port/health; done
echo "  the API container's addresses, asked from the host itself (the Docker host routes to its own bridges; no other computer does):"
for ip in $(docker inspect -f '{{range $n, $v := .NetworkSettings.Networks}}{{$n}}={{$v.IPAddress}} {{end}}' wikiverify-api-1); do
  printf '   %s' "${ip%%=*}"; outside -k "https://${ip##*=}:8000/health"
done
echo "== 3. from inside the network, everything running"
state
inside api https://127.0.0.1:8000/health
inside worker https://api:8000/health
docker run --rm --network wikiverify_internal -v "$PWD/secrets/internal_ca.crt:/ca.crt:ro" curlimages/curl:latest -sS -m 10 --cacert /ca.crt -w '  from a new container on wikiverify_internal https://api:8000/health -> %{http_code}\n' https://api:8000/health 2>&1 | sed 's/^{/  {/'
echo "== 4. with a component stopped"
for service in worker ollama postgres; do
  echo " -- $service stopped"
  $C stop $service >/dev/null 2>&1
  sleep 25
  state
  inside api https://127.0.0.1:8000/health
  outside --cacert "$CA" https://localhost/api/auth/me
  outside --cacert "$CA" https://localhost/api/auth/password-rule
  $C start $service >/dev/null 2>&1
  sleep 20
done
echo " -- api stopped"
$C stop api >/dev/null 2>&1
sleep 5
state
inside worker https://api:8000/health
outside --cacert "$CA" https://localhost/api/auth/me
$C start api >/dev/null 2>&1
until [ "$(docker inspect -f '{{.State.Health.Status}}' wikiverify-api-1)" = healthy ]; do sleep 3; done
echo "== 5. everything started again"
state
inside api https://127.0.0.1:8000/health
$C ps -a --format '  {{.Service}} {{.Status}}'
