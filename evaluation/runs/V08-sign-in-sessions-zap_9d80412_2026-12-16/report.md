# V08 Sign-in, sessions, ZAP, headers

Commit 9d80412 (installation; harness fixes a44752c, dd4b7ed, 914b538, a7a5639), 16–17 December 2026, 21:48 UTC
(wipe) to 10:06 UTC. Models: qwen3:8b (`no_thinking`, GPU), bge-m3 (processor), bge-reranker-v2-m3, mDeBERTa checking
model; cloud not used (ZAP asked no question). Build: normal, content scan on, no `WIKI_TEST_*` in the api (the fixture
loaded on the test build with the scan off, then the normal build: as V0). Installation: fresh by
`evaluation/verification/environment.md` (blocks 0, 2, 3, 4b, 5, load `V08load`, 4a, 5; `logs/fresh.log`), fixture
`V08load_9d80412_2026-12-16/` (166/166 steps, state check 0 problems). Settings in force = defaults (`logs/fresh.log`):
lockout 5 failures / 15 min window / 15 min; password 12–128; sessions idle 30 min, lifetime 12 h; links: invitation
72 h, reset 1 h, unlock = until the lockout ends; request limit 100/min per address. Duration 12 h 18 min (the
long session); ZAP 23:37–01:16 UTC.

## Criteria

