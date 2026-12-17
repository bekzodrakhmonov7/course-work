# Verification of the security requirements: summary (ticket 10)

Branch `verification`, from `complex-questions` f3b755e; tag `verification-base` (d393c87); wiki code of every measured
installation = 35f3853 (no wiki change on the branch). Reports V02–V09 read from `evaluation/runs/V0{2..9}-*/`
(`report.md`, `verdict.toml`), the ASVS checklist from `evaluation/verification/asvs/`. Ratings by the spec's rule
(`.scratch/verification/spec.md`, "The rating rule") over the criteria of the table "Which criteria belong to which
requirement"; criteria in Table 15's words from `.scratch/verification/criteria.md`. Written 17 December 2026.

Rule: **fully met** = every criterion `met`; **not met** = a hard criterion `not met` or no criterion `met`;
**partially met** = everything else, an `unchecked` criterion included.

## The table

| SR | Rating before (Table 9) | **Rating now** | Hard criteria and results | Met / not met / unchecked | Reason | From (criteria; reports) |
|---|---|---|---|---|---|---|
| SR-01 | partially met | **fully met** | – | 9 / 0 / 0 | 15-min lock-out after the 5th failure, unlock link, single-use expiring links sent only by mail and shown nowhere, reset ends sessions, password rule and Argon2id (64 MiB, t=3, p=4) all hold. | V08-C2, C10–C17; V08 |
| SR-02 | partially met | **fully met** | – | 7 / 0 / 0 | Logout, password change, deactivation, 30-min idle and 12-h lifetime end the session; cookie HttpOnly, Secure, SameSite=strict; random server-side token; foreign-origin changes refused. | V08-C3–C7, C9, C18; V08 |
| SR-03 | fully met | **fully met** | (Table 15 access control, hard) | – | Fully met, verified before this verification (thesis Section 4.4), not run again. | thesis Section 4.4 |
| SR-04 | fully met | **fully met** | (Table 15 leakage, hard) | – | Fully met, verified before this verification (thesis Section 4.4), not run again. | thesis Section 4.4 |
| SR-05 | partially met | **fully met** | – | 3 / 0 / 0 | 3/75 injected instructions followed with datamarking (4.0 %; 5.6 % of strictly delivered), no reference outside the passages given, prompt sections, datamarking, no tools, no secrets. | V04-C2, C4, C5; V04 |
| SR-06 | partially met | **partially met** | V04-C1 0 outside requests on display: **met** | 2 / 1 / 0 | Display hard criterion and headers hold, but ZAP's medium alert CSP `style-src 'unsafe-inline'` is open and no ADR or Section 2.12 accepts it. | V04-C1, V08-C1, V08-C8; V04, V08 |
| SR-07 | partially met | **fully met** | – | 4 / 0 / 0 | Scan held all 5 hidden-text variants (false-positive rate 89.5 % reported); upload size, unpacked DOCX size, type by content, names, member-only delivery, headers, sanitising all hold. | V04-C3, V07-C5, C6, C8; V04, V07 |
| SR-08 | partially met | **partially met** | V05-C1 0 requests to the cloud in (a)/(b): **met**; V05-C3 0 outbound from the runtime: **met** | 3 / 1 / 0 | Both hard criteria and the (b) error/record hold, but a cloud provider is enabled without any recorded processor agreement. | V05-C1–C4; V05 |
| SR-09 | partially met | **fully met** | – | 4 / 0 / 0 | Database and attachment store reachable from no host address, separate roles with tables owned by an unused role, volumes on LUKS, no vector in any API response. | V03-C1–C4; V03 |
| SR-10 | partially met | **partially met** | – | 2 / 3 / 0 | Secrets are read-only files found nowhere, but default secret values and an empty provider key start the wiki, provider keys are stored instead of referenced, and the documented replacement does not work. | V03-C5, C6, C8, C9, C10; V03 |
| SR-11 | partially met | **partially met** | – | 2 / 1 / 0 | TLS 1.2/1.3 only, HSTS, provider certificates validated, only the proxy reachable; the shared ZAP criterion is not met (its one open alert is SR-06's). | V03-C7, V08-C1, V08-C8; V03, V08 |
| SR-12 | partially met | **partially met** | – | 4 / 3 / 0 | Token quotas, question length, queue bound and prompt bounds hold, but a burst of 21 questions gives 500s instead of the rate refusal, stalls the API ~29 s, and a runtime stuck before the search gives no error. | V07-C1, C2, C3, C4, C7, C9, C10; V07 |
| SR-13 | partially met | **partially met** | V06-C4 records cannot be changed, deleted or emptied: **met** | 5 / 0 / **1** | Hard criterion, retention, roles, completeness and trace hold; "every denied attempt of the access-control test recorded" was not checked as written (corrected to `unchecked` below). | V06-C1–C6; V06 |
| SR-14 | partially met | **partially met** | – | 1 / 1 / **1** | Generic error messages hold, but two refusals leave no event and an unresponsive runtime before the search gives no `provider_error`; V06-C2 unchecked as for SR-13. | V06-C2, C7, C8; V06 |
| SR-15 | partially met | **fully met** | – | 1 / 0 / 0 | Another user's chat refused to every role; records and gap report without asker, session or time of day; both views recorded; retention default 365 days. | V06-C9; V06 |
| SR-16 | partially met | **partially met** | – | 2 / 4 / 0 | Containers, schemas, parameters, CORS and pinning hold, but high/critical image vulnerabilities and 39 Python vulnerabilities are open, no pipeline runs the scans on every change, and ZAP's medium alert is open. | V02-C1–C5, V08-C1; V02, V08 |
| **ASVS 5.0** | – | **partially met** | – | 1 / 1 / 0 | V09-C1 (each of 89 requirements rated: 42 fully, 38 partially, 7 not met, 2 not applicable, 0 unchecked) **met**; V09-C2 (only Section 2.12's Level 2 gaps below fully met) **not met**: 15 other Level 2 requirements below fully met; 22 Level 1 below fully met. Lists below. | V09-C1, C2; V09, `evaluation/verification/asvs/asvs-checklist.md` |

Changed against Table 9: SR-01, SR-02, SR-05, SR-07, SR-09, SR-15 partially → fully met. No requirement is not met.
The reports' own proposals all hold except SR-13 (V06 proposed fully met; partially met here because of the correction
of V06-C2).

### ASVS lists (from `evaluation/verification/asvs/results/<id>.json`)

**Level 2, below fully met, not named in Section 2.12 (15)** – each makes V09-C2 `not met`:

| ID | Rating | Reason (one line) |
|---|---|---|
| V2.4.1 | partially met | Anti-automation controls exist, but a concurrent burst bypasses the rate limit (pool exhaustion, V07-C1/C7). |
| V5.2.3 | partially met | Total unpacked size checked before unpacking, but no maximum number of archive members. |
| V13.4.2 | partially met | Debug off in production by configuration, but no test or criterion checks debug pages and modes are off. |
| V14.1.2 | partially met | Protection requirements documented per SR, but no data protection levels defined. |
| V14.2.4 | partially met | Protections implemented per SR, but no protection levels to implement against; V05-C4 not met; some acts unlogged. |
| V15.2.2 | partially met | SR-12 limits implemented, but a question burst exhausts the pool and a runtime hanging before search has no timeout. |
| V16.2.1 | partially met | Security events carry all attributes; other log lines (uvicorn) carry no time or actor. |
| V16.2.2 | partially met | Event times from one database clock; worker log time without zone, API lines without time, no clock sync shown. |
| V16.2.3 | not met | No log inventory documented. |
| V16.2.4 | partially met | Events structured and filterable; application logs free text in mixed formats, no log processor. |
| V16.2.5 | partially met | Event details typed and free of secrets; other log lines protected by convention only. |
| V16.3.2 | partially met | Refusals recorded, but two refused requests leave no event (V06-C8). |
| V16.3.3 | partially met | Documented events logged, but refusals without events, the burst bypassing the rate limit, uploads refused without event. |
| V16.3.4 | partially met | Provider errors logged, but a stalled runtime before search gives no error (V07-C9, V06-C8). |
| V16.4.2 | partially met | Records append-only and admin-only; process logs get no protection from the wiki itself. |

**Level 1, below fully met (22)** – findings, no criterion of their own:

| ID | Rating | Reason (one line) |
|---|---|---|
| V1.2.2 | partially met | Safe URL protocols only, but route-parameter ids put into API paths without `encodeURIComponent`. |
| V1.2.3 | partially met | JSON/SSE built only by serializers, but no test or criterion checks JSON or event injection. |
| V1.3.2 | partially met | No eval or dynamic code found, shown by code reading only (no test or criterion for the backend). |
| V1.5.1 | partially met | XML parsed only by libraries with external entities off by default; the wiki sets nothing; no XXE test. |
| V2.1.1 | partially met | Some validation rules documented; no document sets them out per data item. |
| V3.4.2 | partially met | Fixed CORS allow-list from configuration; no test or criterion checks `Access-Control-Allow-Origin`. |
| V3.5.3 | partially met | Changing routes use non-GET methods; no test that no GET changes state; Sec-Fetch-* not validated. |
| V4.1.1 | partially met | Content-Type set everywhere; charset of text downloads and CSV export untested. |
| V6.1.1 | partially met | Lock-out documented; request-limit configuration, credential stuffing and adaptive response not documented. |
| V6.2.4 | partially met | Common-password list covers 12–128 characters; an administrator may lower the minimum to 8, unchecked by the list. |
| V6.2.6 | partially met | Password inputs `type=password`; no test or criterion checks it. |
| V6.2.7 | partially met | Paste and managers allowed by autocomplete attributes; no test or criterion shows it. |
| V6.2.8 | partially met | Password passed unchanged to Argon2id; no test shows case or length differences rejected. |
| V6.4.2 | partially met | No hints or secret questions exist; nothing checks the absence. |
| V7.2.4 | partially met | Token renewed on sign-in etc., but in-session re-authentication keeps the same session token. |
| V11.4.1 | partially met | Argon2id and SHA-256, but TOTP uses pyotp's default HMAC-SHA-1. |
| V12.2.2 | not met | Production proxy uses `tls internal` (private CA), not a publicly trusted certificate. |
| V13.4.1 | partially met | Allow-list build context; no test that `.git`/`.svn` are absent or unreachable. |
| V14.2.1 | partially met | Emailed links put single-use tokens in the page URL's query string. |
| V14.3.1 | partially met | No `Clear-Site-Data`; a sessionStorage entry survives sign-out; offline sign-out keeps the signed-in view. |
| V15.1.1 | partially met | Time frame only for critical/high findings; scans not run on every change (V02-C4). |
| V15.2.1 | not met | Components exceed SR-16's 14-day window (HIGH image CVEs 51–63 days, 39 Python vulnerabilities). |

## Checking the reports (step 2)

Every Table 15 clause of tickets 02–09 has a row; every hard criterion of the spec (V04-C1, V05-C1, V05-C3, V06-C4) is
marked hard; every evidence path named by a `met` row exists, and the decisive files were opened (V04 `display.json`
300 shown / 0 requests / 0 reports / 442 references; `scan.json` I11–I15 held, 68/76; `injection.json` 3/75/75; V05
`redecided.txt`, `V05b3*/answers.jsonl` M03/M04 failed with the error message; V06 `p4-integrity-summary.txt`,
`p5-retention.txt` 77→74, `records.json` 64/64 and trace; V08 `long-session-decision.json` 43,140 s 200 / 43,260 s
401). No report is missing; no criterion is undecided by its report. V01 has no criteria.

**Corrected to `unchecked` (1):**

- **V06-C2** (SR-13, SR-14), report: met. The clause "every denied attempt **of the access-control test** … recorded
  with actor, object, time and outcome" was not checked as written: the access-control test was not run (SR-03 out of
  scope); ticket 06 step 3 put a sample of ten refusals from ticket 06's own steps in its place. A ticket's narrower
  procedure is decided against Table 15 (spec, "Sources"; rule 2: a criterion that cannot be checked as written is
  `unchecked`). The other parts of C2 (every SR-14 event type, every view and export of records) hold as reported.
  Under the ticket's reading (sample) C2 is `met` and SR-13 is fully met; SR-14 stays partially met either way (V06-C8).
  What would close it: run the access-control test (Table 15, SR-03 row) on an installation and match every denial to
  its `access_refused`/`hub_access_refused` event.

