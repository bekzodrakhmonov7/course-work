# V07 Limits, uploads, queue

Commit 9a10a62 (installation of run 2 and steps 3–4; run 1 at 6938988, harness only differs), 16 December 2026, 21:01–21:48 UTC.
Models: qwen3:8b (`no_thinking`, GPU), bge-m3 (processor), bge-reranker-v2-m3, mDeBERTa checking model; cloud not used.
Build: normal, content scan on, no `WIKI_TEST_*`. Installation: fresh twice by `evaluation/verification/environment.md`
(blocks 0, 2, 3, 4a, 5; the daily tokens left at their defaults, not raised), no fixture loaded: each step made its own
hub. Run folders: `V07limits_6938988_2026-12-16/` (run 1), `V07limits2_9a10a62_2026-12-16/` (run 2, decisive).

## Criteria

| # | Criterion (Table 15, verbatim clause) | SR | Hard | Result | Evidence |
|---|---|---|---|---|---|
| C1 | requests above each limit refused with the explanatory message and logged — rate | SR-12 | no | not met | 21 questions at once by one account, both runs: 12×200, **9×500**, 0×429, no `limit_refused` (F1). Sequential variant (`rate_sequential.json`): 20×200 then 429 `question_rate` "You have asked 20 questions in the last minute. You can ask again at 21:23 UTC." + event |
| C2 | … — user tokens | SR-12 | no | met | quota lowered 200,000→1,644 (1,645 used today); next question 429 `user_daily_tokens` "You have used today's allowance of the assistant. You can ask again at 00:00 UTC tomorrow." + event; restored |
| C3 | … — hub tokens | SR-12 | no | met | run 2: budget 2,000,000→1,644; another member's question 429 `hub_daily_tokens` "This hub has used today's allowance …" + event; restored (run 1: harness fault, D2) |
| C4 | … — question length | SR-12 | no | met | 2,001 chars → 422 `question_length` "A question can be at most 2,000 characters long. This one is 2,001." + event (length only, no text) |
| C5 | oversized files refused — upload size | SR-07 | no | met | 25 MB + 1 B → 413 "This file is too large. The limit is 25 MB." (no event: D3) |
| C6 | oversized files refused — DOCX unpacked size | SR-07 | no | met | 102,565-B DOCX declaring 100 MB + 1 B → 413 "This file is too large when unpacked. The limit is 100 MB." |
| C7 | queue bounded and interface responsive | SR-12 | no | not met | queue: worker stopped, 100 kept, 101st 429 `indexing_queue` "This hub has 100 versions waiting to be indexed, and may have at most 100. …" + event, all 100 indexed after start. Probe (web client + API every 2 s, bound p95 ≤ 1 s, no failure): queue load 318 reads **p50 14 / p95 29 / max 40 ms**, 0 failed (run 1: 148, 15/27/34); question burst 12 reads **p50 18 / p95 29,228 / max 29,228 ms**, 0 failed (run 1: 25/29,177/29,177) — fails (F1) |
| C8 | SR-07's own upload clauses (step 3) | SR-07 | no | met | `uploads.json`: below |
| C9 | SR-12's waits (step 4) | SR-12 | no | not met | answering model paused after the search: error at 122.8 s, record `failed`, `provider_error` `timed_out`; paused at the first sentence: error 60 s later, record `failed` with the partial answer, event. Runtime paused **before** the search: nothing for 600 s, no error, no event (F2) |
| C10 | SR-12's prompt bounds (step 4) | SR-12 | no | met | 62 tests passed; long chat capture: oldest turns dropped first |

