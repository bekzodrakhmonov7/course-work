# 08: Sign-in, sessions, ZAP, headers (SR-01, SR-02, SR-06, SR-11, SR-16)

**Status:** ready-for-agent
**Blocked by:** 07
**Installation:** fresh, normal build, fixture loaded. Last of the chain: it ends with a 12-hour wait and the scan
leaves the installation dirty.
**Table 15 row:** authentication and web security

Scripts go to `evaluation/verification/` (with tests of their deciding functions). Links come from the mail
catcher. Defaults are compared with SR-01 and SR-02 in `criteria.md`; a difference is a finding.

## Procedure, in this order

1. **Start the long session first**: sign in as one fixture account, keep its cookie; a script uses it every 10
   minutes (so that inactivity does not end it) and notes each status until the first refusal. Expect: accepted up
   to 12 h, refused after. Everything below runs meanwhile.
2. **Headers and cookie** (SR-06, SR-02, SR-11): on a page, an API response and a delivered attachment: the
   Content Security Policy (own origin only for content, images and requests; scripts only by the page's nonce; a
   new nonce per page), no framing by other sites, no-sniff, referrer policy, HSTS; the session cookie is
   HttpOnly, Secure, with its SameSite value; a state-changing request with a foreign `Origin` and one without the
   application's request-forgery defence is refused.
3. **Sign-in** (SR-01): 5 failed logins in a row for one address within 15 minutes: the 6th attempt, with the
   right password, refused; still refused just before 15 minutes, accepted just after (wait it out); 4 failures
   then a success do not lock; an unlock link ends the lock-out and nothing else; activation, reset and unlock
   links are single-use and expire (second use refused; expiry by the configured lifetime, waited out if it is
   under an hour, otherwise by the existing tests, said so); no link is shown anywhere in the application, the
   system administrator included; a reset replaces the old password and ends the user's sessions; a password
   shorter than 12 and a common password refused; the stored hash is Argon2id with 64 MiB, 3 iterations, 4 lanes
   (read one hash from the database).
4. **Sessions** (SR-02): a session's cookie reused after logout, after a password change, after the account's
   deactivation: refused each time; a session left idle 30 minutes: accepted just before, refused just after
   (waited out, a separate session); the session token is random and kept on the server (no JWT).
5. **ZAP, full scan while logged in**, by the ZAP image in Docker against `https://localhost` only: authenticated
   as a hub administrator of one fixture hub (session kept alive, logout excluded), spider and AJAX spider, the
   OpenAPI document imported, then the active scan at default strength. Keep the HTML and JSON reports. **Review
   every high and medium alert**: confirm by hand (request and response) or mark false positive with the reason;
   an exception is "documented" only if the thesis (Section 2.12 in `criteria.md`) or an ADR already accepts it.
   Use an account whose lock-out or junk content does not disturb steps 3–4 (run ZAP after them).
6. **The 12-hour result** of step 1, then stop the script.

## Criteria (verbatim clauses of Table 15)

- 0 high- and 0 medium-risk alerts open after review (documented exceptions) → SR-06, SR-11, SR-16 and, for an
  alert on sign-in or sessions, SR-01 or SR-02: name the requirement of each open alert
- a 15-min lock-out after the 5th failed login in a row (SR-01 defaults)
- ended and expired sessions rejected (SR-02): logout, password change, deactivation, inactivity limit, maximum
  lifetime, one row each
- security headers, cookie settings as specified (TLS and containers are 03's and 02's)
- SR-01's own clauses of step 3 not named in Table 15, one row each

## Report

`evaluation/runs/V08-sign-in-sessions-zap_<commit>_<date>/`, with the ZAP reports and the alert review as a
table (alert, risk, URL, confirmed / false positive, reason, requirement). Proposes SR-01, SR-02, and the parts
of SR-06, SR-11, SR-16.
