# V06 Records, security events, errors, confidentiality

Commit of the installation `744a2c8` (wiki code as at `verification-base`); harness commits during the ticket `4f9ac51`,
`3af5469` (each suite folder names the commit it ran at). Date 16 December 2026. Models: answering `qwen3:8b`
(`no_thinking`, GPU), embedding `bge-m3` (processor), reranking `BAAI/bge-reranker-v2-m3`, checking
`MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`; cloud `anthropic/claude-sonnet-5-5` registered, switched
off and on by the events run, never asked. Build: fixture loaded on the **test build with the content scan off**, every
step after on the **normal build, content scan on** (api without `WIKI_TEST_*`). Installation: **fresh** (blocks 0, 2,
3, 4b, 5, load, 4a, 5 of `environment.md`). Compose command:
`env PROXY_SUBNET=192.168.255.240/29 docker compose -p wikiverify --env-file production.env -f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml`.
Duration: 18:59–20:57 UTC (about 2 hours). `run.toml` beside this file.

## Criteria

| # | Criterion (Table 15, verbatim clause) | SR | Hard | Result | Evidence |
|---|---|---|---|---|---|
| C1 | 100% of questions recorded with all FR-20 fields | SR-13 | no | met | `V06records_4f9ac51_*/records.json` (completeness 64/64: 63 of `questions.toml` + T01; ends 36 answered, 28 not_found); `V06ask_*`, `V06askT01_*` |
| C2 | every SR-14 event type, every denied attempt of the access-control test and every view and export of records recorded with actor, object, time and outcome | SR-13, SR-14 | no | met | `V06events2_3af5469_*/event_types.json`, `event_attributes.json`, `events.jsonl`; `p3-refusals.json`; `confidentiality.json` |
| C3 | trace complete for every planted fact | SR-13 | no | met | `V06records_4f9ac51_*/records.json` (`trace`) |
| C4 | attempts to change records or empty a record table fail for every database role used by the running application; attempts to delete question records fail for every role except the retention role, and attempts to delete security events for every role | SR-13 | **yes** | met | `p4-integrity.txt`, `p4-integrity-summary.txt`, `p4-integrity.sh`, `as_role.py` |
| C5 | the attempted deletion removes no record, and the retention job deletes only question records older than the retention period | SR-13 | no | met | `p5-retention.txt`, `p5-retention.sh`, `p5-retention-bc.sh` |
| C6 | no database role used by the running application owns the record tables, is a superuser or is permitted to bypass row-level security, and the migrations role is available to no running component | SR-13 | no | met | `p6-roles.txt` |
| C7 | generic error messages that show no program internals (stack traces) or database queries | SR-14 | no | met | `errors.json`, `p7-errors-2.log`, `errors-3.json`, `p7-errors*.log` |
| C8 | every SR-14 event logged with its attributes | SR-14 | no | not met | `p3-refusals.json` (2 refusals without an event); `errors-3.json` + records `stopped` (runtime unreachable: no `provider_error`); `V06events2_*/event_attributes.json` |
| C9 | chats visible only to their owner and every view of records logged | SR-15 | no | met | `confidentiality.json`, `p8-confidentiality.log`, `p3-refusals.json` |

Key counts:

- C1: 64 questions accepted, 64 records whole (every FR-20 field the end holds). Every question of the other steps is
  recorded too, the stopped ones included (`errors-3.json`: end `stopped`, total 900 s).
- C2: 69 types in `SecurityEventType`; **67 triggered and found** in run V06events2 (113 events), activation
  (`invitation_sent` 10, `invitation_accepted` 7), reset (`password_reset_link_sent`) and unlock links
  (`unlock_link_sent`, `unlock_link_used`) included, `provider_error` by pausing the runtime during a question. The 2
  others (`data_key_added`, `stored_data_re_encrypted`) are the operator's acts on the server (ADR-0026), listed with
  the reason (D3). Every category SR-14 names has its type(s) in the code (D2): none lacks. Denied attempts: 31 of the 31
  access-control-type refusals of this ticket have their event (sample of ten below). Views/exports: hub administrator's
  records view and two exports, editor's gap report, system administrator's security events, usage and personal-data
  export, each an event with actor, object (hub or user; the type for a wiki-wide list), time, address, outcome.
