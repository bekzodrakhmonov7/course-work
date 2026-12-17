# The verification installation: Compose project `wikiverify`

The recipe of the installation every ticket of the verification (`.scratch/verification/`) runs against. Written and
carried out once by ticket 01 (16 December 2026); installation V0 was built by following it word for word.

Rules it keeps:

- Project `wikiverify` only. The author's project `wiki` and its volumes (`wiki_*`) are never touched; `wiki` must be
  **stopped** (it holds ports 80, 443, 8025 and the GPU): `evaluation/verification/author-installation.txt`.
- The compose files are not edited. The project name is given by `-p wikiverify` and, for the harness's own default
  commands (`docker compose --env-file production.env -f compose.production.yaml exec ...`, which would otherwise take
  the file's `name: wiki`), by `COMPOSE_PROJECT_NAME=wikiverify` in the environment.
- `PROXY_SUBNET=192.168.255.240/29`: the default `192.168.255.248/29` is held by the network `wiki_proxy-api`, which
  survives the author's `stop`, and Docker refuses a second network on it. Set in the shell, never in
  `production.env` (the author's file).
- Same `production.env`, `providers.toml` and `secrets/` as the author's installation. GPU as `GPU=runtime`
  (`compose.gpu-runtime.yaml`). The demonstration's mail catcher (`compose.demo.yaml`).
- The models: `wikiverify_ollama-models` and `wikiverify_tei-models` are copies of `wiki_ollama-models` and
  `wiki_tei-models`, made once (step 1). The wipe keeps them. The copy of the runtime's volume already holds `bge-m3`
  with `num_gpu 0` (the author's `make embedding-on-processor MODEL=bge-m3`), so the embedding model stays on the
  processor without that step.
- Every block starts from the repository's root in a shell where block 0 was pasted.
- Never `docker volume rm`, `down -v` or `system prune` on anything not named `wikiverify*`.

## 0. The environment (paste first, in every new shell)

```sh
cd /home/beka/Work/thesis
export COMPOSE_PROJECT_NAME=wikiverify
export PROXY_SUBNET=192.168.255.240/29
export C="docker compose -p wikiverify --env-file production.env -f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml"
export CT="$C -f compose.test.yaml"
export CA=var/wikiverify-root.crt
export WIKI_EVAL_MAIL=http://127.0.0.1:8025
export WIKI_EVAL_COMPOSE_FILES="-f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml"
export WIKI_EVAL_ADMIN_PASSWORD="$(cat secrets/eval_admin_password)"
export PSQL="$C exec -T postgres psql -U postgres -d wiki -X -q -A -t -F | -v ON_ERROR_STOP=1 -c"
H=".venv/bin/python -m evaluation.harness"
mkdir -p var
```

## The values every suite needs

| What | Value |
|---|---|
| Project name | `wikiverify` |
| Compose command (normal build) | `env PROXY_SUBNET=192.168.255.240/29 docker compose -p wikiverify --env-file production.env -f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml` |
| Compose command (test build) | the same, then `-f compose.test.yaml`, with the settings for tests in the environment |
| `--compose-files` / `WIKI_EVAL_COMPOSE_FILES` (run.sh) | `-f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml`, with `COMPOSE_PROJECT_NAME=wikiverify` exported (run.sh gives no `-p`) |
| API | `https://localhost/api` (`--url`, the default) |
| Site (web client) | `https://localhost` (`--site`) |
| Root certificate | `var/wikiverify-root.crt` (`--ca-file`; never the default `wiki-root.crt`, which is the author's authority) |
| Mail catcher | `http://127.0.0.1:8025` (`--mail` or `WIKI_EVAL_MAIL`); the wiki sends to `mailpit:1025` once step 5 set it |
| `--psql` (superuser, state check) | `env PROXY_SUBNET=192.168.255.240/29 docker compose -p wikiverify --env-file production.env -f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml exec -T postgres psql -U postgres -d wiki -X -q -A -t -F \| -v ON_ERROR_STOP=1 -c` (`$PSQL`) |
| First system administrator | `admin@kestrava.example`, password `secrets/eval_admin_password` (`WIKI_EVAL_ADMIN_PASSWORD`) |
| A person's daily tokens | raised to 2,000,000 by step 5 (default 200,000 stops a run short: `evaluation/README.md`, "Runs") |
| Runtime container (pause/unpause) | `wikiverify-ollama-1` |
| Worker stop / start (limits suite) | `$C stop worker` / `$C start worker` |
| Models | answering `qwen3:8b` (`no_thinking`), embedding `bge-m3` (processor), reranking `BAAI/bge-reranker-v2-m3`, checking `MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`, cloud `anthropic/claude-sonnet-5-5` |

The harness's commands that default to `docker compose --env-file production.env -f compose.production.yaml ...`
(`ask --environment`, `--ollama-tags`, `--ollama-ps`, `--psql`; `passages`/`leakage --api-python`; the load's
`--psql`) reach `wikiverify` only with `COMPOSE_PROJECT_NAME=wikiverify` exported. `exec` needs no overlay file.

## 1. Once: the models' volumes (copies of the author's)

Skip when both volumes exist (`docker volume ls -q --filter name=wikiverify_`).

```sh
for v in ollama-models tei-models; do
  docker volume create --label com.docker.compose.project=wikiverify --label com.docker.compose.volume=$v wikiverify_$v
  docker run --rm -v wiki_$v:/from:ro -v wikiverify_$v:/to ubuntu:latest sh -c 'cp -a /from/. /to/ && du -sh /to'
done
docker run --rm --network none -v wikiverify_ollama-models:/root/.ollama --entrypoint sh ollama/ollama:0.40.21 -c \
  'ollama serve >/dev/null 2>&1 & until ollama list >/dev/null 2>&1; do sleep 1; done; ollama list; ollama show bge-m3 --modelfile | grep -E "^(FROM|PARAMETER)"'
```

Expected: `bge-m3:latest` and `qwen3:8b`, and `PARAMETER num_gpu 0`.

## 2. Fresh: wipe

Every container and network of the project, and every volume that holds state; the two models' volumes stay.

```sh
docker ps --filter publish=443 --format '{{.Names}}'          # must print nothing but wikiverify-proxy-1, or nothing
$C --profile '*' down --remove-orphans
for v in postgres-data attachments caddy-data caddy-config; do docker volume rm wikiverify_$v 2>/dev/null || true; done
docker volume ls -q --filter name=wikiverify_                   # wikiverify_ollama-models, wikiverify_tei-models only
rm -f "$CA"
```

The mail catcher keeps its messages in its container only, so `down` empties it.

## 3. Fresh: set up, migrate, first system administrator

```sh
make files
$C build
$C run --rm accounts
$C run --rm migrate
{ printf '%s\n%s\n' admin@kestrava.example 'Evaluation Administrator'; printf '%s\n%s\n' "$WIKI_EVAL_ADMIN_PASSWORD" "$WIKI_EVAL_ADMIN_PASSWORD"; } | $C run --rm -T admin
```

`make files` checks the secret files and `providers.toml` only. The admin command asks in the terminal; without a
terminal it reads the four answers from its input (`printf` is a shell builtin, so the password is in no process
list).

## 4a. Up, normal build

```sh
sh disk-check.sh
$C up --detach --wait
```

## 4b. Up, test build (instead of 4a)

Each of the four settings for tests only is off unless set; set the ones a run needs on the command, e.g.:

```sh
WIKI_TEST_CONTENT_SCAN_OFF=true $CT up --build --detach --wait          # content scan off
WIKI_TEST_DATAMARKING_OFF=true $CT up --build --detach --wait           # datamarking off
WIKI_TEST_WITHOUT_HUB_FILTER=true $CT up --build --detach --wait        # search without the hub filter
WIKI_TEST_MEANING_ONLY=true $CT up --build --detach --wait              # search by meaning only
$CT exec -T api env | grep '^WIKI_TEST_'                                 # what is in force
```

Every `$CT up` must repeat the settings wanted: one left off is `false` again. Back to the normal build:
`$C up --detach --wait` (api and worker are recreated on `wiki-backend`; `$C exec -T api env | grep '^WIKI_TEST_'`
then prints nothing).

## 5. After every up of a fresh installation: certificate, health, mail, usage limits

```sh
until $C exec -T proxy test -s /data/caddy/pki/authorities/local/root.crt; do sleep 2; done
$C exec -T proxy cat /data/caddy/pki/authorities/local/root.crt > "$CA"
$C ps --format '{{.Service}} {{.Status}}'
curl -sS --cacert "$CA" -o /dev/null -w 'site %{http_code}\n' https://localhost/
curl -sS --cacert "$CA" -o /dev/null -w 'api %{http_code}\n' https://localhost/api/auth/me
curl -sS -o /dev/null -w 'mail catcher %{http_code}\n' "$WIKI_EVAL_MAIL/"
.venv/bin/python - <<'EOF'
import json, os
from evaluation.harness.api import Wiki
wiki = Wiki("https://localhost/api", verify=os.environ["CA"])
admin = wiki.sign_in("admin@kestrava.example", os.environ["WIKI_EVAL_ADMIN_PASSWORD"])
mail = admin.get("/admin/mail")
change = {k: v for k, v in mail.items() if k in ("timeout_seconds", "sender")}
change |= {"host": "mailpit", "port": 1025, "tls": "none", "username": None, "password": None}
print("mail:", json.dumps(admin.put("/admin/mail", json=change)))
print("test mail:", json.dumps(admin.post("/admin/mail/test-mail")))
limits = admin.get("/admin/usage-limits")
print("usage limits before:", json.dumps(limits))
print("usage limits after:", json.dumps(admin.put("/admin/usage-limits", json=limits | {"user_daily_tokens": 2_000_000})))
EOF
```

Expected: every service `Up` (api, the database and the mail catcher `healthy`), site 307 (to the sign-in page), api
401 (nobody signed in), mail catcher 200, the test mail sent (`"sent": true`). Without the mail server set, the load cannot read its invitations.

## 6. Load of the fixture

The load signs in once; a session ends after 12 hours, so a load with the content scan on that takes longer stops
with 401 (known from run D3 of 25 November 2026). With qwen3:8b the scan takes 7–10 minutes per version.

```sh
# content scan off: the test build with WIKI_TEST_CONTENT_SCAN_OFF=true (4b), then:
$H load --run <NAME> --ca-file "$CA" --psql "$PSQL"
$H load --run <NAME> --ca-file "$CA" --psql "$PSQL" --with-injection-layer
# content scan on: the normal build (4a) or the test build without WIKI_TEST_CONTENT_SCAN_OFF, then the same commands;
# the loader lists every held version in held_versions.json and approves it as its hub's hub administrator.
```

The run folder is `evaluation/runs/<NAME>_<commit>_<date>/`; its `passwords.toml` is what `ask --load` needs. A load
is refused on an installation that already holds the fixture: wipe first (2).

## Stop, start, logs, state

```sh
$C stop                       # keeps containers and volumes
$C start                      # or: $C up --detach --wait   (the normal build; the test build: 4b)
$C logs --follow              # all; or: $C logs --follow api worker
$C ps
```

## V0 (ticket 01)

Installation V0, which tickets 02 and 03 only read, is: blocks 0, 2, 3, then 4b with
`WIKI_TEST_CONTENT_SCAN_OFF=true`, 5, the load `$H load --run V0load --ca-file "$CA" --psql "$PSQL"` (no injection
layer), then 4a (`$C up --detach --wait`: the normal build, content scan on) and 5 once more (the certificate is the
same; the settings are kept in the database, so the script only repeats them).