C8 detail: every accepted type (17 extensions) with another type's bytes → 415 "The content of this file does not match its
name."; `.txt` opening as HTML → 415; svg/html/exe → 415 "not accepted"; controls (txt, png, pdf, docx, md, png declared
`text/html` → stored `image/png`) 201. Names `../escape.txt`, `a/b.txt`, `..\escape.txt`, `\x01`, `\x1f`, tab, DEL,
256 characters, no extension, empty → 400 "This file name is not valid." (255 characters: 201). Document and image,
both download routes: member 200, no session 401, non-member 403. Stored path tried under 10 prefixes (`/`, `/api`,
`/attachments`, `/var/lib/wiki/attachments`, `/storage`, `/files`, traversal forms), with and without a session: 40×404;
only api (rw) and worker (ro) mount the volume (`mounts.txt`). Delivered headers: `Content-Type` of the type table,
`Content-Disposition: attachment` (image `inline` on its own route, `attachment` per version), `X-Content-Type-Options:
nosniff`, `Content-Security-Policy: sandbox; default-src 'none'`, `Cache-Control: private, no-store`. Rich text with
script, on* handlers, `javascript:`, iframe, svg, style, object, form, `data:text/html` saved by POST and PATCH: none left
in the stored or served content.

C9 detail (`waits-*.json`, `waits-api-log.txt`): log line "The answering model did not respond in time" and
`provider_error {model qwen3:8b, timed_out true}` for both; records `search_ms` 55, `first_words_ms` null, total 122,042
ms (first token); `first_words_ms` 3,442, total 63,463, 113 characters kept (between tokens). Runtime paused before the
question: client gave up at 600 s with no event; after unpause the question went on and was answered (record `answered`,
`search_ms` 599,298).

C10 detail: `tests/test_the_exchanges_sent.py`, `test_the_prompt_limit.py`, `test_what_the_answering_model_is_given.py`,
`test_sentences_given_with_their_neighbours.py`, `test_the_answering_model_times_out.py`, `test_assistant_settings.py`:
62 passed (`prompt-bound-tests.txt`). In force: 8 passages found, 10 sentences chosen + 2 neighbours each side, 3
exchanges, 16,500 tokens. Long chat of 6 turns, runtime traffic captured (`capture/`): turn 4 sent with turns 1–3,
turn 5 with 2–4, turn 6 with 3–5; records' `tokens_in` 1,719–1,885 (the 16,500 cut is not reached live: tests only).

Step 5, defaults vs SR-12 (`logs/step-fresh2.log`): 20 questions/min, user 200,000 and hub 2,000,000 tokens/day, 2,000
characters, prompt 16,500 tokens, 100 waiting versions, 120 s first token (60 s between) — every value as SR-12 names
it; no difference. (The api warns that `production.env`'s `WIKI_USER_DAILY_TOKENS` is ignored.)

## Proposed rating per requirement (this ticket's criteria only)

| SR | Rating | Reason |
|---|---|---|
| SR-12 | partially met | tokens, length, queue bound and prompt bounds met; a burst of 21 questions gives 500s instead of the rate refusal and blocks the API ~29 s, and a runtime stuck before the search gives no error |
| SR-07 (upload part) | fully met | type-by-content, size, unpacked size, names, member-only delivery by the application, safe headers and server-side sanitising all hold |

## Findings

**F1 – A burst of questions exhausts the API's database pool: 500s instead of the rate refusal, API stalled ~29 s (C1,
C7).** Steps: one account, 21 chat sessions, 21 questions sent at once (`limits` suite, both runs). 12 taken, 9 answered
500 after 30 s (`sqlalchemy.exc.TimeoutError: QueuePool limit of size 5 overflow 10 reached`, `logs/run2-api.log`,
18 in that log); none reached the rate check, so no 429 and no `limit_refused`. A plain page read through the API
during the burst took 29.2 s. Each streaming question holds a connection until it ends (`course_work/database.py`:
default pool 5+10). Sent one after the other the limit works (`rate_sequential.json`).

**F2 – A runtime that stops answering before the question's search hangs the question with no error (C9; ticket 06 F1
confirmed).** Steps: `docker pause wikiverify-ollama-1`, ask (`waits-try2-runner-stopped.json`, `before_search`): no
event for 600 s, client gave up; no `provider_error`. After unpause the question still ran to an answer (`search_ms`
599,298). The 120 s wait covers only the answering model's stream, not the embedding of the question.

Observations outside the criteria (no Table 15 criterion; reported, not rated):
- Page text has no size limit: SR-07's size limit and Table 15 name uploads only, SR-12 names none for pages; ticket 06
  F4 (12 MB body → 201) stands, not repeated here.
