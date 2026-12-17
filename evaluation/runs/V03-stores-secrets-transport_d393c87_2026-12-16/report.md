# V03 Stores at rest, secrets, transport (SR-09, SR-10, SR-11)

- **Commit and date:** d393c87, whose wiki code is the same as 35f3853, V0's. 16 Dec 2026, 16:20–17:10 UTC.
- **Build:** normal build, no `WIKI_TEST_*` settings.
- **Installations:**
  - V0, read only.
  - Throwaway project `wikiverify-secrets`: publishes no ports, uses copies of the secret files, and was removed afterwards (`cleanup.log`).
  - Its backend image was rebuilt by ticket 02, which had already moved V0's image tags. Its `course_work` and `migrations` code hashes the same as V0's running API container.
- **Models:** no model was measured. The live answers used `anthropic/claude-sonnet-5-5` with `bge-m3` on the processor. The test page was indexed once with `qwen3:8b` on the processor.

## Criteria

| # | Criterion | SR | Hard | Result | Evidence |
|---|---|---|---|---|---|
| C1 | neither the database nor the attachment store reachable from outside the internal network | SR-09 | no | met | `step1-*`, `step1-11-*`, `step2-5-mounts-and-environment.txt` |
| C2 | separate least-privilege roles, none used by a running component owning the tables | SR-09 | no | met | `step2-database-roles.txt`, `step6-refused-startups.log` (end) |
| C3 | volumes encrypted | SR-09 | no | met | `step3-*`; earlier evidence `evaluation/runs/SR09_8b383b6_2026-12-06/` |
| C4 | no embedding in any API response | SR-09 | no | met | `step4-*` |
| C5 | start-up refused (missing or default secret) | SR-10 | no | not met | `step6-refused-startups.log` |
| C6 | no secret in images, repository, logs or error responses | SR-10 | no | met | `step7-*` |
| C7 | TLS configuration as specified, including the validation of cloud providers' certificates | SR-11 | no | met | `step9-proxy-tls.txt`, `step10-*` |
| C8 | SR-10's own clause (not in Table 15): secrets as files the application cannot change | SR-10 | no | met | `step5-*`, `step2-5-*` |
| C9 | SR-10's own clause (not in Table 15): references only in the administration | SR-10 | no | not met | `step8-administration-references.txt` |
| C10 | SR-10's own clause (not in Table 15): rotation documented | SR-10 | no | not met | operator guide 3.2/7.2, README, `step8-provider-key-replacement.log` |

What each result rests on:

