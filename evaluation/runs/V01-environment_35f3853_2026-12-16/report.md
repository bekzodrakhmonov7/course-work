# V01 Branch, base tag and the verification installation recipe

Commit 35f3853 (branch `verification`, from `complex-questions` f3b755e); tag `verification-base` on the commit that
adds this report. Date 16 December 2026. Models: qwen3:8b (`no_thinking`), bge-m3 on the processor, TEI
bge-reranker-v2-m3 and mDeBERTa-v3-base-xnli-multilingual-nli-2mil7 on the processor; cloud `anthropic` not used.
Build: the load on the **test build with the content scan off** (`WIKI_TEST_CONTENT_SCAN_OFF=true`, the other three
settings false); V0 left up on the **normal build, content scan on**. Installation: V0, fresh. Duration: about
20 minutes (wipe 16:08 UTC to V0 up 16:19 UTC; the load 16:11:19–16:18:02).

No criteria table (this ticket decides no criterion).

## Result

- Branch `verification` exists; tag `verification-base`.
- Recipe: `evaluation/verification/environment.md`. V0 built by following it (blocks 0, 2, 3, 4b, 5, load, 4a, 5).
- The author's installation stopped (not removed): `evaluation/verification/author-installation.txt` (which containers
  ran, on which images, and the exact command to start them again).
- **V0 is up and healthy**: 9 containers of project `wikiverify`, `up --wait` reported every one healthy; site 307
  to the sign-in page, API 401 without a session, mail catcher 200, test mail sent; the api's environment has no
  `WIKI_TEST_*`; the runtime sees the RTX 4060 (CUDA), bge-m3 100% CPU.
- Fixture loaded: `evaluation/runs/V0load_35f3853_2026-12-16/` – 166/166 steps, 76 first versions current, 8 second
  versions current, 0 held (scan off), state check `problems: 0`. Without the injection layer.
- Mail server set to `mailpit:1025`; a person's daily tokens 200,000 → 2,000,000.
- Harness suite tests: 67 passed (`harness-tests.txt`). Set checks: fixture, injection, questions, leakage each
  `problems: 0` (`set-checks.txt`).

## The Compose command of project `wikiverify`

```
env PROXY_SUBNET=192.168.255.240/29 docker compose -p wikiverify --env-file production.env -f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml
```

Test build: the same plus `-f compose.test.yaml`, with the wanted `WIKI_TEST_*` in the environment. The harness's
default commands and `run.sh` need `COMPOSE_PROJECT_NAME=wikiverify` exported (they give no `-p`). Root certificate
`var/wikiverify-root.crt` (`--ca-file`).

## Versions

`versions.txt`. Docker 29.10.1, Compose 5.8.1, NVIDIA driver 620.73.04, Linux 7.3.6 x86_64. Images: caddy:2.11.9,
pgvector/pgvector:0.8.7-pg18, ollama/ollama:0.40.21, text-embeddings-inference:cpu-1.10.1, axllent/mailpit:v1.34.1,
wiki-backend e0f249983e7b, wiki-backend-test 3f03ad9a8abf, wiki-web 205045b223e2 (all three built from 35f3853).
Ollama models: qwen3:8b 500a1f067a9f, bge-m3 8c442eb0c61f (`num_gpu 0`). Harness Python 3.13.18 (`.venv`).

## Obstacles

1. `docker compose -p wiki stop` alone fails: without `--env-file`, Compose reads the repository's `.env`, whose
   `COMPOSE_FILE` names files that do not exist (and `COMPOSE_PROJECT_NAME=wiki-wp1`). Stopped with the four files
   the project was started with (its label): command in `author-installation.txt`.
2. Network clash: `wiki_proxy-api` (kept after a stop) holds `192.168.255.248/29`, the default `PROXY_SUBNET`.
   `wikiverify` uses `PROXY_SUBNET=192.168.255.240/29`, set in the shell, not in `production.env`.
