# V02 Hardening and scans (SR-16)

Commit d393c87 (branch `verification`; wiki code identical to 35f3853, from which V0 was built: `git diff 35f3853
d393c87` touches only `evaluation/` and `.scratch/`). Date 16 December 2026, 16:20–16:40 UTC. Models: none used.
Build: normal build (content scan on), as ticket 01 left V0. Installation: V0 (project `wikiverify`), read only.
Duration: about 20 minutes. Scanners: Trivy 0.77.0 (`make scan`; database as updated at the run), npm 11.21.3
(`npm audit`), pip-audit (latest from PyPI via `uvx`, 16 Dec 2026).

## Criteria

| # | Criterion (Table 15, verbatim clause) | SR | Hard | Result | Evidence |
|---|---|---|---|---|---|
| C1 | container configuration as specified: "programs in the system's own containers run without administrator rights and these containers' own files cannot be changed, no container can gain privileges, limits on the resources each container may use, debug modes off" | SR-16 | no | met | `containers-summary.txt`, `processes.txt`, `compose-config-security.txt`, `cors-and-debug-requests.txt` (debug pages), `tests.txt` |
| C2 | "no critical or high-severity vulnerability in the JavaScript dependencies (checked with npm audit at the high-severity threshold) or in the base images open for longer than the 14 days of SR-16, and none open at the time of the evaluation" | SR-16 | no | not met | `npm-audit.txt` (0), `make-scan.txt` (exit 2), `trivy-json/`, `trivy-summary.txt` |
| C3 | "every known vulnerability in the Python dependencies fixed or covered by a documented exception, because the Python checker (pip-audit) reports no severity" | SR-16 | no | not met | `pip-audit.txt`, `pip-audit.json`, `pip-audit-requirements-all.txt` |
| C4 | "dependency and image scans run on every change (SR-16)" | SR-16 | no | not met | `pipeline.txt` |
| C5 | SR-16 (Table 5): "API input checked against declared schemas and passed to the database only as parameters; API calls accepted only from the application's own origin (CORS); … exact versions of libraries and images pinned" | SR-16 | no | met | `api-inputs-check.txt` (+ `.py`), `cors-and-debug-requests.txt`, `tests.txt`, inspection below |

C1 in detail (running V0: `docker inspect`, `docker top`, `/proc/1/status`):

- Own containers api, worker (user 10001 `wiki`), web (user 1000 `node`): non-root, `ReadonlyRootfs=true` (writes to
  `/app`, `/etc`, `/usr` refused: "Read-only file system"), `cap_drop: ALL` (CapEff 0), only `/tmp` resp.
  `/app/.next/cache` as tmpfs. One-off own services (accounts, migrate, admin, backup, restore, default-models) the
  same by `compose config`. `tei-models` (profile `models`, not running) runs the own image as `0:0`, read-only,
  `cap_drop: ALL`, no-new-privileges: see Decisions.
- All 9 running containers (api, worker, web, proxy, postgres, ollama, reranking, checking, mailpit) and every
  service of `compose config --profile '*'`: `no-new-privileges:true`, not privileged, no `cap_add`, memory, CPU and
  process limits (e.g. api 2 GiB / 2 CPU / 256 pids; ollama 12 GiB / 8 CPU / 512).
- Debug off: api `uvicorn course_work.main:app` (no `--reload`), `WIKI_ENVIRONMENT=production`, FastAPI without
  `debug`; `/api/docs`, `/api/redoc` → 404, `/api/openapi.json` → 401 (sign-in required). web `node server.js`
  (`next-server`), `NODE_ENV=production`. No `debug` in the running Caddyfile; `OLLAMA_DEBUG` unset.
- `tests/test_deployment.py`: 126 passed, 1 failed (F5: a GPU make command, not a container rule); every
  container-rule test passed (no root / read-only / no capabilities, no-new-privileges, limits; 5 project variants
  each).

C2 in detail:

- `npm audit --audit-level=high` in `frontend/`: **0 vulnerabilities** (also with `--omit=dev`). This part holds.
- `make scan`: **exit 2**. Lock files 0; every one of the 7 images fails with HIGH findings that have a fix and are
  not in `.trivyignore.yaml`: wiki-backend 2, wiki-web 2 (`login`/`passwd` CVE-2026-150246, published 15 Dec),
  caddy 8 (incl. `klauspost/compress` CVE-2026-116591, published 26 Oct, 51 days), mailpit 7, ollama 9, TEI 12,
  pgvector 20 (Go stdlib CVE-2026-97044…97053 of 10 Dec; glibc CVE-2026-136270 of 8 Dec; util-linux CVE-2026-53613
  of 14 Oct, 63 days).