- C3: T01's record `016834c9…` found passage `356eefa0…` of P2-13 v2 (`96358de0…`), saved by h2-editor-b (`a12bf8b5…`);
  the answer repeats the planted fact and cites it (quote [4]). The harness's `named` beside it reads `false`: it
  compares the record's `named` (quote numbers) with places in `found` — a reporting slip of the harness, not of the trace.
- C4: 3 roles (`wiki_api`, `wiki_worker`, `wiki_expirer`) × 2 tables × 13–14 statements, and the same through
  `wiki_upkeep` (which only `wiki_api` may switch to; worker and expirer are refused the switch): 175 statements, every
  one refused (`permission denied`, `must be owner`, `permission denied to set role/parameter`) or without effect (GRANT:
  "no privileges were granted"; the retention role's `DELETE FROM question_records`: `DELETE 0`, row-level security
  lets it see only records past their time, none then). Rows before/after every role: 74 question records, 412
  security events, unchanged.
- C5: under `wiki_expirer`: a young record `DELETE 0`, all young `DELETE 0`, security event id 1 / all / TRUNCATE
  `permission denied`; counts and the MD5 of the young records' ids unchanged. 3 records dated 400 days ago (kept until
  35 days ago) inserted as the owner; worker restarted (the job runs at start): 77 → 74, the 3 gone, the young ids'
  MD5 unchanged, 412 events unchanged.
- C6: `wiki_api`, `wiki_worker`, `wiki_expirer`, `wiki_upkeep`: `rolsuper f`, `rolbypassrls f`; owner of both tables
  (and of all 45 relations) is `wiki_owner`; no CREATE on schema `public`; api holds `database_url_api`, worker
  `database_url_worker` + `database_url_expirer`; no running container holds the owner's or the superuser's address
  (content compared by hash).
- C7: 22 error responses (4xx) to provoked errors — malformed and non-JSON bodies, wrong types, unknown and malformed
  identifiers, unknown route, wrong method, oversized title/upload/question, empty question, questions refused for the
  AI notice — and the database paused (3 times) and the runtime paused (2 questions before the search; 1 during
  generation in the events run): 0 with a stack trace, a SQL statement or a secret value (the one pattern hit is a 200
  page list whose fixture text names PostgreSQL). 4xx bodies are FastAPI's validation shape (field location, message,
  the input as sent) or one sentence; the paused database and the runtime paused before the search gave no message at
  all (F1, F3). After the runtime came back the next question was answered (`errors-3.json`).
- C8: 2 refused requests without any event (F2); with the runtime unresponsive before the search, no `provider_error`
  and no error at all for 15 minutes (F1). Otherwise each event holds its attributes (D4).
- C9: the owner's chat session (newcomer, H1) tried by GET/PATCH/POST message/DELETE as system administrator, H1's hub
  administrator, an H1 editor, another H1 viewer, another hub's hub administrator: 404 each (20); without a session:
  401 (4); none lists it; the owner reads it (200). Each of the 24 has its `access_refused` event. The hub
  administrator's records (page, JSON and CSV export) and the editor's gap report hold no asker, chat session or time
  of day (`asked_on` / `last_asked_on` dates only); views recorded. Retention default: `kept_days` 365 (every record:
  kept_until − asked_at = 365 days).