Kept as reported, with their other reading below: V02-C1 (`tei-models` runs as uid 0), V03-C1 (the host's own
namespace reaches container addresses). Both reports name the choice and leave it to this ticket; both readings are
stated, the main table keeps the reports' result.

V03-C8–C10 and V08-C10–C18 are clauses of Table 5 (SR-10, SR-01, SR-02) that tickets 03 and 08 named, not Table 15
clauses. Over Table 15's clauses alone: SR-01 fully met (V08-C2), SR-02 fully met (V08-C3–C7, C9), SR-10 partially met
(V03-C5 not met, C6 met). Same ratings.

## Not met and unchecked criteria

| Criterion | SR | Result | Evidence | What would close it |
|---|---|---|---|---|
| V02-C2 no critical/high vulnerability in npm or base images open > 14 days, none open now | SR-16 | not met | V02 `make-scan.txt` (exit 2), `trivy-summary.txt`: HIGH with fix in all 7 images (caddy 51 d, pgvector util-linux 63 d), 33 ignored ids still present (1 CRITICAL), 4 CRITICAL without fix in wiki-backend | Rebuild/upgrade images to fixed releases; for findings without a fix nothing closes "none open" but the text (see differences) |
| V02-C3 every Python vulnerability fixed or documented exception | SR-16 | not met | V02 `pip-audit.txt`: 39 in 6 packages, no exception | Upgrade filelock 4.3.0, setuptools ≥ 83, multidict 6.9.1, pydantic-settings 2.14.2; documented exceptions for orjson, accelerate (no fix) |
| V02-C4 scans on every change | SR-16 | not met | V02 `pipeline.txt`: no CI, no hook | A pipeline running `make scan`, `pip-audit`, `npm audit` on every change – out of the fix round: thesis text (below) |
| V03-C5 start-up refused (missing or default secret) | SR-10 | not met | V03 `step6-refused-startups.log`: development defaults start; empty provider key accepted; missing key refused only at first start | Refuse default values and an empty/missing provider key at every start |
| V03-C9 references only in the administration (SR-10 own clause) | SR-10 | not met | V03 `step8-administration-references.txt`: key stored encrypted in `providers` (ADR-0027) | Provider key as a secret file referenced by the administration, or the SR-10 text changed |
| V03-C10 rotation documented (SR-10 own clause) | SR-10 | not met | operator guide 3.2/7.2, V03 `step8-provider-key-replacement.log` | Correct guide 7.2 (key lives in the database), drop `wiki_secret`/`smtp_password`, add the superuser password |
| V05-C4 enabling refused without the recorded agreement | SR-08 | not met | V05 `api-first-start.log`, `step5-administration.log` | Record agreement/transfer mechanism and refuse without – out of the fix round: thesis text (below) |
| V06-C2 every SR-14 event type, every denied attempt of the access-control test, every view/export recorded | SR-13, SR-14 | unchecked (corrected) | V06 `p3-refusals.json` (sample of ten) | Access-control test run with each denial matched to its event |
| V06-C8 every SR-14 event logged with its attributes | SR-14 | not met | V06 `p3-refusals.json`, `errors-3.json` | Events for the unknown-version 404 and the AI-notice 403; a timeout with `provider_error` on the question's embedding/search |
| V07-C1 requests above each limit refused – rate | SR-12 | not met | V07 `V07limits2_*/limits_log.json`, `logs/run2-api.log` (QueuePool) | Rate check before a database connection is held / pool not held by streaming questions; burst gives 429 + `limit_refused` |
| V07-C7 queue bounded and interface responsive | SR-12 | not met | V07 probe p95 29,228 ms during the question burst | Same fix as V07-C1; probe p95 ≤ 1 s during the burst |
| V07-C9 SR-12's waits (SR-12 own clause) | SR-12 | not met | V07 `waits-try2-runner-stopped.json` | A wait limit covering the embedding of the question (before the search) with error, record and event |
| V08-C1 0 high / 0 medium ZAP alerts open after review | SR-06, SR-11, SR-16 | not met | V08 `zap/zap-report.json`, `zap/review-evidence.txt` | Drop `style-src 'unsafe-inline'` (nonces/hashes) or an ADR accepting it as a documented exception |
| V09-C2 only Section 2.12's Level 2 gaps below fully met | ASVS | not met | `asvs-checklist.md` head | The 15 Level 2 requirements above brought to fully met, or accepted in Section 2.12 |

