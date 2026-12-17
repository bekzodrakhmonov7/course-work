# 07: Limits, uploads, queue (SR-12, SR-07)

**Status:** ready-for-agent
**Blocked by:** 06
**Installation:** fresh, normal build, of its own (the suite sets it up; see `limits --help`)
**Table 15 row:** limits, uploads, queue

The procedure is the author's, in ticket 07 of `.scratch/evaluation` (comments, "Limits"): thresholds read from
the code or configuration, never invented; token quotas lowered through the administration and restored; the
queue filled with the worker stopped; a probe every 2 s through the web client and the API, pass at p95 ≤ 1 s and
no failed request.

## Procedure

1. `python -m evaluation.harness limits` with the stop and start commands of the `wikiverify` worker: 21
   questions within a minute by one account; the user's daily tokens and the hub's daily budget exceeded; a
   question above 2,000 characters; an upload above the size limit; a DOCX below the upload limit that unpacks
   above its own limit; 101 versions saved in one hub with the worker stopped, then the worker started and all 100
   indexed.
2. For each refusal: the status, the message shown (kept verbatim: does it explain the limit?), and the
   security event of the exceedance.
3. SR-07's upload clauses the suite does not cover, by direct attempts: a file whose content does not match its
   declared type (per accepted type), an invalid file name (path separators, control characters, over-long); an
   attachment fetched without a session and by a non-member (refused); the direct path of a stored file through
   the proxy (not served); response headers of a delivered file (downloaded, not run: content type, disposition,
   no-sniff, the policy that bars scripts); rich text with unsafe markup saved through the API and read back
   (cleaned on the server).
4. SR-12's waits: the answering model paused beyond 120 s before the first token, and beyond 60 s between
   tokens: explicit error, question recorded, exceedance logged. The prompt's bounds (k passages, three turns,
   16,500 tokens) by the existing tests, run only those, plus one long chat whose record shows the oldest turns
   dropped first.
5. Compare each configured default with SR-12's values in `criteria.md`; a difference is a finding.

## Criteria (verbatim clauses of Table 15)

- requests above each limit refused with the explanatory message and logged (one row per limit: rate, user
  tokens, hub tokens, question length)
- oversized files refused (upload size; DOCX unpacked size)
- queue bounded and interface responsive
- SR-07's own upload clauses (step 3) and SR-12's waits and prompt bounds (step 4), one row each

## Report

`evaluation/runs/V07-limits_<commit>_<date>/`. Proposes SR-12 and SR-07 (upload part).