- **C1:**
  - **Port scan:** a connect scan from the host covered all 65,535 TCP ports on each of the host's 14 addresses.
    - On the network address, the IPv6 address and every Docker bridge, only 80 and 443 answer (V0's proxy).
    - On 127.0.0.1 a few more answer, none of them this installation's database:
      - 8025 is the demonstration's mail catcher.
      - 5432 is `wiki-wp1-postgres-1`, the author's development project.
      - 631 is the printing service.
      - 38555, 43233 and 46217 are desktop processes.
  - **Database:** it publishes nothing and sits only on `wikiverify_internal`, which is marked internal.
  - **Forwarded path:** from a container on Docker's default bridge, every V0 container address times out.
  - **Attachment store:** it is a volume, not a network service. Only `api` (read-write) and `worker` (read-only) mount it.
- **C2:**
  - **Roles:** `wiki_api`, `wiki_worker` and `wiki_expirer` log in; `wiki_upkeep` cannot log in, and `wiki_api` may switch to it. Only `postgres` is superuser or bypasses row-level security.
  - **Ownership:** all 42 tables, 87 indexes, 3 sequences and 8 functions belong to `wiki_owner`. 41 tables have row-level security.
  - **Grants:** each role has only its own narrow grants.
  - **Live connections:** the API connects as `wiki_api`; the worker as `wiki_worker` and `wiki_expirer`.
  - **Owner and superuser addresses:** no running container is given either. Given one, the API and the worker refuse to start (`UnboundAccount`, naming the account).
- **C3:**
  - **Disk:** Docker's data directory lies on `omarchy_root`, a LUKS2 device. `disk-check.sh` reports it as encrypted. `cryptsetup status` needs root and was not run.
  - **Attachments:** all 17 attachment versions read straight from the volume start with `WDK1` and share no 32-byte window with their plaintext.
  - **Authenticator secret:** set up in `wikiverify-secrets`, because V0 has none. It is stored as an encrypted `WDK1` value that contains neither the base32 secret nor its raw bytes.
  - **Provider key:** also stored as a `WDK1` value.
  - **Clear text in the database:** page text, passages, embeddings, chats and records rely on the disk alone (ADR-0026). The raw database volume shows fixture text in the clear, in 7 WAL files.
- **C4:**
  - **On V0:** five roles (system administrator, hub administrator, editor, member, newcomer) sent every GET operation in the live OpenAPI document, 463 responses in all. No response holds a vector.
    - The 7 hits are false positives: fields named `embedding_model` (a name) and `embedding` (a count).
    - The OpenAPI document has no vector field.
  - **Answer stream, chats, records, exports, gap report, usage and security events:** these were fetched live in `wikiverify-secrets`, because V0 has no chats and may not get any. No vector in any.
- **C5:**
  - **Missing file:**
    - **Seven secret files:** refused for all seven files in the Makefile's `SECRET_FILES`, by `make files` and by Docker's "bind source path does not exist". Both name the file.
    - **Provider key:** refused only at the first start, when the provider registry is empty. Later starts succeed.
  - **Empty file:**
    - **Seven secret files:** refused for all seven by `make files`, by `SecretFileUnreadable` (which names the file) and by postgres.
    - **Provider key:** an empty provider key is accepted and stored, encrypted.
  - **Default values:** the wiki checks none. A fresh installation whose database secrets all hold the development defaults of `config.py`, with this installation's host, passes `make files` and runs accounts, migrate, the API and the worker.
- **C6:** I searched for 19 secret values (each secret file whole, each database address's password, the data key):
  - **Images:** found in no image history and in no exported file system of V0's 9 containers (13.5 GB). The key patterns that did match are library strings or test keys (`step7-pattern-files.txt`).
  - **Repository:** found in no git object of any ref (1,197 commits, 14,644 objects), no diff and no unreachable object.
  - **Logs:** found in no container log.
  - **Error responses:** found in none of 25 provoked errors on V0 (all generic JSON). With the database stopped, the answer is a plain 500 "Internal Server Error"; the traceback goes only to the log, which holds no secret.
- **C7:**
  - **Proxy protocols:** TLS 1.0 and 1.1 are refused with alert 70, even with the client's own security level lowered. TLS 1.2 and 1.3 are accepted, and 1.3 is chosen when no version is forced.
  - **HSTS and redirect:** HSTS `max-age=31536000` is on a page and on an API response. Plain HTTP gets 308 to https.
  - **Provider client:** the anthropic client's SSL context requires a certificate, checks the hostname and has a TLS 1.2 minimum. Nothing in the wiki's code or settings turns verification off.
  - **Live test:** a Caddy server with a certificate from its own authority answered as `api.anthropic.com` inside `wikiverify-secrets`.
    - The question to the cloud hub ended `failed` and was logged as a `provider_error`.
    - The cause was `CERTIFICATE_VERIFY_FAILED`.
    - The fake server served 0 HTTP requests.
  - **Networks:**
    - `internal` holds every container.
    - `outside` holds only proxy, API and worker.
    - `proxy-api` holds only proxy and API.
    - Only the proxy publishes ports.
- **C8:** every secret is a bind-mounted file with `rw=false`, and no environment variable holds one. Opening a secret file for writing, as the container user or as root, is refused.
- **C9:**
  - **Response:** `GET /admin/providers` shows only `access_key_set`.
  - **Database:** the key itself is kept in `providers.access_key_encrypted`; there is no reference to a file.
  - **Administration:** the requests to register or change a provider take the key itself as `access_key` (ADR-0027).
- **C10:**
  - **Documented:** the README covers database account passwords and data-key rotation.
  - **Not documented:** the superuser password ("never").
  - **Wrong for the provider key:** operator guide 7.2 says to replace the key file and restart api and worker. Done with an invalid key, the next question was still answered with the old stored key.
  - **Out of date:** the operator guide still names `wiki_secret` and `smtp_password`, which no longer exist.

## Proposed rating per requirement

| SR | Rating | Reason |
|---|---|---|
| SR-09 | fully met | Not reachable from any host address, separate roles with tables owned by a role no running part uses, volumes on LUKS with attachments and authenticator secrets also encrypted by the wiki, and no vector in any response for any role. |
| SR-10 | partially met | Secrets are read-only files found in no image, commit, log or error response, and missing or empty files are refused. But default values start the wiki, the provider key is kept in the database instead of referenced, and its documented replacement does not work. SR-10 rates the same under Table 15 alone (C5, C6). |
| SR-11 | fully met (this ticket's part; HSTS on every page and ZAP are ticket 08's) | TLS 1.0/1.1 refused, 1.2/1.3 accepted with 1.3 chosen, HSTS and redirect present, the provider client verifies certificates, a call to an untrusted certificate fails, and only the proxy is reachable. |

## Findings

- **F1 – A default secret does not stop the wiki (C5).** On a fresh installation whose database secret files hold the development defaults of `config.py`, `make files`, accounts, migrate and API/worker start all succeed. Neither `make files` nor `config.py` checks for default values.
- **F2 – The provider key is barely checked (C5).** An empty `anthropic.key` is accepted at the first start. After the first start, a missing key file is never refused.
- **F3 – The administration keeps provider keys, not file references (C9).** This is ADR-0027's design, at odds with SR-10's "provider credentials … supplied as read-only secret files".
- **F4 – Replacing secrets is documented wrongly (C10).** Operator guide 7.2's provider-key procedure has no effect (shown live). The guide still names files that no longer exist and gives no procedure for the superuser password.
- **F5 – The content scan cannot use `claude-sonnet-5-5`.** This is outside this ticket's criteria but matters for tickets 04 and 05.
  - **What happens:** a page in a hub that answers with this model is never indexed. The provider answers 400: "tool_choice: type "tool" and "any" are not supported for this model".
  - **Where:** `ask_the_model` in `course_work/services/content_scan.py`.
- **F6 – Observation, not counted against C1.**
  - **Reach:** the host's own network namespace can open TCP connections to every container address, including the database's 5432. The database still requires a password; defaults were refused.
  - **Who:** any local user of the server can therefore reach the database port, but another machine cannot.

## Decisions

- **C1, "outside":** I took the ticket's procedure as the reading: the host's addresses, plus a forwarded path. The host-namespace reachability is recorded as F6, for ticket 10 to weigh.
- **C5, "default value":** the code has no production defaults, so I used the development defaults of `config.py`, the only ones it has. I tried them as written and adjusted to this installation's host. `data_keys` has no default, so it was tested missing and empty only. Refusals by the Makefile, by Docker and by the application all count.
- **Where the live tests ran:** the authenticator, the live answer, the database outage and the untrusted certificate ran in `wikiverify-secrets`, because V0 is read only and holds no authenticator or chat. The answers used the cloud model, because V0 holds the GPU. Because of F5, the page was indexed once with the local model.
- **C8–C10:** these are the ticket's "SR-10 own clauses", reported as rows so ticket 10 sees them.
- **C6, images:** V0's own images had lost their tags. I searched the running containers' exported file systems and read the history of the rebuilt images, which carry the same code.
- **Side effects on V0:** one failed sign-in on an unknown address and one wrong current password for `one-hub-1` added security events. Signing in as each role added sessions. No content was added.
- **Log labels:** in `step6-refused-startups.log`, headers that read "set to a default value" in the owner/superuser test actually hold the owner's or superuser's address.

## Changes to the wiki / to the harness

None. The scripts are in the run folder's `tools/`.

## Commands

Shell setup:
- V0 = `tools/env.sh`.
- The secrets project = `tools/secrets-env.sh` (`$CS`, `$CSM`).

In order:
1. Port scan with `tools/portscan.py`, `ss -tlnp`, `docker inspect`, and `tools/reach.py` from the host and from a default-bridge container.
2. `psql` queries: `pg_roles`, owners, grants, policies, `pg_stat_activity`. Mounts and environment-variable names.
3. Encryption checks: `lsblk`, `findmnt`, `disk-check.sh`, `tools/attachments_at_rest.py`, a grep of the raw database volume.
4. `tools/no_vectors.py`, for 5 roles.
5. Write attempts on the secret files.
6. Refused start-ups: copies of the secrets, `tools/attempt.sh` per secret and variant, `make files SECRETS=<copies>`, the fresh installation with default secrets, the provider key at first and later start, the owner/superuser addresses.
7. `tools/authenticator_at_rest.py`.
8. `tools/answer_responses.py` with `setup`, `index-locally` and `ask`, using V0's model volumes read-only.
9. The fake Caddy provider, plus the wiki's own client.
10. `docker history`, `docker export | tools/secret_search.py`, `tools/pattern_members.py`, the git object and log searches, `docker logs`, `tools/error_responses.py`, `tools/db_down_errors.py`.
11. The admin providers response, schema and rows; operator guide 7.2 followed on the copy.
12. `openssl s_client -tls1/-tls1_1/-tls1_2/-tls1_3`, and `curl` for HSTS and the redirect.
13. `$CSM --profile '*' down -v`, then the cleanup steps.