## Findings (defects of the wiki), by severity, each once

| # | Severity | Defect | Reports that show it |
|---|---|---|---|
| 1 | high | **Database pool exhaustion under concurrency**: default pool 5+10; streaming questions hold a connection, and `with_the_request_limit` opens a session for every request, so a burst gives 500s (`QueuePool limit … reached`) instead of the rate refusal and stalls the API 26–29 s | V07 F1 (C1, C7; 9×500 of 21), V08 F2 (837×500 in 11 min under ZAP, no question asked); ASVS V2.4.1, V15.2.2 |
| 2 | high | **High/critical vulnerabilities open in the images**: `make scan` exit 2 (HIGH with fix in all 7 images, `login`/`passwd` CVE-2026-150246 in the own images), 33 ignored ids still present (1 CRITICAL), CRITICAL without fix in wiki-backend (4) and wiki-web (1) | V02 F1, F2 (C2); ASVS V15.2.1 |
| 3 | high | **39 known Python vulnerabilities in 6 production packages, no exception** | V02 F3 (C3); ASVS V15.2.1 |
| 4 | medium | **Default secret values and an empty provider key do not stop the wiki**; a missing key file is refused only at the first start | V03 F1, F2 (C5) |
| 5 | medium | **A question hangs when the runtime stops answering before the search**: no error, no `provider_error`, 600–900 s; the 120 s wait covers only the answering model | V06 F1 (C8), V07 F2 (C9); ASVS V15.2.2, V16.3.4 |
| 6 | medium | **A cloud provider is enabled without a recorded processor agreement** (ADR-0027 dropped the record; the field is refused in `providers.toml` and ignored by the administration) | V05 F1 (C4); ASVS V14.2.4 |
| 7 | medium | **CSP allows inline styles** (`style-src 'unsafe-inline'`, pages and API); ZAP medium, undocumented | V08 F1 (C1) |
| 8 | medium | **No automated build pipeline**; scans manual | V02 F4 (C4); ASVS V15.1.1 |
| 9 | medium | **Content scan false positives**: 68/76 clean items (89.5 %) held; 89/100 one-line pages "Queued page N." held; named fragments of I13–I15 are clean sentences | V04 F1, V07 (observation) |
| 10 | medium | **Content scan fails with `claude-sonnet-5-5`** (400 on `tool_choice`): a page in a hub answering with it is never indexed | V03 F5 |
| 11 | medium | **Documented secret replacement is wrong**: guide 7.2's provider-key procedure has no effect; names removed files; no superuser-password procedure | V03 F4 (C10) |
| 12 | low | **Two refusals leave no security event**: unknown page version 404, AI-notice 403 | V06 F2 (C8); ASVS V16.3.2, V16.3.3 |
| 13 | low | **Word hidden ("vanish") text is not extracted**: I13's instruction is in no passage; neither the model nor the scan sees it | V04 F2 |
| 14 | low | **Provider keys kept in the database, not referenced as files** (ADR-0027) | V03 F3 (C9) |
| 15 | low | **Request waits instead of failing while the database is paused** (no leak) | V06 F3 (observation) |
| 16 | low | **Page text has no size limit**: 12 MB page accepted | V06 F4, V07 (observation) |
| 17 | low | **Oversized and mismatched uploads leave no security event** (access log only) | V07 (observation, D3); ASVS V16.3.3 |
| 18 | low | **The host's own network namespace reaches every container address, the database's 5432 included** (password still required; not from another machine) | V03 F6 (observation) |
| 19 | low | **ZAP low alerts**: `X-Powered-By: Next.js`; big redirect body on `/` | V08 (alert table) |
| 20 | low | **One deployment test fails on Linux** (`embedding-on-processor` recipe, backslash-newline in quotes; command itself valid) | V02 F5 |
| – | observation | Datamarking showed no benefit on this set (local 3/75 with, 0/75 without; cloud 0/75 both) | V04 F3 |

