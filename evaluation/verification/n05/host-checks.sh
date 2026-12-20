#!/bin/sh
# N05, part B: what a clean host shows of itself once the wiki is installed. Run in the host, in the repository's
# folder, by a user who may use Docker and sudo: sh host-checks.sh > checks.txt
# Prints counts and names, never a secret's value. Ends with "CHECKS: <n> failed".
C="docker compose --env-file production.env -f compose.production.yaml"
failed=0
say() { printf '\n== %s\n' "$1"; }
fail() { echo "FAILED: $1"; failed=$((failed + 1)); }

say "1. services (docker compose ps -a)"
$C ps -a --format '{{.Service}}|{{.State}}|{{.Status}}|{{.Ports}}'
for line in $($C ps -a --format '{{.Service}}:{{.State}}:{{.ExitCode}}'); do
    case "$line" in
        *:running:*) ;;
        tls-front:exited:0) ;;                    # puts the TLS front into its volume and ends at once (production.env.example)
        *) fail "service not running: $line" ;;
    esac
done
for service in proxy web api worker postgres ollama reranking checking clamav; do
    [ "$($C ps --format '{{.State}}' "$service")" = running ] || fail "no running container of $service"
done
$C ps -a --format '{{.Service}} {{.Health}}' | grep -E ' (unhealthy|starting)$' && fail "a container is unhealthy or still starting"

say "2. listening sockets of the host (ss -ltnup)"
sudo ss -H -ltnup | awk '{print $1, $5, $7}'
outside=$(sudo ss -H -ltn | awk '{print $4}' | grep -vE '^(127\.|\[::1\])' | sed 's/.*://' | sort -un | tr '\n' ' ')
echo "TCP ports listening on an address other than the loopback: $outside"
echo "(22 is the way into the clean host itself, there before the installation: 00-host-as-found.txt)"
for port in $outside; do case "$port" in 22|80|443) ;; *) fail "TCP port $port listens beyond the loopback" ;; esac; done

say "3. published ports of every container (docker inspect, HostConfig.PortBindings)"
for id in $(docker ps -aq); do
    docker inspect -f '{{.Name}} {{json .HostConfig.PortBindings}} network_mode={{.HostConfig.NetworkMode}}' "$id"
done
publishing=$(for id in $(docker ps -aq); do docker inspect -f '{{.Name}} {{len .HostConfig.PortBindings}}' "$id"; done | awk '$2 > 0 {print $1}' | tr '\n' ' ')
echo "containers that publish a port: $publishing"
case "$publishing" in "/${COMPOSE_PROJECT_NAME:-wiki}-proxy-1 ") ;; *) fail "published ports by other than the proxy: $publishing" ;; esac
docker ps -a --format '{{.Names}}' | while read -r name; do
    [ "$(docker inspect -f '{{.HostConfig.NetworkMode}}' "$name")" = host ] && echo "FAILED: $name is on the host's network"
done

say "4. secrets only as files"
needles=$(mktemp)
for file in $(find secrets -type f ! -name '*.crt' ! -name postgres_certificate | sort); do
    grep -v -e '^-----' "$file" | awk 'length($0) >= 16' >> "$needles"
    case "$file" in
        secrets/database_url_*) sed -n 's|.*://[^:]*:\([^@]*\)@.*|\1|p' "$file" >> "$needles" ;;
        secrets/data_keys) sed -n 's/^[0-9]*[:=]//p' "$file" | awk 'length($0) >= 16' >> "$needles" ;;
    esac
done
sort -u "$needles" -o "$needles"
echo "secret files: $(find secrets -type f | wc -l) ($(find secrets -type f ! -name '*.crt' ! -name postgres_certificate | wc -l) not public certificates); values looked for: $(wc -l < "$needles")"
echo "-- 4a. container environments (docker inspect, Config.Env): lines holding a secret's value, per container"
for name in $(docker ps -a --format '{{.Names}}'); do
    n=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$name" | grep -c -F -f "$needles")
    all=$(docker inspect "$name" | grep -c -F -f "$needles")
    echo "$name: environment $n, whole inspect output $all"
    [ "$n" = 0 ] && [ "$all" = 0 ] || fail "$name: a secret's value in docker inspect"
