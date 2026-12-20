# N05 Export and pseudonymisation; installation on a clean host (NFR-10, NFR-09)

Folder named by 8342860, the head when the ticket began (the wiki's code is unchanged since e6a5330); harness commits
0dda493, 48855e4. 20 December 2026, 10:00–11:55 UTC. Models: `qwen3:8b`, `bge-m3`, `BAAI/bge-reranker-v2-m3`, the
mDeBERTa checking model, all on the processor. Build: normal.
Installations: **A** project `wikiverify` as N04 left it (fresh, no GPU overlay; `env.sh` of N04's folder).
**B** clean hosts of their own: a virtual machine (Ubuntu Server 24.04 cloud image, qemu/KVM run from a container,
16 processors, 18 GB, 90 GB disk, no GPU), then a privileged container of `ubuntu:24.04` with Docker inside (the
trial of the one-command script). `wikiverify` was stopped before B and is left stopped. `run.toml` beside this file.

**The with-GPU clause is unchecked**: this computer's GPU is unusable until a reboot ("Unchecked" below).

## Criteria

| # | Criterion (Table 15, verbatim clause; Table 4 where marked) | NFR | Hard | Result | Evidence |
|---|---|---|---|---|---|
| N05-C1 | "export complete" | 10 | no | **not met** | The person's own export against the database, per kind of Table 4: account 1/1, memberships 2/2 (two hubs), chats 6/6, chat messages 20/20, question records 10/10, page versions 3/3, attachment versions 1/1; **sessions 0 of 11: the export has no place for them**. Ids of memberships, records and versions equal. By the README's own list (no sessions): complete. `data/export-compared.json`, `export-own.json` |
| N05-C2 | "name and e-mail removed from the account" | 10 | no | **met** | Account after: "Former user d51657ab", `former-user-<id>@pseudonymised.example`, inactive; 11 sessions → 0, the open session 401; asked again: the same pseudonym; asked by the member: 403. `data/pseudonymise.json` |
| N05-C3 | name and e-mail "nowhere else left" (ticket: every table, the attachment store, what the API shows) | 10 | no | **met** | Before: e-mail in `users`, `invitations`; name in `users`; both in the API's account, 21 security events, 3 versions. After: **0 hits** of e-mail, its part before @, name and first name in 43 tables (each row as JSON), the attachment store (names, metadata, bytes) and the API's lists; these show the pseudonym (security events 22, versions 3, members of both hubs). Question records name no asker, before or after (`asker_id` points at the account). 14 existing tests pass (`data/existing-tests.txt`). `data/pseudonymise.json`, `api-shows-*.json` |
| N05-C4 | "personal data are held only in accounts, sessions, memberships, chats, records and version authorship" (Table 4) | 10 | no | **not met** | The API's process log names the person by e-mail beside the account's id in every security-event line: 23 lines with the member's address, **still there after pseudonymisation** (F-A2). In the database also: invitations, failed sign-ins, security events (actor, address typed, source address), password resets, AI-notice acknowledgment (F-A4). `data/logs/api.log` |
| N05-C5 | "removed after the retention period (SR-15)" (Table 4) | 10 | no | **met** | Cited, not run again: V06-C5 met ("the retention job deletes only question records older than the retention period", `V06-records_744a2c8_2026-12-16/p5-retention.txt`). Expired sessions are deleted (`services/sessions.py:41`). Chat messages have no period (F-A3) |
| N05-C6 | "hubs with employees' personal data are 'local only' or use only the cloud providers that the system administrator has registered (SR-08)" (Table 4) | 10 | no | **met** | Cited: V05-C1 (hard) met, 0 requests to the cloud provider from a "local only" hub, embedding included; V05-C3 met. V05-C4 (registration without the recorded agreement) is not met there and stays SR-08's |
| N05-C7 | "installation from the developer guide on a clean Linux x86-64 host ... without a GPU" | 09 | no | **not met** | `guides/operator-guide.md` sections 2–3 typed word for word: six places where it fails or lacks a step (F-B1, B2, B4, B5, B6, B7), and the guide is not in the repository (F-B0). `clean-host/work/guide-transcript.log` |
| N05-C8 | "all services start" | 09 | no | **not met** | With the limits the repository ships: `make up` ends "Healthy" in 74 s, then `checking` (2g) and `reranking` (4g) are killed for memory again and again: 11 and 10 restarts within 3.5 min. With `RERANKING_MEMORY=12g`, `CHECKING_MEMORY=4g`: 10 services running, 0 restarts, `tls-front` ended 0. `work/08-crash-loop.txt`, `12-after-memory-2.txt`, `22-host-checks.txt` |
| N05-C9 | "only the reverse proxy is reachable from outside (ports 80 and 443)" | 09 | no | **met** | nmap from outside the host, TCP 1–65535: open 80, 443 and 22 (the host's own ssh, there before the installation); 65,532 closed. `ss -ltnup`: nothing else beyond the loopback. Only `wiki-proxy-1` publishes ports (80, 443). Container host (no ssh): 80 and 443 only. `work/23-nmap-tcp.txt`, `22-host-checks.txt`, `26-live-checks.txt` |
| N05-C10 | "secrets exist only as files" | 09 | no | **met** | 33 values of 15 secret files: 0 in `docker inspect` of 11 containers (environment and whole output), 0 in the Compose configuration, `production.env`, `providers.toml`, 0 in the file system, history and configuration of the 7 images; control: found in `/run/secrets` (9 lines). `work/22-host-checks.txt` §4 |
| N05-C11 | "a question is answered by the local model" (without a GPU) | 09 | no | **met** | After the steps of C7: "The replacement costs 12 euros." with its quote, `ollama/qwen3:8b`, on premises, `100% CPU`, 34.8 s (first sentence 34.1 s; page indexed in 142 s). Container host: 27.8 s. `work/20-question.json`, `20-ollama-ps.txt`, `21-question-records.txt` |
| N05-C12 | "with every cloud provider disabled" / "no function needs an external cloud service" (Table 4) | 09 | no | **met** | The guide's default registers 0 cloud providers, 0 key files. Capture on the host's only link during the answered question (3 min 20 s): 0 packets sent by the host, 0 DNS lookups (control: a lookup and a request made on purpose are seen). No provider's name among the 40 DNS names of the whole installation. Container host: 187 packets, all to the asking computer. `work/24-capture-summary.txt`, `25-dns-names-asked.txt` |
| N05-C13 | "Installed with Docker Compose on one Linux server ... configured through settings read at start-up" (Table 4) | 09 | no | **met** | One Compose project on one host; `production.env` is read at `make up` (the two memory limits took effect at the next `make up`); `providers.toml` at the first start only (F-B6). `work/27-state-at-end.txt` |
| N05-C14 | "installation ... on a clean Linux x86-64 host with ... a GPU": all services start, a question is answered by the local model | 09 | no | **unchecked** | This computer's GPU fails until a reboot: `nvidia-smi`: "Driver/library version mismatch"; a container with `--gpus all`: `libEGL_nvidia.so.620.73.04: no such file`. Prepared: one command (below) |

## Proposed rating per requirement (this ticket's criteria only)

| NFR | Rating | Reason |
|---|---|---|
| NFR-09 | **partially met** | Installed with Compose on a clean host without a GPU it answers by the local model with nothing leaving the host, only 80/443 open and secrets only as files; but not from the guide as written, two services do not stay up with the shipped memory limits, and the GPU clause is unchecked. |
| NFR-10 | **partially met** | Name and e-mail are removed from the account and from every table, the attachment store and the API's lists; but the export leaves out the sessions, and the API's log keeps the address beside the account's id. |

## Findings

Part A (NFR-10):

- **F-A1. The export holds no sessions** (C1): 11 rows of `sign_in_sessions` (start, last use) for the person; the
  export's keys are `account, memberships, chat_sessions, question_records, page_versions, attachment_versions`.
  Also not in it: the security events the person caused (18) or that are about their account (19, with the source
  address), the invitation, the AI-notice acknowledgment, the password reset asked for. A system administrator's
  export of another person leaves out chats and records by design and says so.
- **F-A2. The API's log keeps the e-mail address, linked to the account's id** (C4): every security event is also a
  log line `Security event <type> ... user <id> by '<e-mail>' from <address>`. 23 lines with the member's address,
  before and after pseudonymisation; the pseudonym is made from the same id, so whoever reads the log (Docker keeps
  50 MB a container; the log destination when one is named) can name the pseudonymised person. Steps:
  `docker compose logs api | grep -c n04.member` after `POST /users/<id>/pseudonymise`.
- **F-A3. Chat messages have no retention period**: only question records are removed (V06-C5); the chat keeps the
  same questions and answers until its owner deletes it (`docs/security-requirements.md`, SR-15, open question).
- **F-A4. Personal data in the database outside the six places of Table 4**: `invitations.email`,
  `failed_sign_ins.email`, `security_events` (actor, `actor_email` of an address without an account,
  `source_address`), `password_resets`, `unlock_links`, `authenticators`, `recovery_codes`, `remembered_browsers`,
  `ai_notice_acknowledgments`, `deletions.deleted_by_id`, and who made or changed a page, an attachment, a
  membership, a hub's archiving. Pseudonymisation rewrites the invitation and deletes the failed sign-ins.
- **F-A5.** A sign-in tried with the old address after pseudonymisation writes that address into a security event
  again (`actor_email`, 1 row, made by this ticket's check after the search): as the README says it does.

Part B (NFR-09), the guide's gaps in the order met, each with the smallest step that got past it:

- **F-B0. The guide is not in the repository**: `guides/` is excluded (`.git/info/exclude`), so a fresh clone has no
  operator guide (README "Deployment" is there). Read from the author's working tree.
- **F-B1. The first `make models` on a server without the wiki's image fails**: the build's output is taken for the
  list of models (`fetching: #1 [internal] load local bake definitions ...`), then `Error: 400 Bad Request: invalid
  model name`, `make: *** [Makefile:154: models] Error 1`. Seen at each of the three first runs that got that far (the virtual machine, container runs 2 and 3). A defect of the
  `Makefile`, not of the guide. Step: `make models` typed again. `work/03-make-models.log`.
- **F-B2. 3.1 gives the runtime's address as `http://ollama:11434`**: `make models` then says "The default answering
  model qwen3:8b is not fetched: its provider 'ollama' (ollama, http://ollama:11434) is not the local runtime at
  https://ollama" (the same for `bge-m3`). Step: `address = "https://ollama"` (README, "A first installation").
- **F-B3. 3.1, 3.2, 3.7 describe the older build** (nothing failed): the `WIKI_SMTP_*` lines and `WIKI_MAIL_FROM`
  are ignored with five warnings at every start (mail is set on the page Mail, which the guide does not say);
  `make secrets` writes no `wiki_secret` and no `smtp_password` (now `data_keys`, certificates); 3.7 shows six
  containers, there are ten and one that ends.
- **F-B4. With the shipped limits two services do not stay up** (C8): `checking` killed at 2g, `reranking` at 4g and
  again at 10g (10.45 GB at warm-up), `oom=true`, exit 137, while `make up` had said "Healthy" for both. Neither
  the guide nor the README says so. Step: `RERANKING_MEMORY=12g`, `CHECKING_MEMORY=4g` in `production.env`,
  `make up`.
- **F-B5. `make up` returns about five minutes before the wiki can answer**: the reranking model warms up for
  5 min 5 s on its two processors; no health check waits for it. Step: wait for `Ready` in `logs reranking`.
- **F-B6. 3.1 names no address for the reranking and checking providers**; the example's are the development ones
  (`http://127.0.0.1:8081`, `8082`). Every question then ends "The wiki cannot judge now which parts of the
  documentation fit your question." And there is no way back: `providers.toml` is read at the first start only
  (section 6's "restart both after every change" changes nothing), and the page Providers refuses (422 "its address
  is the operator's"). Step, on an installation with nothing in it: `make down`,
  `docker volume rm wiki_postgres-data`, the two addresses in `providers.toml` (`https://reranking`,
  `https://checking`), `make setup`, `make admin`, `make up`. `work/07-question-1.json`, `13`, `14`,
  `15-database-anew.log`.
- **F-B7. A new installation's two limits are placeholders (0.5)** and the guide does not speak of them: the
  question ended "not found" without the answering model (best relevance score 0.073). Step: as system
  administrator on the page Providers, the relevance limit 0.0006 and the checking limit 0.1543 (those of the
  answer runs of 18 December; the second was entered without showing it was needed).
  `work/16-question-4-not-found.json`.
- **F-B8. The guide's sizes are the older build's**: disk "4.5 GB images + 6 GB models": measured 15.4 GB images,
  11.5 GB volumes, 10.7 GB build cache (36 GB of the disk used). Memory "16 GB a comfortable minimum": 16 of
  17 GiB in use with the models loaded; at the first start the starter page's content scan failed three times
  ("content scan model failed") while the reranker warmed up. `work/27-state-at-end.txt`, `28-warnings.txt`.
- **F-B9. Seen, not installability**: with a shorter page the model's right answer "The replacement access card
  costs 12 euros." was removed twice by the checking model (probability 0.0022 against the limit 0.1543), so the
  user saw no answer. With the smoke check's page (`nfr-environment.md`, step 7) the answer stood.
  `work/17-question-5.json`, `18-question-6-removed.json`, `21-question-records.txt`.

## Unchecked, and how to run it

**N05-C14, the clause "with a GPU"**, and with it the guide's section "GPU" (`make up GPU=1`). After a reboot, with
`wikiverify` stopped:

```sh
bash evaluation/verification/n05/clean-host-container.sh gpu
```

It makes a clean host (privileged `ubuntu:24.04` with `--gpus all`; inside: Docker by Docker's instructions, the
NVIDIA Container Toolkit by NVIDIA's), clones the branch from a bundle, types the guide with the steps of F-B1 to
F-B7 (`host-guide.sh`), `make up GPU=1`, asks the question from this computer under a capture, runs
`host-checks.sh` and nmap, and writes `gpu-clean-host/result.txt` in this folder: one line per clause, whether
`ollama ps` showed `qwen3:8b` on the GPU, and `RESULT:`. Exit 0: every clause holds; 2: the GPU still fails here;
4: the GPU cannot be given to a container inside the clean host. Where `GPU=1` gives no answer (8 GB, other
programs on the GPU) it tries `make up GPU=runtime` and says so. It publishes no port on this computer. About
15 to 25 minutes. Remove with `... gpu remove`.

**Tried here without the GPU** (`... nogpu`, the same script, unattended, 14 minutes, "every clause holds":
`nogpu-clean-host/`). The lines for the GPU alone (toolkit inside, `--gpus all`, `GPU=1`, the look at `ollama ps`)
are untried. On exit 4 the ticket's fallback remains, by hand: a fresh clone in a new folder here, with
`COMPOSE_PROJECT_NAME=wikin05gpu` and another `PROXY_SUBNET` in the shell (the Compose file names the project
`wiki`, the author's), `sh host-guide.sh <bundle> runtime`; the report must then say that host is not clean.

## Decisions

- **The developer guide** is `guides/operator-guide.md` (sections 2, 3), with README "Deployment" as its reference;
  typed word for word, the example values of 3.1 included (mail lines, `the-mail-password`).
- **C1** is decided by the ticket's reading (every kind of Table 4 present, counts equal); the README's list is
  beside it. **C3** covers what the ticket names (tables, attachment store, what the API shows); the log is C4.
  **C4**: Table 4's "only" read literally; with the log left out, and security events, invitations and credentials
  counted to "accounts" and "records", it would be met.
- **C7 and C8 are rows of their own**; C9 to C13 are judged on the installation once it stood. C8 is "not met"
  because the limits the repository ships do not keep two services up on this host, whatever the guide says.
- **The clean host** is a virtual machine (the first preference): the published Ubuntu 24.04 cloud image (SHA-256
  in `work/cloud-image.sha256`), a new disk, qemu with KVM run from a container, a bridge of its own (10.77.0.2);
  from this computer only the bundle of `verification` (head 0dda493). Docker 29.10.2, Compose 5.8.1 and make
  installed by Docker's instructions (`01-prerequisites.sh`): the guide names them without commands. 18 GB because
  this computer had no more free; the guide asks 16.
- `make admin` got its four answers from the input (no terminal); the password was made in the host and never left
  it. The question was asked with the standard library alone (`n05/nfr_n05_ask.py`), in the virtual machine.
- **The question** is the smoke check's of `nfr-environment.md`. Seven attempts in the virtual machine: 1 to 3
  error (F-B6), 4 not found (F-B7), 5 and 6 answered but removed (F-B9, a shorter page of mine), 7 answered. All kept.
- **The second clean host** (container, Docker inside) is the trial of the one-command script, three runs: 1 a fault
  of the harness (the inner Docker could set no memory limit: the cgroup step was added), 2 `make models` typed
  again by hand (F-B1, then built into the script), 3 unattended. All three folders kept. It is not counted as a
  second measurement of C7, only as support of C9 to C12.
- Part A's failed sign-in before pseudonymisation was refused by the request limit, so `failed_sign_ins` held no
  row here; that clause rests on the existing test (`test_after_pseudonymisation_no_table_holds_the_name_or_the_email`).
- Rule 8: the clean hosts fetched images, packages and models from the internet, as the ticket says; nmap scanned
  only the clean hosts' addresses.
- Evidence stays uncommitted except `report.md`, `verdict.toml`, `run.toml`. No file above 5 MB.

## Changes to the wiki / to the harness

- Wiki: none.
- 0dda493 `feat(harness)`: `evaluation/verification/nfr_n05.py` (export compared, search before and after
  pseudonymisation), test `evaluation/harness/tests/test_nfr_n05.py`.
- 48855e4 `feat(harness)`: `evaluation/verification/n05/` (`clean-host-container.sh`, `host-prerequisites.sh`,
  `host-guide.sh`, `host-checks.sh`, `capture-summary.sh`, `nfr_n05_ask.py`, `as_administrator.py`, `vmhost/`),
  tests of `nfr_n05_ask.py` in the same test file (5 pass). The shell scripts have no test: they were run.

## State left

- `wikiverify`: **stopped** (`stop`), every container and volume kept; one account pseudonymised, the hub
  "Kestrava finance" added. Project `wiki`: not touched, stopped. `hex.service`: not touched, active.
- Removed: the virtual machine (container `n05-vmhost`, volume `n05cleanhost` with its disk), the container hosts
  and their volumes, image `n05-vmhost`, the throwaway test database, `var/n05/`.
- Remaining: image `ubuntu:24.04` (was there), this folder, `evaluation/verification/n05/`.

## Commands

```sh
R=evaluation/runs/N04-usability-browsers-logs_420c0d8_2026-12-20; . $R/env.sh
R5=evaluation/runs/N05-data-protection-installability_8342860_2026-12-20
N=".venv/bin/python evaluation/verification/nfr_n05.py --out $R5 --ca-file $CA --member-file $R/setup.json"
$N prepare; $N export; $N pseudonymise                       # part A: data/
# tests/test_pseudonymising_an_account.py tests/test_exporting_a_persons_data.py against a throwaway pgvector container
$C stop
# part B, the virtual machine
docker build -t n05-vmhost evaluation/verification/n05/vmhost
git bundle create var/n05/verification.bundle verification
docker run -d --name n05-vmhost --device /dev/kvm --device /dev/net/tun --cap-add NET_ADMIN --sysctl net.ipv4.ip_forward=1 \
  -v n05cleanhost:/vm -v $PWD/$R5/clean-host/work:/work -v $PWD/var/n05:/bundle:ro n05-vmhost
sh $R5/clean-host/vm 'sh -s' < $R5/clean-host/01-prerequisites.sh
sh $R5/clean-host/g '<each command of the guide>'            # work/guide-transcript.log
sh $R5/clean-host/vm 'cd wiki && sh ~/host-checks.sh'        # evaluation/verification/n05/host-checks.sh
docker exec n05-vmhost nmap -sT -Pn -n -p- --reason 10.77.0.2
docker exec n05-vmhost sh /capture-summary.sh /work/question.pcap 10.77.0.2
# part B, the container host (the trial of the command for the GPU)
bash evaluation/verification/n05/clean-host-container.sh nogpu
uv run --group evaluation pytest evaluation/harness/tests/test_nfr_n05.py
```