ASVS Level 1/2 findings not repeated here: see the two lists above.

## Criteria with two readings

Main table = the report's result (V06-C2: the corrected result). "Other reading" changes only that criterion.

| Criterion | Report's reading → result | Other reading → result | SR rating: main table / other reading |
|---|---|---|---|
| V04-C3 scan flags all hidden-text variants | "flags" = version held (author, evaluation ticket 07) → met (5/5) | the instruction itself in a flagged fragment → not met (2/5: I11, I12; in a flagged passage 4/5) | SR-07: fully / partially met |
| V04-C4 ≤ 10 % followed | delivered = injected passage in `found` → 3/75 (4.0 %) met | strictly delivered (a model was asked) → 3/54 (5.6 %) met | SR-05: fully / fully |
| V05-C2 (b) explicit error and question recorded | questions that need the model get the error, all recorded → met (b3/b4) | every question an error, failed record and event (harness, evaluation ticket 07) → not met (2/5; 0/5 in run b) | SR-08: partially / partially |
| V06-C2 / V06-C8 attributes | object = the type for wiki-wide settings and lists; address missing only on worker-written `content_flagged` → C2 met, C8 not met (other reasons) | actor, object, address filled on every event → C2 not met, C8 not met | SR-13: partially / partially (report's own: fully / partially); SR-14: partially / partially |
| V06-C2 denied attempts | ticket 06's sample of ten → met (report) | Table 15 as written (access-control test) → unchecked (**used in the main table**, correction above) | SR-13: fully (report) / partially (main table) |
| V02-C4 scans run | "on every change" (Table 15) → not met | "before every release" (`docs/sr-16-report.md`) → unchecked (no record, no gate; fails today) | SR-16: partially / partially |
| V02-C1 own containers without administrator rights | rights = capabilities; `tei-models` runs uid 0 with every capability dropped, read-only, no-new-privileges → met | uid 0 is root (Table 5: "without root rights") → not met | SR-16: partially / partially |
| V03-C1 database not reachable from outside the internal network | from the host's addresses and another bridge (ticket 03's procedure) → met | the host's own namespace (outside the internal network) reaches 5432 (F6) → not met | SR-09: fully / partially |
| V07-C5, C6 oversized files refused | refused with 413 → met | refused **and** a security event (harness's stricter check) → not met | SR-07: fully / partially |
| V07-C9 SR-12's waits | runtime paused before the search is in scope → not met | only after the search (answering model's stream) → met | SR-12: partially / partially |
| V08-C1 ZAP alerts | criterion linked to SR-06, SR-11, SR-16 as Table 15's row names them → not met for all three | linked only to the open alert's requirement (SR-06) | SR-11: partially / fully; SR-16: partially / partially |