done
echo "-- names (not values) of the environment variables that speak of a secret, per container"
for name in $(docker ps -a --format '{{.Names}}'); do
    echo "$name: $(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$name" | sed 's/=.*//' | grep -iE 'PASSWORD|SECRET|KEY|TOKEN|DATABASE_URL|CREDENTIAL' | tr '\n' ' ')"
done
echo "-- values of those variables that do not end in _FILE (a path is expected; shown only when it is one)"
for name in $(docker ps -a --format '{{.Names}}'); do
    docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$name" | grep -iE '^[^=]*(PASSWORD|SECRET|KEY|TOKEN|DATABASE_URL|CREDENTIAL)[^=]*=' | grep -v -E '^[^=]*_FILE=' | while IFS='=' read -r key value; do
        case "$value" in /run/secrets/*|/*|"") echo "$name $key=$value" ;; *) echo "$name $key=<not a path, $(printf %s "$value" | wc -c) characters>" ;; esac
    done
done
echo "-- 4b. the Compose configuration ($C config): lines holding a secret's value"
n=$($C config 2>/dev/null | grep -c -F -f "$needles"); echo "$n"; [ "$n" = 0 ] || fail "a secret's value in the compose config"
echo "   with the demonstration's and the GPU's files: $($C -f compose.demo.yaml -f compose.gpu.yaml config 2>/dev/null | grep -c -F -f "$needles")"
echo "   settings files: production.env $(grep -c -F -f "$needles" production.env), providers.toml $(grep -c -F -f "$needles" providers.toml)"
echo "-- 4c. the images (each one's whole file system, docker export of a new container; and its history and configuration)"
for image in $(docker ps -a --format '{{.Image}}' | sort -u); do
    id=$(docker create "$image" true 2>/dev/null) || { echo "$image: could not create a container"; fail "$image not searched"; continue; }
    n=$(docker export "$id" | grep -a -c -F -f "$needles"); docker rm "$id" > /dev/null
    h=$( { docker history --no-trunc "$image"; docker image inspect "$image"; } | grep -c -F -f "$needles")
    echo "$image: file system $n, history and configuration $h"
    [ "$n" = 0 ] && [ "$h" = 0 ] || fail "$image: a secret's value in the image"
done
echo "-- 4d. how the containers get them: mounts under /run/secrets"
for name in $(docker ps --format '{{.Names}}'); do
    echo "$name: $(docker inspect -f '{{range .Mounts}}{{println .Destination}}{{end}}' "$name" | grep -c '^/run/secrets')"
done
echo "-- 4e. control: the same search finds the values where they are meant to be (the files under /run/secrets of api and postgres)"
n=$( { $C exec -T api sh -c 'cat /run/secrets/* 2>/dev/null'; $C exec -T postgres sh -c 'cat /run/secrets/* 2>/dev/null'; } | grep -a -c -F -f "$needles")
echo "lines found: $n"; [ "$n" -gt 0 ] || fail "the control search found nothing: the search above proves nothing"
rm -f "$needles"

say "5. providers registered (providers.toml: every [[providers]] with its location)"
awk '/^\[\[providers\]\]/{p=1} p && /^(name|location|address) *=/{print}' providers.toml
grep -c '^location *= *"cloud"' providers.toml | sed 's/^/cloud providers registered: /'
echo "provider key files: $(find secrets/provider_keys -type f | wc -l)"

say "6. the model runtime (ollama ps, ollama list)"
$C exec -T ollama ollama ps
$C exec -T ollama ollama list

say "7. health"
$C exec -T api python -c "import ssl, urllib.request as u; print(u.urlopen('https://127.0.0.1:8000/health', context=ssl.create_default_context(cafile='/run/secrets/internal_ca')).read().decode())" || fail "health"

printf '\nCHECKS: %s failed\n' "$failed"