- Open beyond that gate: the 33 entries of `.trivyignore.yaml` are all still found (none fixed), 1 of them CRITICAL
  (CVE-2025-68121, Go stdlib in pgvector's `gosu`), several published long ago (CVE-2025-6020 547 days; pgvector
  stdlib entries 69–379 days). `--ignore-unfixed` also hides HIGH/CRITICAL without a fix: wiki-backend 48 (4
  CRITICAL: libglib2.0-0 CVE-2026-58016, libsqlite3-0 CVE-2025-7458, libxml2 CVE-2026-6653, zlib1g CVE-2023-45853),
  wiki-web 7 (1 CRITICAL, zlib1g), TEI 34, pgvector 35, caddy 1; most published more than 14 days ago.

`.trivyignore.yaml` (33 entries, written 2026-12-06): every entry has a reason ("<packages> in <image>; no release
of the image with the fix yet") and `expired_at: 2026-12-20`; **none has expired today** (4 days left). Images
covered: pgvector (25 ids, 21 of them Go stdlib), TEI (CVE-2025-6020, CVE-2026-124851, CVE-2026-85091), caddy and
mailpit (OpenSSL CVE-2026-107494 / CVE-2026-124709, busybox CVE-2026-140044, caddy x/net CVE-2026-78661). Whether a
fixed release of those images exists now was not checked (rule 8: no requests to registries). Full list with dates:
`trivy-summary.txt`.

C3 in detail: `pip-audit` over all 210 locked packages (`uv export --frozen --all-groups --all-extras`): **39 known
vulnerabilities in 6 packages, all production dependencies**: filelock 4.2.12 (30, fix 4.3.0), setuptools 81.0.0 (3,
fix 83.0.0 / 84.1.0), orjson 3.11.9 (3, no fix), multidict 6.7.1 (1, fix 6.9.1), pydantic-settings 2.14.1 (1, fix
2.14.2), accelerate 1.14.0 (1, no fix). No documented exception exists for Python (`.trivyignore.yaml` covers images
only; no pip-audit ignore list anywhere). torch 2.12.1+cpu and torchvision 0.27.1+cpu could not be audited (not on
PyPI under those versions). Trivy's scan of `uv.lock` reports 0 because it counts only HIGH/CRITICAL with a fix.

C4 in detail: no `.github/`, no other CI file (GitLab, CircleCI, Jenkins, Drone, Azure, Bitbucket, Travis,
Woodpecker, Forgejo/Gitea), no pre-commit / husky / lefthook configuration, no `core.hooksPath`, no non-sample hook in
`.git/hooks`. Scans run only when someone types `make scan`. **Under the repository's later wording "before every
release"** (`docs/sr-16-report.md`, README command table): the means exist (`make scan`, manual, documented as
"before every release"), but nothing gates a release on it and no record shows it ran before each release (tags
`wp1-done`, `predefence-1`, `predefence-2`, `course-work-final` carry no scan record): **unchecked** under that
reading; and a release made today would not pass it (exit 2, C2).

C5 in detail:

- Schemas: 119 API routes, 152 declared parameters (path, query, header, cookie, body, dependencies included): none
  typed `Any` / `dict` / `list` / untyped, no endpoint reads the raw body (`request.json/body/form/stream`); checked
  inside the api container (`api-inputs-check.py`). Bodies are Pydantic models (`course_work/schemas.py`), forms
  typed `Form` / `File`.