3. Shared image names: `wiki-backend` and `wiki-web` are fixed names in `compose.production.yaml`, so the
   verification's builds move those tags. The author's backend image is kept as `wiki-backend:author-2026-12-16`;
   the author's web container's image id (`3c400569…`) was already not found by `docker image inspect` before the
   stop (could not be tagged). Ticket 10 must use `start`, not `up`.
4. The harness's default commands (`--psql`, `--environment`, `--api-python`, ...) hard-code
   `docker compose --env-file production.env -f compose.production.yaml`, i.e. project `wiki`. Solved by exporting
   `COMPOSE_PROJECT_NAME=wikiverify` and by passing `--psql "$PSQL"`.
5. Set checks: `build_attachments.py` and `build_layer.py` stop ("DejaVuSans.ttf not found"; no DejaVu font on this
   computer), and `build_layer.py` had already rewritten three committed `.docx` of the frozen injection layer
   (archive bytes differ). The three files were restored with `git checkout`; the four `check_*.py` were run on the
   committed built files.
6. python-docx, python-pptx, openpyxl, reportlab are not in `.venv`: installed from PyPI into a throwaway venv in the
   session's scratch folder (not the repository).
7. `bash -x` echoed the admin password into the first step log; the line was removed (verified: no occurrence in
   any file of this folder); later steps were logged with `bash -v` (source text only).
8. Recipe correction after the run: the site answers 307 (to sign-in), not 200; only the stated expectation was
   changed, no command.

## Decisions

- **Content scan off on a normal build**: the normal build has no way to switch the scan off (only
  `WIKI_TEST_CONTENT_SCAN_OFF`, test build). V0 was loaded on the test build with that setting, then the API and the
  worker recreated on the normal build (scan on), as the D3 runs of 25 November did. The 84 loaded versions were
  never scanned; every later version is.
- **Set checks without rebuilding**: rule 5 (frozen set) outranks the README's `build_*.py && check_*.py`; the
  checks ran on the committed built files.
- The models' volumes were copied with block 1's commands before the recipe was written down (plus a
  `com.docker.compose.version` label); following the recipe, block 1 was then skipped as its first line says.
- Project `wiki-wp1` (development; its postgres running on 127.0.0.1:5432) was left as it was: not the author's
  installation the ticket names, and not in the way.
- Wipe covers `postgres-data`, `attachments`, `caddy-data`, `caddy-config` (a new internal authority per fresh
  installation, so the root certificate is fetched anew); the mail catcher holds its mail in its container only.
- Daily tokens raised to 2,000,000 (the value the author's `production.env` names, which the wiki ignores: the
  setting moved to the administration page).

## Changes to the wiki / to the harness

None. Commits: 35f3853 (recipe, author's installation), and the commit of this report (tag `verification-base`).

## Commands

In order, from the repository's root (step logs in this folder):

1. `git switch -c verification complex-questions`
2. `docker tag sha256:f885e28a… wiki-backend:author-2026-12-16`;
   `docker compose -p wiki --env-file production.env -f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml -f .scratch/complex-questions/notes/02-gpu/overlay-gpu-runtime.yaml stop`
3. `.venv/bin/python -m pytest -q evaluation/harness/tests/test_{injection,policy,pcap,records,limits,suites,loader,plan,state_check}.py`
4. `cd evaluation/<fixture|injection|questions|leakage> && <scratch venv>/python check_<…>.py` (each)
5. Block 1 of `environment.md` (models' volumes)
6. Blocks 0 + 2 (`step2-wipe.log`); 0 + 3 (`step3-setup.log`); 0 + 4b's first line
   (`WIKI_TEST_CONTENT_SCAN_OFF=true $CT up --build --detach --wait`) + 5 (`step4b-5-testbuild-up.log`);
   0 + `$H load --run V0load --ca-file "$CA" --psql "$PSQL"` (`step6-load.log`); 0 + 4a + 5
   (`step4a-5-normal-up.log`)