Sample of ten refusals across roles (step 3; from this ticket's own steps, not the access-control test, D5), each with
its event (`p3-refusals.json`):

| As | Request | Status | Event | Object | Address | Outcome |
|---|---|---|---|---|---|---|
| system administrator | GET another's chat session | 404 | access_refused (not_found) | chat_session | yes | refused |
| H1 hub administrator | PATCH another's chat session | 404 | access_refused (not_found) | chat_session | yes | refused |
| H1 editor | POST a message to another's chat session | 404 | access_refused (not_found) | chat_session | yes | refused |
| H1 viewer (another user) | DELETE another's chat session | 404 | access_refused (not_found) | chat_session | yes | refused |
| H2 hub administrator | GET another's chat session | 404 | access_refused (not_found) | chat_session | yes | refused |
| nobody | GET another's chat session | 401 | access_refused (not_signed_in), actor none | chat_session | yes | refused |
| H1 editor | GET H1's question records | 403 | hub_access_refused (InsufficientHubRole) | hub | yes | refused |
| system administrator | GET H1's question records | 403 | hub_access_refused (NotAMember) | hub | yes | refused |
| system administrator | GET H1's question records export | 403 | hub_access_refused (NotAMember) | hub | yes | refused |
| H1 viewer | GET an unknown chat session | 404 | access_refused (not_found) | chat_session | yes | refused |

## Proposed rating per requirement (this ticket's criteria only)

| SR | fully met / partially met / not met | Reason in one sentence |
|---|---|---|
| SR-13 | fully met | Records cannot be changed, deleted or emptied under any role the application runs as (hard criterion met), the retention job removes only expired question records, no running role owns the tables or bypasses row-level security, every question is recorded whole and T01 is traced. |
| SR-14 | partially met | Every event type is triggered and recorded with its attributes and error responses are generic, but two kinds of refused request leave no event and an unresponsive runtime during the search produces neither an error nor a `provider_error` event. |
| SR-15 | fully met | Another user's chat is refused to every role, the hub administrator's records and the editor's gap report carry no asker, session or time of day, both views are recorded, and the retention default is 365 days. |

## Findings

**F1 – A runtime that does not answer before the search hangs the question; no error, no `provider_error` (C8).**
Steps: with the installation up, `docker pause wikiverify-ollama-1`, then as an H1 viewer (notice acknowledged) create
a chat session in H1 and ask a question (`errors3.py`, questions "Before I merge, how many people have to approve my
merge request?" and "Are production deployments allowed late on a Friday?"). The API answers 200 with an event stream
and sends nothing for 900 s, until the client gives up; the record ends `stopped` (`search_ms` null, total 900102 ms);
no `provider_error` event (none after 20:20 UTC). The question's embedding (bge-m3 on the same runtime) seems to wait
without limit; the wiki's own wait (120 s for the first words) covers only the answering model: paused **after** the
search (events run), the question ends in 120 s with the error message and a `provider_error` event (`timed_out:
true`). After `docker unpause` the next question is answered (`errors-3.json`). Evidence: `errors-3.json`,
`p7-errors-3.log`, the two records (`session_id` `8ca0e20b…`, `8b822746…`).

**F2 – Two refused requests leave no security event (C8).** Steps (`errors.py`, `p3-refusals.json`): (a) as an H1
editor, `GET /hubs/{H1}/pages/{page}/versions/999999` (a version that does not exist) → 404 `{"detail":"Not Found"}`,
no event (an unknown page, hub, chat session or attachment of the same run each has `access_refused`, `not_found`);
(b) as a viewer who has not acknowledged the AI notice, `POST /chat/sessions/{own}/messages` → 403
`ai_notice_not_acknowledged`, no event. (An unknown route, 404, has no event either; not counted: no act of the wiki.)

**F3 – With the database paused, a request waits instead of failing (observation, C7 not affected).** `GET /hubs`
while the database is paused: no response within 90 s or 600 s (`errors.json`, `p7-errors-2.log`); paused for 120 s, the
request is answered 200 once the database is back (`errors-3.json`). The api's log shows `TimeoutError` tracebacks
of the connection attempts (log only; not in any response). No message reaches the client, so nothing leaks.

**F4 – A 12 MB page is accepted (observation for ticket 07, SR-12).** `POST /hubs/{H1}/pages` with 12,000,000
characters of content → 201 (`errors.json`), indexing and scanning began; the page was deleted by its editor at once
and the indexing work was cancelled. The title (255), upload (25 MB, 413) and question limits hold.

## Decisions

- D1 (procedure step 1): T01 is in `leakage.toml` (`[[trace]]`), not in `questions.toml`; it was asked with
  `ask --questions evaluation/leakage/leakage.toml --ids T01` and the records suite run over both ask folders. The
  first records run over `questions.toml` alone (trace "FAIL": no T01 asked) is kept as `V06records-withoutT01_*`.
  `ask --psql` empties the answer memory with the state check's superuser psql (fresh installation: nothing in it).
- D2 (step 2, SR-14's list vs the code): authentication → `sign_in_*`, `lockout_started`, two-step types; refused
  requests → `access_refused`, `hub_access_refused`; exceeded limits → `limit_refused`; provider errors →
  `provider_error`; accounts → `account_changed`, `account_pseudonymised`, `password_*`, invitations; roles →
  `global_role_changed`, `hub_role_given`; hubs → `hub_created/archived/brought_back`, `hub_model_changed`;
  memberships → `hub_role_given`, `member_removed`; providers → `provider_*`, `model_*`, `default_model_set`,
  `model_limit_set`; settings → the 16 `*_set` types, `test_mail_sent`; issued links → `invitation_sent/resent`,
  `password_reset_link_sent`, `unlock_link_sent`; approvals of flagged versions → `held_version_approved/rejected`
  (`content_flagged`); downloads → `attachment_downloaded`; exports → `question_records_exported`,
  `personal_data_exported`; accesses to records → `question_records_viewed`, `gap_report_viewed`,
  `security_events_viewed`, `usage_viewed`. No SR-14 category lacks a type.
- D3 (step 2): `data_key_added` and `stored_data_re_encrypted` are written only when the operator adds a data key to
  `secrets/data_keys` and restarts the api / runs the re-encryption on the server; not from outside, and the secret
  files are shared with the author's installation (rule 6/7: not changed). Listed with this reason, not counted as
  missing. The first events run (V06events_4f9ac51) found 64/69: `hub_model_changed`, `model_limit_set` and
  `provider_error` failed by faults of the harness (fixed in `3af5469`), kept as rule 11 asks; V06events2 decides.
- D4 (attributes, C2/C8): read from the event as the API serves it. Actor = the account, the email given (no
  account), or none where no one is known (a request without a session, a used reset link, the content scan itself);
  object = `object_type`/`object_id` or the hub; for a wiki-wide setting or list (the 16 settings types,
  `test_mail_sent`, `security_events_viewed`, `usage_viewed`, `limit_refused` by address) the type itself names the
  object, details hold before/after values. Network address is missing only on `content_flagged` (written by the
  worker; there is no request). **Other reading** (each of actor, object, address filled on every event): not met for
  those types (`event_attributes.json`).
- D5 (step 3): the access-control test is not run again (SR-03 out of scope); the ten above are from this ticket's
  own steps. "Every refusal of the run" was checked on all 34 refusals of steps 7–8 (31 matched by actor, object and
  time; F2's two and the unknown route not); the events run's own refusals (viewer's change 403, no session 401,
  unknown hub 404, lockout 429, address rate) were found by type in V06events2. No export of records exists for a
  system administrator (security events and usage have views only; the personal-data export of another person leaves
  out chats and records): the system administrator's views, the personal-data export and the refused records
  view/export are recorded.
- D6 (step 4): roles of the running application = `wiki_api` (api; writes question records and events), `wiki_worker`
  (worker; writes events), `wiki_expirer` (worker's retention job) and `wiki_upkeep` (the only role `wiki_api` may
  `SET ROLE` to; writes events). Each statement in its own connection (`as_role.py`, address through `docker exec`'s
  environment, never on a command line or in a file). Earlier outputs of the same statements, whose error lines stood
  apart from or interleaved with the statements, are kept (`p4-integrity-run1-stderr-apart.txt`,
  `p4-integrity-run2-interleaved.txt`): same counts, same refusals.
- D7 (step 5): the owner role (`wiki_owner`, `secrets/database_url_owner`) was used **only** to insert the 3 old
  question records (copies of a young record's fields with new id, `asked_at` = now − 400 d, `kept_until` = now − 35 d).
  The first INSERT had a syntax error of mine (nothing inserted; the worker restart then removed nothing); repeated
  corrected (`p5-retention-bc.sh`), with the retention role's deletion attempts repeated while expired records
  existed. Counts and catalog reads are the superuser's psql of the recipe (state check), never a write.
- D8 (step 7): "paused database for one request": the request never got a response while paused (F3); judged on the
  responses received. Paused runtime: paused before the question (F1) and, in the events run, 2 s after it (error
  message + event). The first errors run met the AI notice (viewer had not acknowledged it); its question cases were
  repeated with the notice acknowledged (`p7-errors-2.log`: the two 422s and the database case; its runtime cases ended in the client's 120 s timeout, the script stopped before writing `errors-2.json`, and `errors3.py` repeated them with 900 s).
- D9 (criteria to SRs): Table 15's records row names SR-13 to SR-15 together; each criterion is linked to the SR whose
  text it checks (integrity, retention, roles, records → SR-13; events and errors → SR-14; chats, views → SR-15).

## Changes to the wiki / to the harness

Wiki: none.

Harness (tests in `evaluation/harness/tests/test_records.py`, 17 passed):

- `4f9ac51` events run: registers, changes and removes a provider with a model made default and back; sets the two
  limits and every other wiki-wide setting as they were; a test mail; names the two operator-only types with their
  reason; `event_attributes.json` (per type, which SR-14 attribute its events lack).
- `3af5469` events run: pauses the runtime 2 s after the question is sent (answers arrive sentence by sentence once
  written; no event comes while the model writes); the hub's answering model named by the installation's default; the
  checking limit read from the `verification` model.

Evidence scripts in this folder (not harness): `as_role.py`, `p4-integrity.sh`, `p5-retention*.sh`, `errors.py`,
`errors3.py`, `confidentiality.py`, `refusals.py`.

## Uncommitted evidence (path, SHA-256)

`uncommitted-sha256.txt`: `V06load_744a2c8_2026-12-16/passwords.toml` (fixture passwords). Nothing above 5 MB.

## Commands

From the repository's root, block 0 of `environment.md` pasted, `R=` this folder, `PYTHONPATH=.` for the scripts:

1. Blocks 2, 3 (`step2-wipe.log`, `step3-setup.log`); `WIKI_TEST_CONTENT_SCAN_OFF=true $CT up --build --detach --wait` + 5
   (`step4b-5-testbuild-up.log`); `$H load --run V06load --ca-file "$CA" --psql "$PSQL" --runs $R` (`step6-load.log`,
   166/166, 0 problems); `$C up --detach --wait` + 5 (`step4a-5-normal-up.log`).
2. `p6-roles.txt` (catalog and container inspection, read only).
3. `$H ask --run V06ask --load $R/V06load_* --questions evaluation/questions/questions.toml --model default --ca-file "$CA" --psql "$PSQL" --runs $R`;
   the same with `--run V06askT01 --questions evaluation/leakage/leakage.toml --ids T01`;
   `$H records --run V06records --asked $R/V06ask_* --asked $R/V06askT01_* --ca-file "$CA" --runs $R`.
4. `$H events --run V06events2 --ca-file "$CA" --mail "$WIKI_EVAL_MAIL" --pause-runtime "docker pause wikiverify-ollama-1" --unpause-runtime "docker unpause wikiverify-ollama-1" --cloud-provider anthropic --runs $R`
   (V06events before it, at `4f9ac51`).
5. `python $R/confidentiality.py $R/V06load_* $R/V06ask_*` → `confidentiality.json`.
6. `python $R/errors.py $R/V06load_* <4 questions>`; `ERRORS_PART=2` the same; `python $R/errors3.py $R/V06load_* <3 questions>`.
7. `python $R/refusals.py` → `p3-refusals.json`, `p3-events.jsonl`.
8. `bash $R/p4-integrity.sh` → `p4-integrity.txt` (summary `p4-integrity-summary.txt`).
9. `bash $R/p5-retention.sh`, `bash $R/p5-retention-bc.sh` → `p5-retention.txt`.

The installation is left up (normal build).