- Parameters: every `text(...)` / raw `execute` in `course_work/` read. String-built SQL exists only without user
  input: `services/search_index/_ranking.py` (builds bind-parameter names `:hub_0…` and a constant ORDER BY),
  `first_system_administrator.py` (constant table name), `database_accounts.py` (setup command: constant role names,
  passwords from the operator's secret files, quoted), `models.py` DDL (constant table names). Every user value is a
  bound parameter.
- CORS: `WIKI_CORS_ORIGINS=https://localhost` on V0. With `Origin: https://evil.example`: preflight → 400 without
  `Access-Control-Allow-Origin`; GET → no `Access-Control-Allow-Origin`; a changing POST → 403 `foreign_origin`.
  Own origin `https://localhost`: preflight 200 with `Access-Control-Allow-Origin: https://localhost`.
  `tests/test_only_from_own_pages.py` 9/9, `tests/test_the_openapi_document.py` 3/3.
- Pinning: `uv.lock` (`uv sync --locked`), `frontend/package-lock.json` (`npm ci`); base images by tag and digest
  (`python:3.13.18-slim-bookworm@sha256:…`, `node:24.23.0-bookworm-slim@sha256:…`, `uv:0.13.7@sha256:…`);
  third-party images by exact tags (caddy 2.11.9, pgvector 0.8.7-pg18, ollama 0.40.21, TEI cpu-1.10.1 / cuda-1.10.1,
  mailpit v1.34.1); Trivy 0.77.0.

## Proposed rating per requirement (this ticket's criteria only)

| SR | Rating | Reason |
|---|---|---|
| SR-16 | partially met | Containers, schemas, parameters, CORS and pinning hold, but high/critical vulnerabilities are open in every image, 39 known Python vulnerabilities have neither a fix nor an exception, and no pipeline runs the scans on every change. |

ZAP (SR-16's share in ticket 08) is not part of this rating.

## Findings

**F1 `make scan` fails at evaluation (C2).** Steps: from the repository root, `make scan` → exit 2. HIGH findings
with a fix, not in `.trivyignore.yaml`, in all 7 images, among them the wiki's own (`login`/`passwd` CVE-2026-150246
in the Debian base of wiki-backend and wiki-web; the running api, web and postgres carry `1:4.13+dfsg1-1+deb12u2`,
checked by `dpkg-query` in V0) and caddy's `klauspost/compress` CVE-2026-116591, published 51 days ago. Evidence
`make-scan.txt`, `trivy-summary.txt`.

**F2 High/critical vulnerabilities open in the images beyond the gate (C2).** 33 ignored ids still present (1
CRITICAL; several published months to 1.5 years ago), plus HIGH/CRITICAL without a fix that `--ignore-unfixed` never
shows (wiki-backend 4 CRITICAL, wiki-web 1). Table 15 asks for none open; the gate (fixed-only, exceptions) is
narrower. Evidence `trivy-json/*.json`, `trivy-summary.txt` (script `trivy-summary.py`).

**F3 Python dependencies: 39 known vulnerabilities, no exception (C3).** Steps: `uv export --frozen --all-groups
--all-extras --no-hashes --no-emit-project -o req.txt && uvx pip-audit --disable-pip --no-deps -r req.txt` → 6
packages, 39 ids (filelock 30). `make scan` does not see them (Trivy filters by severity). Evidence `pip-audit.txt`.

**F4 No automated pipeline (C4).** No CI file or hook in the repository; scans are manual. Evidence `pipeline.txt`.

**F5 (outside the criteria) One test of `tests/test_deployment.py` fails on Linux.**
`test_the_embedding_model_the_operator_names_is_kept_on_the_processor_in_the_runtimes_container`: the Makefile's
`embedding-on-processor` recipe carries a backslash-newline inside single quotes, so the docker stand-in records two
lines and the test's `[asked] = …splitlines()` fails; the command itself is valid shell. Steps: `.venv/bin/python -m
pytest tests/test_deployment.py -k embedding_model_the_operator`. Evidence `tests.txt`. (The 52/52 of 6 December ran
on Windows without `make`, where this test is skipped.)

Observations (not defects under Table 15's words): most request schemas ignore unknown fields (Pydantic default; only
`HubModelsChange` and `LimitChange` forbid them) – undeclared fields are dropped, never used; Debian packages of the
own images (`apt-get upgrade`, `libgl1`, `age`, `postgresql-client-18`) are not pinned, so a rebuild can differ; the
third-party containers run as their images ship (root, writable root file system), which Table 15 does not forbid
(it names the system's own containers).

## Decisions

- **"The system's own containers"**: the containers running the wiki's own images. `tei-models` (one-off model
  download, profile `models`, own image) runs as uid 0, but with every capability dropped, no-new-privileges and a
  read-only root; Linux administrator rights are capabilities, so it holds none; C1 met. Recorded for ticket 10.
- **"Open" in C2**: present in the image at the time of the evaluation, whatever an ignore file or
  `--ignore-unfixed` says; a 14-day exception does not close a vulnerability (Table 15 grants documented exceptions
  to ZAP alerts and to Python, not to images). Ages counted from publication; under any reading C2 fails on "none
  open at the time of the evaluation".
- **Python audit scope**: every locked package (all groups and extras); all 6 affected packages are production
  dependencies anyway.
- **"Libraries"** in the pinning clause as Table 15 glosses it, "third-party libraries (dependencies)": the lock
  files. Debian packages of the own images noted as an observation.
- **Rule 8**: `npm audit`, `pip-audit` and Trivy's database download query advisory databases (npm registry,
  PyPI/OSV, Trivy's mirror); the ticket's procedure requires them. Nothing but this computer was scanned; no registry
  was asked whether newer image releases exist.
- **Tests needing a database** ran against a throwaway Postgres container (`wikiverify-testdb`,
  pgvector/pgvector:0.8.7-pg18 on 127.0.0.1:55432, removed afterwards), not the development project's database.
- **Images scanned vs. running**: `make scan` re-tagged `wiki-backend` / `wiki-web` (every build step cached, same
  source); V0's containers were not recreated. The vulnerable package versions were confirmed inside the running
  containers.
- The CORS probe sent one POST with a foreign origin to a non-existent `/api/auth/login`: refused by the origin check
  (403) before any route; no sign-in attempted, nothing stored.

## Changes to the wiki / to the harness

None. Evidence scripts in this folder only (`api-inputs-check.py`, `trivy-summary.py`).

## Commands

From the repository root, block 0 of `evaluation/verification/environment.md` pasted (`CA=var/wikiverify-root.crt`):

1. `COMPOSE_PROJECT_NAME=wikiverify PROXY_SUBNET=192.168.255.240/29 make scan > make-scan.txt 2>&1`
2. `docker inspect $(docker ps -a --filter label=com.docker.compose.project=wikiverify --format '{{.Names}}')`,
   summarised (no environment values but debug-related ones) → `containers-summary.txt`
3. `docker top wikiverify-{api,worker,web}-1`; `docker exec … sh -c 'id; grep -E "^(NoNewPrivs|CapEff)"
   /proc/1/status; touch /app/probe /etc/probe /usr/probe'` → `processes.txt`
4. `$C --profile '*' config --format json`, security fields only → `compose-config-security.txt`
5. `grep -i debug` in Caddyfile and compose files; `docker exec wikiverify-ollama-1 env`; `curl --cacert $CA` of
   `/api/docs`, `/api/redoc`, `/api/openapi.json` and the CORS requests → `cors-and-debug-requests.txt`
6. `docker exec -i wikiverify-api-1 python - < api-inputs-check.py` → `api-inputs-check.txt`
7. `grep` for string-built SQL in `course_work/` (`text(f`, `execute(f`, `exec_driver_sql`, `.format(`, `%`,
   `literal_column`, `DDL(`)
8. `cd frontend && npm audit --audit-level=high` (also `--omit=dev`, `--json`) → `npm-audit.*`
9. `uv export --frozen --all-groups --all-extras --no-hashes --no-emit-project --format requirements-txt -o
   pip-audit-requirements-all.txt`; `uvx pip-audit --disable-pip --no-deps -r … --desc` (and `-f json`) →
   `pip-audit.*`
10. Trivy 0.77.0 without `--ignore-unfixed` and without the ignore file, `--format json --skip-db-update`, over the
    lock files and each image of `docker compose --env-file production.env -f compose.production.yaml -f
    compose.demo.yaml --profile '*' config --images` → `trivy-json/`; `python3 trivy-summary.py trivy-json` →
    `trivy-summary.txt`
11. `docker run -d --rm --name wikiverify-testdb -p 127.0.0.1:55432:5432 -e POSTGRES_PASSWORD=…
    pgvector/pgvector:0.8.7-pg18`; `WIKI_TEST_DATABASE_URL=postgresql+asyncpg://postgres:…@127.0.0.1:55432/course_work_test
    .venv/bin/python -m pytest -p no:cacheprovider -v tests/test_deployment.py tests/test_only_from_own_pages.py
    tests/test_the_openapi_document.py` → `tests.txt`; `docker stop wikiverify-testdb`
12. CI search → `pipeline.txt`