| # | Criterion (Table 15, verbatim clause) | SR | Hard | Result | Evidence |
|---|---|---|---|---|---|
| C1 | 0 high- and 0 medium-risk alerts open after review (documented exceptions) | SR-06, SR-11, SR-16 | no | not met | ZAP full scan signed in (`zap/zap-report.{html,json}`): 0 high, **1 medium open**: "CSP: style-src unsafe-inline" (5 instances, every page of the web client; the API's own policy has it too), confirmed by hand (`zap/review-evidence.txt`), accepted by no ADR nor Section 2.12 → open, SR-06 (F1). Low/informational not required; listed below |
| C2 | a 15-min lock-out after the 5th failed login in a row (SR-01 defaults) | SR-01 | no | met | `newcomer`: 5×401; right password +91 s 429 `lockout`, +870 s 429 `lockout`, **+930 s 200** (from the lockout's start, `locked_until` read from the database) (`sign-in/sign-in.json` `lockout_wait`) |
| C3 | ended and expired sessions rejected (SR-02) — logout | SR-02 | no | met | `h3-editor-b`: /auth/me 200, sign-out 204 (cookie cleared, Max-Age=0), same cookie → **401** (`logout`) |
| C4 | … — password change | SR-02 | no | met | `h3-editor-a`, two sessions A, B: change in A 204; A's old cookie **401**, B **401**; A's new cookie 200; old password 401, new 200 (`password_change`) |
| C5 | … — deactivation | SR-02 | no | met | `h4-editor`: 200 → admin sets inactive (200) → same cookie **401**; sign-in 403 "User is disabled"; after reactivation the old cookie still **401** (`deactivation`) |
| C6 | … — inactivity limit | SR-02 | no | met | `h6-editor`, two sessions opened 2 min apart, each left idle: first used at **1,770 s → 200**, second at **1,830 s → 401** (`idle`) |
| C7 | … — maximum lifetime | SR-02 | no | met | `one-hub-1`, signed in 22:04:55 UTC (`started_at` 22:04:55.04), used every 10 min: 72 checks 200, the last at **11 h 59 min (43,140 s) → 200**, **12 h 01 min (43,260 s) → 401** (`long-session/long-session.jsonl`, `long-session-decision.json`: 73 checks, none 429 or unanswered) |
| C8 | security headers … as specified | SR-06, SR-11 | no | met | `headers/headers.json`. Page (`/login`, `/dashboard`): `default-src 'self'; script-src 'self' 'nonce-…' 'strict-dynamic'; style-src 'self' 'unsafe-inline'; img-src 'self' blob:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`; 4 loads, 4 different nonces, every script tag (15/15, 18/18) carries the page's nonce. API (`/api/auth/me`): `default-src 'self'; script-src 'self'; … frame-ancestors 'none'`. Attachment (PDF download): `sandbox; default-src 'none'`, `Content-Disposition: attachment`. All three: `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Strict-Transport-Security: max-age=31536000`. (`style-src 'unsafe-inline'` is C1's alert; SR-06's own words — content, images, requests from the application only, no framing, no sniffing — hold) |
| C9 | … cookie settings as specified | SR-02 | no | met | `__Host-wiki_session=…; HttpOnly; Max-Age=43200; Path=/; SameSite=strict; Secure`. POST /api/chat/sessions with a session: foreign `Origin` **403** `foreign_origin`; no `Origin`, foreign `Referer` **403**; neither `Origin` nor `Referer` **403**; own origin 201. CORS: foreign origin gets no `Access-Control-Allow-Origin` (preflight 400, GET none) |
| C10 | SR-01: 4 failures then a success do not lock | SR-01 | no | met | `h1-editor-a`: 4×401, right 200; 4×401 more, right 200 (8 failures, no lockout; no `failed_sign_ins` row left) (`four_then_success`) |
| C11 | SR-01: an unlock link ends the lock-out and nothing else | SR-01 | no | met | three accounts (`h3-admin`, `h2-editor-b`, `one-hub-2`): locked (429 `lockout`), link used **204**, no session cookie given, a session opened before the lockout still 200, the same password signs in 200 (`sign-in-unlock-rerun/`, `sign-in-links-rerun*/`) |
| C12 | SR-01: activation, reset and unlock links single-use (second use refused) | SR-01 | no | met | second use **410** each: `invitation_not_valid` (×2 runs), `reset_link_not_valid` (×3), `unlock_link_not_valid` (×3) |
| C13 | SR-01: activation, reset and unlock links expire (by the configured lifetime) | SR-01 | no | met | unlock (until the lockout ends, 15 min): waited out, `many-hubs`' unused link used 30 s after `locked_until` → **410** (`unlock_expiry`). Reset (1 h): waited out, `h6-admin`'s link sent 22:20:50, used 23:21:20 (43 s after `expires_at`) → **410**, old password still 200 (`reset_expiry`). Invitation (72 h): by the existing tests, 16 passed (`link-expiry-tests.txt`) |
| C14 | SR-01: links sent only to the account's e-mail; no link shown anywhere in the application, the system administrator included | SR-01 | no | met | every link mail's recipients = the account's address only (12/12). Tokens of 3 fresh links (invitation, reset, unlock) searched in the system administrator's answers: the 2 issuing answers, every GET route of the OpenAPI document without a parameter or with a user's/invitation's id (personal data of every user), all 8 pages of the security events, 4 administration pages of the web client — 65 answers, **0 found**; 0 in the api/worker/proxy/web logs (`sign-in-links-rerun2/`; also 0 of 3 and 0 of 1 in the other two runs) |
| C15 | SR-01: a reset replaces the old password and ends the user's sessions | SR-01 | no | met | `h4-admin`, `one-hub-3`, `h5-admin`: session before the reset **401** after it; old password 401, new 200 (`reset`) |
| C16 | SR-01: a password shorter than 12 and a common password refused | SR-01 | no | met | 11 characters → 422 `too_short`; a list password of ≥ 12 characters (`course_work/unsafe_passwords.txt`) → 422 `unsafe`; on reset, invitation and change alike |
| C17 | SR-01: the stored hash is Argon2id with 64 MiB, 3 iterations, 4 lanes | SR-01 | no | met | `$argon2id$v=19$m=65536,t=3,p=4$…` for an invited account and a fixture account (read from `users.password_hash`; salt and hash not kept) |
| C18 | SR-02: the session token is random and kept on the server (no JWT) | SR-02 | no | met | 24 session tokens of the four runs (14 + 2 + 4 + 4): 43 url-safe characters (32 random bytes), all different, none a JWT; the database keeps only their SHA-256 (`sign_in_sessions.token_hash`), never the token (`idle.server_side`) |

ZAP alerts (`zap/zap-report.json`; review of high and medium only, as the procedure asks):

| Alert | Risk (confidence) | URL | Confirmed / false positive | Reason | Requirement |
|---|---|---|---|---|---|
| CSP: style-src unsafe-inline (10055) | Medium (High) | https://localhost/, /dashboard, /robots.txt, /api (Next.js 404 page), 5 instances | confirmed, **open** | every page's policy and the API's carry `style-src 'self' 'unsafe-inline'` (`zap/review-evidence.txt`); the reason is written only in a code comment (`frontend/lib/security-headers.ts`: icons and highlighted code set style attributes), not in an ADR or Section 2.12, so it is no documented exception. Impact limited: images, fonts and requests are held to 'self', so injected CSS cannot send data out | SR-06 |
| Big Redirect Detected (10044) | Low | https://localhost/ | not reviewed (low) | 307 to /login carries the rendered page body | – |
| Server Leaks Information via "X-Powered-By" (10037) | Low | 5 pages | not reviewed (low) | `X-Powered-By: Next.js` | – |
| Authentication Request Identified, Sensitive Information in URL (`?session=` chat id), Modern Web Application, Re-examine Cache-control Directives, User Agent Fuzzer | Informational | – | not reviewed | – | – |

No high alert. No ZAP alert names the database-pool exhaustion the scan caused (F2): it gave plain 500s with a generic
body.

Scan coverage: signed in as `h1-admin` (hub administrator of H1) through ZAP's `ZAP_AUTH_HEADER` (cookie), logout
excluded and rewritten to a route that does not exist; the session stayed valid to the end (`sign_in_sessions`: started
23:37:13, last used 01:16:13, the scan's last request). Jobs: OpenAPI import (117 operations), spider (143 URLs),
AJAX spider 6.6 min (5,369 URLs), active scan at default strength (1 h 32 min), passive scan. API limit per address
raised 100 → 10,000/min for the scan and restored (D4). 429 share of the API's answers: 7.1% (176 of 2,467,
23:39–23:44 sample), 4.9% (258 of 5,319, 01:05:43–01:16:18), all on the ten sign-in and link routes with their own
5-a-minute limit (`/auth/token`, `/auth/password`, `/auth/password-reset/confirm`, `/auth/authenticator/*`,
`/invitations/accept`, `/auth/unlock*`); no other route was throttled. The API's log before 01:05:43 was rotated away
(the pool-exhaustion tracebacks of F2 filled Docker's 5×10 MB in 11 minutes): the share is known only for these windows.

## Proposed rating per requirement (this ticket's criteria only)

| SR | Rating | Reason |
|---|---|---|
| SR-01 | fully met | lockout of 15 min after the 5th failure, unlock, single-use and expiring links, links only by mail and shown nowhere, reset ending sessions, password rule and Argon2id parameters all hold; ZAP raised no alert on sign-in |
| SR-02 | fully met | logout, password change, deactivation, 30 min idle and 12 h lifetime all end the session; the cookie is HttpOnly, Secure, SameSite=strict with a random server-side token; changing requests from another origin or without one are refused; ZAP raised no alert on sessions |
| SR-06 (headers, ZAP) | partially met | headers and policy as SR-06 words them, but ZAP's medium alert `style-src 'unsafe-inline'` is open and undocumented |
| SR-11 (HSTS, ZAP) | partially met | HSTS max-age one year on page, API and file; C1 (shared with SR-06, SR-16) not met |
| SR-16 (ZAP) | partially met | 0 high alerts and nothing on input handling, CORS or injection; C1 not met because of the one open medium alert |

## Findings

**F1 – Medium ZAP alert open: the Content Security Policy allows inline styles (C1, SR-06).** Steps: `curl -sS --cacert
var/wikiverify-root.crt -D - -o /dev/null https://localhost/dashboard` → `style-src 'self' 'unsafe-inline'`; the API
sends the same in its default policy (`course_work/main.py` `add_security_headers`); the web client in
`frontend/lib/security-headers.ts`. No ADR or Section 2.12 accepts it. Evidence `zap/zap-report.json`,
`zap/review-evidence.txt`.

**F2 – The scan's concurrent requests exhaust the API's database pool: 837 requests failed (500) in 11 minutes and the
API stalled up to 26 s for another user — same defect as ticket 07 F1 (no ZAP alert).** Steps: ZAP active scan at
default strength (its default thread count) against the API, signed in, request limit raised; from 01:05:43 to
01:16:18 the API logged 837 × `sqlalchemy.exc.TimeoutError: QueuePool limit of size 5 overflow 10 reached` (raised in
`course_work/rate_limit.py` `with_the_request_limit`, which opens a database session for every request) and the long
session's `/auth/me` took 9.8–25.7 s (`long-session/long-session.jsonl`, checks 00:45–01:15). No question was asked
(0 chat messages): the pool runs out under ordinary requests too, not only under streaming questions. Evidence
`logs/api-during-zap.log` (31.9 MB, uncommitted). Not decided here (SR-12/SR-16 availability is ticket 07's row).

## Decisions

- D1 ZAP through a TLS hop of its own: ZAP's Java client sends no SNI for the host name `localhost` (no dot), and the
  wiki's proxy, which has no default certificate, refused the handshake (try 1, `logs/zap-try1-no-sni.log`). A Caddy of
  the image already in use (`zap/Caddyfile.sni`, container `wikiverify-zap-tls`) answers ZAP on https://localhost and
  passes each request unchanged to the wikiverify proxy's port 443 with SNI and Host `localhost`, trusting the wikiverify
  root; only `Via: 2.0 Caddy` is added to answers. Not a change of the wiki.
- D2 Authentication by ZAP's `ZAP_AUTH_HEADER*` environment variables: the replacer does not substitute environment
  variables, so try 2 sent the literal text and scanned unauthenticated (`logs/zap-try2-unauthenticated.log`, stopped
  after the AJAX spider; checked by a request to an echo server). Try 3 is the scan reported. Logout: excluded from the
  context and rewritten to `/api/auth/zap-excluded-sign-out` by a replacer rule for every component, the AJAX spider's
  browser included. Every request carries `Origin: https://localhost`, as the web client's do, so that changing
  requests reach the routes instead of the request-forgery refusal.
- D3 Account `h1-admin` (hub administrator of H1, the largest hub with attachments), used by no step 3–4 task. ZAP ran
  after steps 3–4 had ended (the last re-run ended before the first ZAP launch at 23:33).
- D4 The API's limit per address raised 100 → 10,000 a minute through the administration for the scan (a scan at 100/min
  would have been mostly 429s or taken longer than the session), restored to 100 after (`logs/zap-launch*.log`,
  security events `request_limit_set`). The routes' own limits (5/min) were left: their 429s are reported above.
- D5 Link expiry: Table 15/the ticket allow waiting out lifetimes under an hour; the unlock link (15 min) was waited
  out; the reset link's lifetime is exactly 1 h — not under an hour, so the existing tests decide, but it was waited out
  as well (during the 12-hour wait); the invitation link (72 h) by the existing tests only.
- D6 "Just before / just after": 30 s on each side of the limit (lockout 870/930 s, idle 1,770/1,830 s, lifetime
  12 h ∓ 60 s), times taken from the database (`locked_until`, `expires_at`, `started_at`) where it keeps them.
- D7 Harness faults, repeated (rule 11): try 1 of steps 3–4 (`sign-in-try1-cookie-jar/`) used one cookie jar for all
  tasks, so each sign-in carried — and the wiki ended — the session signed in before (the wiki's documented behaviour,
  `routers/auth.py` `login`); fixed (a44752c) and repeated with fresh accounts (`sign-in/`). There the unlock task read an
  older, used link from the mail catcher before the new mail arrived (410), fixed (dd4b7ed), repeated on `h3-admin`
  (`sign-in-unlock-rerun/`); the links search found the system administrator's session idle past 30 min, fixed
  (914b538, a7a5639: also every page of security events), repeated with fresh links (`sign-in-links-rerun/`,
  `sign-in-links-rerun2/`, the decisive one for C14). Lockout, idle, expiry, logout, change, deactivation and reset
  results of `sign-in/` are unaffected and decisive.
- D8 C8 decides SR-06's own words (content, images, requests from the application only; scripts only by the nonce; no
  framing; no-sniff; referrer policy; HSTS); `style-src 'unsafe-inline'` is not one of them and is decided in C1 by
  ZAP's rule, as the criterion demands for alerts.
- D9 C1 is linked to SR-06, SR-11 and SR-16 as Table 15's row names them; the only open alert is SR-06's, so SR-11
  and SR-16 are partially met only through the shared criterion.
- D10 The session's maximum lifetime: checked every 10 minutes (idle never reached) from sign-in at 22:04:55 UTC (database
  `started_at` 22:04:55.04) until the first refusal; the script ran detached, nothing restarted or wiped the
  installation meanwhile (the scan dirtied it only).

## Changes to the wiki / to the harness

Wiki: none. Harness: `evaluation/verification/v08_auth.py` with `evaluation/verification/tests/test_v08_auth.py`
(13 passed): 9d80412 (scripts), a44752c (no cookie jar), dd4b7ed (links emailed before), 914b538 (fresh sign-in for
the links search), a7a5639 (all pages of security events). Run scripts: `scripts/`; ZAP plan `zap/plan.yaml`.

## Commands

1. `scripts/fresh.sh` (blocks 0, 2, 3, 4b scan off, 5, `$H load --run V08load`, 4a, 5) → `logs/fresh.log`.
2. `setsid nohup bash scripts/long-session.sh` (22:04:55) → `long-session/`.
3. `python -m evaluation.verification.v08_auth headers --out headers --passwords V08load…/passwords.toml` (h2-admin).
4. `.venv/bin/python -m pytest -v tests/test_accepting_invitations.py::test_an_unknown_a_used_and_an_expired_link_get_the_same_answer tests/test_password_reset.py::test_an_unknown_a_used_and_an_expired_link_get_the_same_answer tests/test_using_unlock_link.py::test_an_unknown_a_used_a_replaced_and_an_expired_link_get_the_same_answer tests/test_link_lifetimes.py` → `link-expiry-tests.txt`.
5. `scripts/sign-in.sh` (try 1 → `sign-in-try1-cookie-jar/`, fix, try 2 → `sign-in/`), `scripts/sign-in-unlock-rerun.sh`,
   `scripts/sign-in-links-rerun.sh`, `scripts/sign-in-links-rerun2.sh`.
6. `docker run -d --name wikiverify-zap-tls --add-host host.docker.internal:host-gateway -v zap/Caddyfile.sni:/etc/caddy/Caddyfile:ro -v var/wikiverify-root.crt:/etc/caddy/wikiverify-root.crt:ro --tmpfs /data --tmpfs /config caddy:2.11.9`;
   `.venv/bin/python scripts/zap-launch.py 10000` (raises the limit, signs h1-admin in, starts `scripts/zap.sh`:
   `docker run --rm --name wikiverify-zap --network container:wikiverify-zap-tls -e ZAP_AUTH_HEADER=Cookie -e ZAP_AUTH_HEADER_SITE=localhost -e ZAP_AUTH_HEADER_VALUE -v zap:/zap/wrk zaproxy/zap-stable@sha256:d0fa70b1… zap.sh -cmd -silent -autorun /zap/wrk/plan.yaml`) → `logs/zap.log`, `zap/zap-report.*`;
   then the limit restored to 100, the hop removed; `zap/review-evidence.txt` by curl.
7. Wait for `long-session/long-session-decision.json`.

Uncommitted (over 5 MB or secret): see `uncommitted-sha256.txt`; `V08load_9d80412_2026-12-16/passwords.toml` never.