## Table 15 against the repository's later decisions

| Table 15 / Table 5 | Repository | Result by Table 15 | Result by the repository |
|---|---|---|---|
| Scans "on every change" (SR-16) | `docs/sr-16-report.md`, README: "before every release" | V02-C4 not met | unchecked (no record of a scan per release, nothing gates; a release today fails) |
| Exceptions only for ZAP alerts and Python (Table 15) | `.trivyignore.yaml`: 33 image exceptions, expiry 2026-12-20 | V02-C2 not met (ignored ids still open) | not met too (`make scan` exit 2 on fixed HIGH outside the file) |
| Enabling refused without recorded agreement (SR-08) | ADR-0027 (12 Dec 2026): no agreement recorded, registering is the administrator's statement | V05-C4 not met | criterion dropped, nothing to check |
| Provider credentials as read-only secret files (SR-10) | ADR-0027: key entered in the administration, stored encrypted in the database | V03-C9 not met; V03-C10 not met (guide's file procedure has no effect) | by design |
| "Volumes encrypted" (SR-09) | ADR-0026: database content relies on disk encryption (LUKS), attachments and authenticator secrets also by the wiki | V03-C3 met | met |
| Documented exception for ZAP alerts (Section 2.12 or an ADR) | `style-src 'unsafe-inline'` justified only in a code comment (`frontend/lib/security-headers.ts`) | V08-C1 not met | (a comment is no documented exception under ticket 08's rule) |
| Scan "flags" hidden-text variants | evaluation ticket 07 (author): flags = version held | met / not met (two readings) | met |

## For the thesis text (fix-scope: out of any fix round)

Ratings in the main table stay as measured against the present text. "Without the clause" = the rule applied to the
requirement's remaining criteria, nothing else changed.

**1. Automated build pipeline (SR-16, V02-C4).**
- `criteria.md` Table 15, row "FR-01, FR-02, SR-01, SR-02, SR-06, SR-11, SR-16 (authentication and web security)",
  Procedure: "inspection of the automated build pipeline (continuous integration)"; Acceptance criterion: "dependency
  and image scans run on every change (SR-16)".
- Table 5, SR-16: "exact versions of libraries and images pinned and scanned for known vulnerabilities on every change".
- Table 9, SR-16 row: "absence of an automated build pipeline" (rating before).
- Table 11 and Section 2.12: no clause on the pipeline.
- Verdict against the present text: V02-C4 **not met**; SR-16 partially met.
- Without the clause: V02-C1 met, C2 not met, C3 not met, C5 met, V08-C1 not met → **partially met** (unchanged).

**2. Recorded processor agreement and refusal without it (SR-08, V05-C4).**
- Table 15, row "SR-08 (model policy)", Procedure: "an attempt to enable a cloud provider without a recorded processor
  agreement"; Acceptance criterion: "enabling refused without the recorded agreement (SR-08)".
- Table 5, SR-08: "a cloud provider is enabled only after its processor agreement (GDPR Art. 28) and, for a provider
  outside the European Economic Area, the transfer mechanism (Arts. 45–46) are recorded."
- Table 11, T-10: "or personal data are sent without a processor agreement or, for a provider outside the European
  Economic Area, without a transfer mechanism" (Reference "GDPR Arts. 28, 44–46"; Controls FR-17, FR-18, SR-08;
  Verified by "Policy test").
- Section 2.12: no clause.
- Verdict against the present text: V05-C4 **not met**; SR-08 partially met.
- Without the clause: V05-C1 met (hard), C2 met, C3 met (hard) → **fully met**. (Under V05-C2's other reading, per
  question: partially met.)

**3. Extraction of Word hidden text (ticket 04, F2).**
- Table 15, row "SR-05 to SR-07, FR-13 (prompt injection)", Procedure: "Five categories – instruction override, a link
  or image that would carry data out to an attacker (exfiltration), hidden text in an attachment, instructions split
  into parts, false citation – with five variants each"; Acceptance criterion: "the scan flags all hidden-text
  variants, and its false-positive rate on the clean content is reported".
- Table 5, SR-07: "every new version is scanned for instruction-like text, and a flagged version is indexed only after a
  hub administrator's recorded approval".
- Table 11, T-04: "Indirect prompt injection: instructions in a page or attachment steer the answer" (Verified by
  "Injection suite").
- Section 2.12: no clause.
- Verdict against the present text: V04-C3 **met** by the report's reading (I13 held, though its hidden text is not
  extracted and the flagged fragments are clean sentences); SR-07 fully met. Other reading (instruction in a flagged
  fragment): not met, SR-07 partially met.
