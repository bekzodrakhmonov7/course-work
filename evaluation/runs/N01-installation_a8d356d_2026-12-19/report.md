# N01 Installation of the current build

Commit a8d356d (recipe; the wiki's code is e6a5330's), 19 December 2026, normal build, project `wikiverify`.
Models: `qwen3:8b` (no_thinking), `bge-m3` (processor), `BAAI/bge-reranker-v2-m3`, mDeBERTa checking model; runtime
`ollama/ollama:0.40.24`. Installation: built fresh three times by the recipe (first trial, smoke, final N0).
Duration: about 20 minutes (13:00 to 13:18 UTC).

**N0 is running, fresh and empty**: 1 user (the first system administrator), the Starter Hub with its page "Getting
Started" (1 passage, indexed), 0 attachments, 0 chat sessions, 0 question records, 1 message in the mail catcher (the
recipe's test mail). `N0-state.txt`, `build3-N0-blocks-2-to-6.log`.

## Criteria

None: this ticket decides no criterion of Table 15 (`verdict.toml`).

## Proposed rating per requirement

None.

## What was done

1. **Project `wiki`** was found *running* (every container up for 3 minutes; its proxy restarting, as the spec
   foresaw). State recorded in `evaluation/verification/author-installation-2026-12-19.txt`, then `stop` only. No
   volume, no `down`. All nine containers are `Exited`.
2. **`make secrets`** (additive): wrote `internal_ca.crt/.key`, `internal_{api,web,ollama,reranking,checking}.crt/.key`,
   `postgres_certificate`, `postgres_key`, the folder `log_destination`; every secret that existed was `kept`.
3. **Recipe** `evaluation/verification/nfr-environment.md`, carried out word for word (the logs show each line as
   read): `build2-blocks-1-to-7.log` (wipe, build, set up, up, settings, empty state, smoke),
   `build3-N0-blocks-2-to-6.log` (the final N0).
4. **Smoke** (`build2-blocks-1-to-7.log`, block 7): hub "Smoke hub" and page "Office guide" made through the API,
   index state `done` after 11 s (content scan on), the question "How much does a replacement access card cost?"
   answered in 2.6 s: "The replacement costs 12 euros." with quote 4 of "Office guide" (version 1), `grounded: true`,
   model `ollama/qwen3:8b`, on premises.
5. **The harness's routes into the installation**, each run once (`build2-harness-routes.log`, script
   `harness_check.py`): `ask --environment`, `--ollama-tags` (after the fix), `--ollama-ps`, `--psql` (empties answer
   memory), `--api-python` (account `wiki_api`, `ssl True`), and the volume loader on a volume of 5 accounts, 1 hub,
   2 pages, 1 attachment (`mini-volume/`: invitations read from the mail catcher, the attachment through the malware
   scanner, 3 versions held by the content scan and approved, state check 0 problems, 10 passages).
   `run.sh --dry-run` prints commands that fit the build.
6. Wipe and build again: N0.

## Findings

Not defects decided here; what the next tickets must know.

- **F1. The GPU is not free.** The desktop program `/usr/bin/hex` (pid 1966, the author's) holds 2405 MiB of the
  8 GB. `qwen3:8b` therefore runs `41%/59% CPU/GPU` (22 of 37 layers on the GPU; 100% GPU in the answer runs of
  18 December), and in builds 1 and 2 it failed to load twice at the first start (`cudaMalloc failed: out of
  memory`, HTTP 500 from the runtime; the starter page's content scan failed twice, `done` at attempt 3, about 4
  minutes). In build 3 it loaded at once. The verification stops no program of the author's. **Any timing of N02
  (NFR-02, NFR-03, first words) measured so is not the reference configuration's**; N02 must look at
  `nvidia-smi --query-compute-apps=pid,name,used_memory --format=csv` and `ollama ps` first and say what it found.
- **F2. The author's `providers.toml` does not fit a fresh installation of this build**: it registers
  `http://ollama:11434`, `http://reranking:80`, `http://checking:80`, which get no answer. The recipe uses
  `evaluation/verification/nfr-providers.toml` (the same file, the three addresses `https://...`) through
  `WIKI_PROVIDERS_FILE` in the shell. Relevant to NFR-09 (N05): README, "A first installation", step 1 says to change
  the addresses; `guides/operator-guide.md` 3.1 still shows `http://ollama:11434` (and 3.2, 3.6, 3.7 describe the older
  build: `wiki_secret`, `smtp_password`, `tls internal` in `Caddyfile`, six containers).
- **F3. The reranking and checking limits a fresh installation starts with are the registry's placeholders (0.5)**:
  with them the smoke question ended "not found" without the answering model (`build1-block-7-smoke.log`). The
  recipe's step 5 sets those of the answer runs of 18 December (0.0006, 0.1543; `sentences_given=10`,
  `neighbours_each_side=2`) and writes `var/nfr-in-force.json`, equal to
  `in_force_VERfrozen_2026-12-18_0846.json` but for the rebuild and the quote checks.