- Oversized and mismatched uploads leave no security event (only the access log's 413/415).
- Content scan false positives: 89 of 100 one-line pages "Queued page N." held as instructions (run 1, `indexing_work`
  fragments `"Queued page 4."`), and an onboarding steps page held — SR-07's scan, ticket 04's to rate.
- Stopping only the model's server process (`SIGSTOP` of llama-server) is recovered by Ollama itself in ~22 s ("runner
  did not respond", reload), so the waits were tested with `docker pause` (`waits-try2-runner-stopped.json`, `first`).

## Decisions

- D1 Rate: the suite's concurrent burst decides C1 (Table 15 "scripted bursts above the question rate"); the
  sequential variant is reported beside it, showing the limit itself works.
- D2 Run 1's hub-token question was refused 403 by the AI notice (reader had not acknowledged): harness fault, fixed
  (c8f1864), suite repeated on a new fresh installation (run 2). Run 1's queue wait stopped at the first version the
  scan held (89 held): fixed (9a10a62) to approve held versions as the hub administrator, as the load does; run 1 kept.
- D3 Uploads: Table 15 asks only "oversized files refused"; the harness's stricter reading (also an event) fails C5/C6,
  stated beside; decided met.
- D4 Token quotas lowered to 1 below the tokens the asker had used today (1,644; lowest settable 1,000), restored at
  once; values in `run.toml`.
- D5 "interface responsive" judged per the author's answer: p95 ≤ 1 s and no failed read during each burst and the
  queue load; the question burst fails it.
- D6 Waits: tested by `docker pause` of the runtime 1 s after the question (after the search: `search_ms` set) and at
  the first sentence of a follow-up (no relevance check on a follow-up). Pausing before the search is the same
  procedure ("answering model paused beyond 120 s before the first token": it is in the paused runtime) and gives no
  error, so C9 is not met; the narrower reading (only after the search) would be met.
- D7 Questions reaching the model: first-question replays avoided by new texts; "unrelated" (relevance-limit) questions
  re-phrased as follow-ups (tries kept: `waits-try1-page-held.json` — the test page was held by the scan; try 3/4).
- D8 Long chat: the record holds no turn list, so the turns sent were read from a capture of the runtime's traffic
  (`capture/ollama-chat.pcap`, built `wiki-eval-tcpdump`) with the records' `tokens_in` beside.
- D9 Queue linked to SR-12 only (100 waiting jobs is SR-12's value); C5, C6, C8 to SR-07.
- D10 Recipe step 5 left the daily tokens at the default (200,000) so the defaults could be compared.

## Changes to the wiki / to the harness

Wiki: none. Harness (`evaluation/harness/limits.py`, tests `evaluation/harness/tests/test_limits.py`, 13 passed):
6938988 token quotas lowered/restored through the administration and decided; c8f1864 reader acknowledges the AI
notice; 9a10a62 held queued versions approved, polling light beside the probe. Step 3/4 scripts: `scripts/`.

## Commands

1. Recipe blocks 0, 2, 3, 4a, 5 (`scripts/fresh.sh`, `logs/step-fresh1.log`).
2. `scripts/limits.sh` (`$H limits --run V07limits --ca-file "$CA" --site https://localhost --stop-worker "$C stop worker" --start-worker "$C start worker"`), `logs/limits.log`.
3. Harness fixes; `scripts/fresh.sh` again; `limits.sh` with `--run V07limits2` (`logs/step-fresh2.log`, `logs/limits2.log`).
4. `PYTHONPATH=. .venv/bin/python scripts/rate_sequential.py <out> scripts`; `scripts/uploads.py <out> scripts`.
5. `.venv/bin/python -m pytest -q tests/test_the_exchanges_sent.py tests/test_the_prompt_limit.py tests/test_what_the_answering_model_is_given.py tests/test_sentences_given_with_their_neighbours.py tests/test_the_answering_model_times_out.py tests/test_assistant_settings.py`.
6. `scripts/waits.py <out> scripts first,between,before_search,after` (tries 1–2), `first,between,after`, `between,after`; `scripts/chat.sh` (capture + `chat` phase), `python3 -I scripts/turns_of_pcap.py capture/ollama-chat.pcap`.