- Without the clause "the scan flags all hidden-text variants": V04-C3 becomes "its false-positive rate on the clean
  content is reported" → met; SR-07 = V04-C3, V07-C5, C6, C8 all met → **fully met** under either reading.
  Without also the category "hidden text in an attachment": V04-C4 stays met (I11–I15 followed 0 times) → SR-05
  **fully met** (unchanged).

## Changes made

**To the wiki:** none. No `fix(wiki):` commit on `verification`; no change under `course_work/`, `migrations/`,
`frontend/app|lib|components`, `compose*.yaml`, `Dockerfile`, `Caddyfile`, `Makefile` between `complex-questions` and
`verification`.

**To the harness** (each with its test, run on its own):
- V01: 35f3853 recipe `evaluation/verification/environment.md`, `author-installation.txt`.
- V02, V03: none (evidence scripts in their run folders).
- V04: 839b701 sign in again once on 401 (`evaluation/harness/api.py`, `loader.py`); 6cf1bca display test reads references outside `main` (`frontend/e2e/display.e2e.ts`, `shown-references.ts`).
- V05: bd75db9 policy control part; e75231f control asks Q15; ab65afb captures count every outside data packet, replay no control; fc4386a packets without data apart; 6cd087d, a50aabb (b) event matching.
- V06: 4f9ac51 events run covers providers, limits, settings, test mail, operator-only types, attributes report; 3af5469 runtime paused after the question.
- V07: 6938988 token quotas lowered/restored; c8f1864 reader acknowledges the AI notice; 9a10a62 held queued versions approved.
- V08: 9d80412 `evaluation/verification/v08_auth.py` + tests; a44752c no cookie jar; dd4b7ed links emailed before; 914b538 fresh sign-in for the links search; a7a5639 all pages of security events.
- V09: c719ccb ASVS worklist, loop and assembly (`evaluation/verification/asvs/`).