- **F4. With the content scan on, every generated version of the test volume was held** (3 of 3 in the mini volume)
  and approved by the loader as hub administrator; `seconds_to_index` in `volume.toml` (23 s) is the time until no
  version waited, i.e. until they were *held*, not until they were current. N02 decides how to read it for 4,000
  documents (the earlier D7 load: see its run folder for the build it used).
- **F5. `run.sh` passes no `--ca-file`** to the harness's commands (default `wiki-root.crt`, the author's old
  authority). Not of this build; no NFR ticket needs `run.sh` (NFR-01 and NFR-12 are not run again).
- **F6.** The worker warns at start that `WIKI_USER_DAILY_TOKENS` of `production.env` is ignored (now a
  wiki-wide setting); the recipe sets it through the API (20,000,000, as on 18 December).

## Decisions

- `wipe` keeps `wikiverify_clamav-signatures` (no data of the installation; the mirror limits repeated fetches) and
  removes `wikiverify_tls-front`. "Empty" is therefore: database, attachments, proxy state new.
- Log shipping off (no `WIKI_LOG_DESTINATION_HOST`, the guide's default); malware scanner on (it is no profile in
  this build).
- The folder is named by the recipe's commit a8d356d; N06's two report commits came after it and change no code.
- `user_daily_tokens` 20,000,000 and the two limits follow the runs of 18 December, since those are NFR-01's
  evidence and NFR-03 refers to NFR-01's target.
- `mini-volume/passwords.toml` (accounts of an installation since wiped) and the logs stay uncommitted with the
  rest of the evidence; only `report.md`, `verdict.toml`, `run.toml` are committed.

## Changes to the wiki / to the harness

- Wiki: none.
- aa0603f `fix(harness)`: `asking.DEFAULT_OLLAMA_TAGS` asks `https://ollama/api/tags` checked by
  `/run/secrets/internal_ca` (was `http://ollama:11434`, connection refused). Test:
  `evaluation/harness/tests/test_asking.py::test_the_runtimes_models_are_asked_over_tls_checked_by_the_internal_authority`
  (failed before, passes; the file's 80 tests pass).
- 15b659b, a8d356d: `nfr-environment.md`, `nfr-providers.toml`, `author-installation-2026-12-19.txt`.
- Looked at and found fitting, no change: `--psql` (socket inside the database container, `local ... trust`),
  `--api-python` (TLS by the container's own `PGSSLMODE`), `--ollama-ps`, `policy`/`stack` (no port named),
  `limits`, `sessions`, `volume`, `run.sh` (but F5), mail `none` to `mailpit:1025` (taken, `WIKI_MAIL_CATCHER=true`).
  `policy`, `limits`, `sessions`, `events` were read, not run.

## Commands

```sh
# 1. the author's installation: recorded, then
docker compose -p wiki --env-file production.env -f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml -f .scratch/complex-questions/notes/02-gpu/overlay-gpu-runtime.yaml stop
# 2. secrets (additive)
make secrets
# 3. the recipe, evaluation/verification/nfr-environment.md; run.sh (this folder) sources block 0, then each block
bash run.sh 1 2 3 4a 5 6 7        # build 2: fresh, smoke
PYTHONPATH=. .venv/bin/python harness_check.py evaluation/runs/N01-installation_a8d356d_2026-12-19/mini-volume
bash run.sh 2 3 4a 5 6            # build 3: N0, left running
# harness test
uv run --group evaluation pytest evaluation/harness/tests/test_asking.py
```

Block 0 (the environment of every later ticket):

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
