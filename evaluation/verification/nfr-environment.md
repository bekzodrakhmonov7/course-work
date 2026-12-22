# The NFR verification installation: Compose project `wikiverify`, current build

The recipe of the installation every ticket of the NFR verification (`.scratch/nfr-verification/`) runs against.
Written and carried out by ticket N01 (19 December 2026) for the head of `verification` after the seven ASVS changes
(TLS between containers, database over TLS only, malware scanner, log shipping, `WIKI_CERTIFICATE`). It replaces
`environment.md`, which was written for the older build. Installation N0 was built by following it word for word.

What differs from `environment.md`:

- **`WIKI_PROVIDERS_FILE=./evaluation/verification/nfr-providers.toml`** in the shell. The author's `providers.toml`
  registers `http://ollama:11434`, `http://reranking:80`, `http://checking:80`; in this build the three answer over TLS
  only (`https://ollama`, `https://reranking`, `https://checking`), and a fresh installation imports the file as it
  is (the migration that moves the addresses changes only a registry that exists). The author's file is not edited:
  `nfr-providers.toml` is its copy with those three addresses changed and nothing else.
- **`make secrets` once** (done by N01, additive): the database's certificate and key, the internal authority and
  the five services' certificates, the folder `secrets/log_destination`. No secret that existed was changed.
- **Profiles**: the malware scanner (`clamav`, `signatures`) is no profile: `compose.production.yaml` starts it
  always. Log shipping (profile `logs`) is **off**: `production.env` names no `WIKI_LOG_DESTINATION_HOST`, the
  guide's default.
- **The wipe** also removes `wikiverify_tls-front` and keeps `wikiverify_clamav-signatures` beside the two models'
  volumes: it holds no data of the installation, and fetching the signatures anew at every wipe is refused by the
  ClamAV mirror when done often.
- The runtime's image is `ollama/ollama:0.40.24`; the copied models' volume (made with 0.40.21) is read by it
  unchanged (`bge-m3` with `num_gpu 0`, `qwen3:8b`).
- The mail catcher is `axllent/mailpit:v1.35.1`. The TLS mode `none` is taken by the wiki only for `mailpit:1025` and
  only with `WIKI_MAIL_CATCHER=true`, which `compose.demo.yaml` sets: so `$C` always carries `-f compose.demo.yaml`.
- `psql` in the database container goes over the container's own socket (`pg_hba.conf`: `local ... trust`), so the
  harness's `--psql` is unchanged. From another container only TLS is taken.
- The health endpoint is reached from inside only (`https://127.0.0.1:8000/health` in the API container, checked by
  the internal authority); `https://localhost/api/health` answers 404.

Rules it keeps:

- Project `wikiverify` only. The author's project `wiki` and its volumes (`wiki_*`) are never touched; `wiki` is
  **stopped** and stays stopped: `evaluation/verification/author-installation-2026-12-19.txt`.