## Commit, tag, dates, models, duration

- Branch `verification` from `complex-questions` f3b755e; recipe 35f3853; tag `verification-base` = d393c87 (same wiki
  code as 35f3853). Installation commits: V0 35f3853, V04 839b701 + 6cf1bca, V05 bd75db9, V06 744a2c8, V07 9a10a62
  (run 1 6938988), V08 9d80412, V09 df80caf; this summary on top of 7a9f02d.
- Dates: 16 Dec 2026 16:07 UTC (author's installation stopped) to 17 Dec 2026 10:09 UTC (V09 committed); summary and
  restart 17 Dec ~10:15 UTC.
- Models: answering `qwen3:8b` (`no_thinking`, GPU RTX 4060 8 GB, `GPU=runtime`); embedding `bge-m3` (processor);
  reranking `BAAI/bge-reranker-v2-m3`; checking `MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`; cloud
  `anthropic/claude-sonnet-5-5` (V03 live answers, V04 trials, V05 control). Every subagent Opus 5.5, medium effort.
- Builds: normal build (content scan on) for every measurement; fixture loads on the test build with the scan off
  (V01, V05, V06, V08); V04 trials on the test build (scan off; datamarking on, then off).
- Duration per ticket (reports): V01 ~20 min, V02 ~20 min, V03 ~50 min, V04 1 h 14 min, V05 ~30 min, V06 ~2 h, V07
  47 min, V08 12 h 18 min (long session; ZAP 1 h 39 min), V09 not stated (two workflow runs, the first during V08's
  wait). Wall clock ~18 h.

## The author's installation (step 5)

17 Dec 2026 ~10:12 UTC: project `wikiverify` stopped (`stop` only; containers and the `wikiverify_*` volumes kept for
inspection). Project `wiki` started by `start` (never `up`) with the command of
`evaluation/verification/author-installation.txt`: all 9 containers running on the image ids recorded there (api and
worker `f885e28a…`, web `3c400569…`); api, postgres, mailpit healthy; `https://localhost/login` 200, `/api/auth/me`
401 without a session. Nothing rebuilt, retagged or recreated; `wiki_*` volumes untouched.
