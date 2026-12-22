cd /home/beka/Work/thesis
unset COMPOSE_FILE
export COMPOSE_PROJECT_NAME=wikiverify
export PROXY_SUBNET=192.168.255.240/29
export WIKI_PROVIDERS_FILE=./evaluation/verification/nfr-providers.toml
export C="docker compose -p wikiverify --env-file production.env -f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml"
export CT="$C -f compose.test.yaml"
export CA=var/wikiverify-root.crt
export WIKI_EVAL_MAIL=http://127.0.0.1:8025
export WIKI_EVAL_COMPOSE_FILES="-f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml"
export WIKI_EVAL_ADMIN_PASSWORD="$(cat secrets/eval_admin_password)"
export PSQL="$C exec -T postgres psql -U postgres -d wiki -X -q -A -t -F | -v ON_ERROR_STOP=1 -c"
H=".venv/bin/python -m evaluation.harness"
R=evaluation/runs/N02-indexing-capacity_6af2c22_2026-12-19
mkdir -p var