- The compose files, `production.env`, `providers.toml` are not edited; settings go into the shell (block 0).
- `PROXY_SUBNET=192.168.255.240/29`: the default is held by the network `wiki_proxy-api`, which survives a `stop`.
- GPU as `GPU=runtime` (`compose.gpu-runtime.yaml`). `production.env` (the author's) gives the reranker 10g and 8
  processors; with the default 4g it crash-loops at warm-up.
- Every block starts from the repository's root in a shell where block 0 was pasted.
- Never `docker volume rm`, `down -v` or `system prune` on anything not named `wikiverify*`.

## 0. The environment (paste first, in every new shell)

```sh
cd /home/beka/Work/thesis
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
mkdir -p var
```

`WIKI_PROVIDERS_FILE` and `PROXY_SUBNET` must be in the environment of **every** Compose command that creates a
container (`up`, `run`; `run.sh` too, which builds its own command): without them the author's `providers.toml` and
the default subnet are taken.

## The values every suite needs

| What | Value |
|---|---|
| Project name | `wikiverify` |
| Compose command (normal build) | `env PROXY_SUBNET=192.168.255.240/29 WIKI_PROVIDERS_FILE=./evaluation/verification/nfr-providers.toml docker compose -p wikiverify --env-file production.env -f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml` |
| Compose command (test build) | the same, then `-f compose.test.yaml`, with the settings for tests in the environment |
| `--compose-files` / `WIKI_EVAL_COMPOSE_FILES` (run.sh) | `-f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml`, with `COMPOSE_PROJECT_NAME=wikiverify`, `PROXY_SUBNET` and `WIKI_PROVIDERS_FILE` exported (run.sh gives no `-p`) |
| API | `https://localhost/api` (`--url`, the default) |
| Site (web client) | `https://localhost` (`--site`) |
| Root certificate (browsers, the harness) | `var/wikiverify-root.crt` (`--ca-file`); a new one after every wipe |
| Internal authority (between containers) | `secrets/internal_ca.crt`; in `api`, `worker`, `proxy` at `/run/secrets/internal_ca` |
| Health endpoint | `$C exec -T api python -c "import ssl, urllib.request as u; print(u.urlopen('https://127.0.0.1:8000/health', context=ssl.create_default_context(cafile='/run/secrets/internal_ca')).read().decode())"` |
| Mail catcher | `http://127.0.0.1:8025` (`--mail` or `WIKI_EVAL_MAIL`); the wiki sends to `mailpit:1025` once step 5 set it |
| `--psql` (superuser, state check) | `$PSQL` |
| First system administrator | `admin@kestrava.example`, password `secrets/eval_admin_password` (`WIKI_EVAL_ADMIN_PASSWORD`) |
| A person's daily tokens | raised to 20,000,000 by step 5, as in the answer runs of 18 December (default 200,000 stops a run short) |
| Limits and settings of a run | relevance limit 0.0006, checking limit 0.1543, `sentences_given=10`, `neighbours_each_side=2`: those of the answer runs of 18 December (`evaluation/runs/in_force_VERfrozen_2026-12-18_0846.json`), set by step 5; what is then in force: `var/nfr-in-force.json` (`ask --in-force`) |
| Containers | `wikiverify-<service>-1`: `proxy`, `web`, `api`, `worker`, `postgres`, `ollama`, `reranking`, `checking`, `clamav`, `signatures`, `mailpit`; `tls-front` shows `Exited (0)` |
| Runtime container (pause/unpause) | `wikiverify-ollama-1` |
| Worker stop / start | `$C stop worker` / `$C start worker` |
| Local runtime from the API container | `https://ollama` (443), checked by `/run/secrets/internal_ca`; `$C exec -T ollama ollama ps` works as before |
| Models | answering `qwen3:8b` (`no_thinking`), embedding `bge-m3` (processor), reranking `BAAI/bge-reranker-v2-m3` (registered with the placeholder limit 0.5; step 5 sets 0.0006), checking `MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7` (0.5; step 5 sets 0.1543), cloud `anthropic/claude-sonnet-5-5` |

The harness's commands that default to `docker compose --env-file production.env -f compose.production.yaml exec ...`
(`ask --environment`, `--ollama-tags`, `--ollama-ps`, `--psql`; `passages`/`leakage --api-python`; the load's
`--psql`) reach `wikiverify` only with `COMPOSE_PROJECT_NAME=wikiverify` exported. `exec` needs no overlay file.

## 1. Once: the models' volumes and the secrets (done; skip when they exist)

```sh
docker volume ls -q --filter name=wikiverify_ | grep -E 'ollama-models|tei-models'   # both: nothing to copy
ls secrets/internal_ca.crt secrets/postgres_certificate secrets/log_destination       # all three: nothing to write
docker run --rm --network none -v wikiverify_ollama-models:/root/.ollama --entrypoint sh ollama/ollama:0.40.24 -c \
  'ollama serve >/dev/null 2>&1 & until ollama list >/dev/null 2>&1; do sleep 1; done; ollama list; ollama show bge-m3 --modelfile | grep -E "^(FROM|PARAMETER)"'
```

Expected: `bge-m3:latest` and `qwen3:8b`, and `PARAMETER num_gpu 0`. Where a volume is missing: `environment.md`,
step 1 (the copy from `wiki_*`, read-only). Where a secret file is missing: `make secrets` (it overwrites none).

## 2. Fresh: wipe

Every container and network of the project, and every volume that holds state; the models' volumes and the scanner's
signatures stay.

```sh
docker ps --filter publish=443 --format '{{.Names}}'          # must print nothing but wikiverify-proxy-1, or nothing
$C --profile '*' down --remove-orphans
for v in postgres-data attachments caddy-data caddy-config tls-front log-shipper-state; do docker volume rm wikiverify_$v 2>/dev/null || true; done
docker volume ls -q --filter name=wikiverify_                   # clamav-signatures, ollama-models, tei-models only
rm -f "$CA"
```

The mail catcher keeps its messages in its container only, so `down` empties it.

## 3. Fresh: build, set up, first system administrator

```sh
make files
$C build
$C run --rm accounts
$C run --rm migrate
{ printf '%s\n%s\n' admin@kestrava.example 'Evaluation Administrator'; printf '%s\n%s\n' "$WIKI_EVAL_ADMIN_PASSWORD" "$WIKI_EVAL_ADMIN_PASSWORD"; } | $C run --rm -T admin
```

`make files` checks the secret files (the certificates included). The admin command asks in the terminal; without a
terminal it reads the four answers from its input. It also makes the administrator's Starter Hub with one page.

## 4a. Up, normal build

```sh
sh disk-check.sh
$C up --detach --wait
```

It waits for the malware scanner too (`clamav` healthy once it has loaded its signatures; with the kept volume under
a minute, with a new volume the first fetch of about 110 MB comes first).

## 4b. Up, test build (instead of 4a)

```sh
WIKI_TEST_CONTENT_SCAN_OFF=true $CT up --build --detach --wait          # content scan off
$CT exec -T api env | grep '^WIKI_TEST_'                                 # what is in force
```

The other settings for tests only as in `environment.md`, 4b. Every `$CT up` must repeat the settings wanted. Back to
the normal build: `$C up --detach --wait`.

## 5. After every up of a fresh installation: certificate, health, mail, usage limits

```sh
until $C exec -T proxy test -s /data/caddy/pki/authorities/local/root.crt; do sleep 2; done
$C exec -T proxy cat /data/caddy/pki/authorities/local/root.crt > "$CA"
$C ps -a --format '{{.Service}} {{.Status}}'
curl -sS --cacert "$CA" -o /dev/null -w 'site %{http_code}\n' https://localhost/
curl -sS --cacert "$CA" -o /dev/null -w 'api %{http_code}\n' https://localhost/api/auth/me
curl -sS --cacert "$CA" -o /dev/null -w 'health from outside %{http_code}\n' https://localhost/api/health
$C exec -T api python -c "import ssl, urllib.request as u; print('health inside', u.urlopen('https://127.0.0.1:8000/health', context=ssl.create_default_context(cafile='/run/secrets/internal_ca')).read().decode())"
curl -sS -o /dev/null -w 'mail catcher %{http_code}\n' "$WIKI_EVAL_MAIL/"
.venv/bin/python - <<'EOF'
import json, os
from evaluation.harness.api import Wiki
wiki = Wiki("https://localhost/api", verify=os.environ["CA"])
admin = wiki.sign_in("admin@kestrava.example", os.environ["WIKI_EVAL_ADMIN_PASSWORD"])
print("providers:", json.dumps({p["name"]: p["address"] for p in admin.get("/admin/providers")}))
mail = admin.get("/admin/mail")
change = {k: v for k, v in mail.items() if k in ("timeout_seconds", "sender")}
change |= {"host": "mailpit", "port": 1025, "tls": "none", "username": None, "password": None}
print("mail:", json.dumps(admin.put("/admin/mail", json=change)))
print("test mail:", json.dumps(admin.post("/admin/mail/test-mail")))
limits = admin.get("/admin/usage-limits")
print("usage limits before:", json.dumps(limits))
print("usage limits after:", json.dumps(admin.put("/admin/usage-limits", json=limits | {"user_daily_tokens": 20_000_000})))
EOF
$H settings --relevance-limit 0.0006 --checking-limit 0.1543 --setting sentences_given=10 --setting neighbours_each_side=2 --out var/nfr-in-force.json --ca-file "$CA"
nvidia-smi --query-compute-apps=pid,name,used_memory --format=csv
```

Expected: every service `Up` (api, postgres, clamav and the mail catcher `healthy`), `tls-front` `Exited (0)`; site
307, api 401, health from outside 404, health inside `{"status":"ok"}`, mail catcher 200; the providers
`https://ollama`, `https://reranking`, `https://checking` (anthropic: none); the test mail sent (`"sent": true`); `In force: var/nfr-in-force.json`, which differs from the file of 18 December in nothing but the rebuild and the checks of expected quotes (none here).

**The GPU must be free of other programs** for any timing (NFR-01 to NFR-03): `nvidia-smi` must list no process but the runtime's `llama-server`, and `$C exec -T ollama ollama ps` must show `qwen3:8b` at `100% GPU` once a question was asked. On 19 December the desktop program `/usr/bin/hex` held 2.4 GB of the 8 GB: the answering model then failed to load twice (`cudaMalloc failed: out of memory` in `$C logs ollama`, the content scan of the starter page failed twice and passed at the third attempt) and afterwards ran `41%/59% CPU/GPU`. The verification does not stop the author's programs; a timing measured so is not that of the reference configuration and says so.

## 6. What an empty installation holds

```sh
until [ "$($PSQL "SELECT count(*) FROM indexing_work WHERE state IN ('queued', 'indexing')")" = 0 ]; do sleep 5; done
$PSQL "SELECT state, attempts, count(*) FROM indexing_work GROUP BY 1, 2"
$PSQL "SELECT 'users', count(*) FROM users UNION ALL SELECT 'hubs', count(*) FROM hubs UNION ALL SELECT 'pages', count(*) FROM pages UNION ALL SELECT 'attachments', count(*) FROM attachments UNION ALL SELECT 'passages', count(*) FROM page_chunks UNION ALL SELECT 'chat sessions', count(*) FROM chat_sessions UNION ALL SELECT 'question records', count(*) FROM question_records"
curl -sS "$WIKI_EVAL_MAIL/api/v1/messages" | .venv/bin/python -c "import json,sys; print('mail catcher messages', json.load(sys.stdin)['total'])"
```

Expected: the starter page's indexing `done` (the first line waits for it: its content scan asks the local model, which is loaded then); 1 user, 1 hub (the Starter Hub), 1 page ("Getting Started"), 0 attachments, 1 passage, 0 chat sessions, 0 question records; 1 message in the mail catcher (the test mail).

## 7. Smoke check (dirties the installation: wipe after it, 2 to 6)

One hub with one page made through the API, indexed (content scan on, by the local model), one question answered by
`qwen3:8b` with a reference.

```sh
.venv/bin/python - <<'EOF'
import json, os, time
from evaluation.harness.api import Wiki, events_of
wiki = Wiki("https://localhost/api", verify=os.environ["CA"])
admin = wiki.sign_in("admin@kestrava.example", os.environ["WIKI_EVAL_ADMIN_PASSWORD"])
me = next(u for u in admin.get("/users") if u["email"] == "admin@kestrava.example")
hub = admin.post("/hubs", json={"name": "Smoke hub", "description": "The smoke check of N01.",
                                "hub_administrator_id": me["id"], "policy": "local_only"})
content = ("<h2>Office hours</h2><p>The Vilnius office of Kestrava is open on working days from 07:30 to 19:00. "
           "The front desk is staffed from 08:00 to 17:00.</p>"
           "<h2>Access cards</h2><p>A lost access card is reported to the front desk and replaced within two working "
           "days. The replacement costs 12 euros.</p>")
page = admin.post(f"/hubs/{hub['id']}/pages", json={"title": "Office guide", "content": content})
path = f"/hubs/{hub['id']}/pages/{page['id']}"
started = time.monotonic()
print("index state:", admin.wait_indexed(path, timeout=3600), f"after {time.monotonic() - started:.0f} s")
admin.acknowledge_notice()
chat = admin.post("/chat/sessions", json={"hub_id": hub["id"]})
asked = time.monotonic()
with admin.ask(chat["id"], "How much does a replacement access card cost?") as response:
    print("status:", response.status_code)
    events = list(events_of(response))
print(f"answered after {time.monotonic() - asked:.1f} s")
for event in events:
    if event["type"] in ("sentence", "removed", "unchecked", "not_found", "error", "done"):
        print(json.dumps(event, ensure_ascii=False))
EOF
$C exec -T ollama ollama ps
```

Expected: `index state: ['done']`; status 200; a `sentence` event that says 12 euros with a quote of the page
"Office guide"; `done` with `"grounded": true` and the model `qwen3:8b`; `ollama ps` shows `qwen3:8b` on the GPU and
`bge-m3` on the processor.

## 8. Loads

As `environment.md`, step 6 (`$H load ...`), and for the test volume `$H volume --run <NAME> --seed <N> --ca-file "$CA"
--psql "$PSQL"`. Every attachment uploaded now waits for the malware scanner's verdict.

## Stop, start, logs, state

```sh
$C stop                       # keeps containers and volumes
$C start                      # or: $C up --detach --wait   (the normal build; the test build: 4b)
$C logs --follow              # all; or: $C logs --follow api worker
$C ps -a
```

## N0 (ticket N01)

Installation N0, fresh and empty, which N02 starts from, is: blocks 0, 2, 3, 4a, 5, 6. Nothing is loaded.
