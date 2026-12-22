# N03 Faults (NFR-04)

Harness commit 0d5d83e (folder named by d0981de, the ticket's first harness commit; the wiki's code is e6a5330's),
20 December 2026, 08:36–09:36 UTC. Models: `qwen3:8b` (no_thinking, 100% GPU for every fault; on the processor after
fault 6), `bge-m3`, reranking and checking models on the processor. Build: normal (content scan on). Installation:
project `wikiverify` as N02 left it (D7 volume, 200,679 passages), not rebuilt; a hub of its own, "N03 faults hub",
with 15 pages made by the script. No version was held by the content scan; nothing was approved.

## Criteria

| # | Criterion (Table 15, verbatim clause) | NFR | Hard | Result | Evidence |
|---|---|---|---|---|---|
| N03-C1 | "Previous version stays current until the job completes after restart" | 04 | no | **met** | Faults 1, 2, 3: in every reading (every 3 s) between the fault and the end of the work, version 1 was current with its passage and version 2 had none (223, 37, 26 readings). `fault-{1,2,3}/timeline.jsonl`, `result.json` |
| N03-C2 | "no data lost that had already been saved" | 04 | no | **met** | All 11 faults: 0 rows missing, 0 changed among users, hubs, memberships, pages, versions, attachments, attachment versions, chat sessions, chat messages, question records, security events; the other pages' passages and the 1,002 stored files (SHA-256) the same. `fault-*/before.json`, `after.json` |
| N03-C3 | "and no duplicate passages" | 04 | no | **met** | Faults 1, 2, 3: version 2 has 105 passages at 105 distinct positions, equal in count and text to a clean indexing of the same content. `result.json`, `clean.jsonl` |
| N03-C4 | "error shown and question recorded" – the provider stopped, and paused beyond the wait of SR-12 (faults 6, 7, 7b) | 04 | no | **met** | 6: error event "The AI provider returned an error. Please try again.", record `failed`. 7: "The AI model did not respond in time. Please try again." after 132.8 s, record `failed`. 7b: the same sentence as the chat's banner in Chrome, `fault-7b/web-client.png`, record `failed` |
| N03-C5 | "error shown and question recorded" – the database and the API restarted during a question (faults 4a, 4b, 5, 5b, 5c) | 04 | no | **not met** | 4a: error shown, **no record**. 4b: error shown, record `failed`. 5: answer completed, record `answered`. 5b: connection broken, no error event, **no record**. 5c (Chrome): banner "network error", **no record**. |

## Each fault against each criterion

| Fault | Command, moment | Previous stays current | No data lost | No duplicates | Error shown | Recorded |
|---|---|---|---|---|---|---|
| 1 | `kill worker` 20.5 s into indexing; `start worker` 30 s later | met (job taken again after its 10 min, attempt 2, current 663 s after the start) | met | met (105 = 105) | – | – |
| 2 | `restart postgres` (0.6 s) 20.6 s into indexing | met (attempt 1, current after 119 s) | met | met (105 = 105) | – | – |
| 3 | `restart api` (2.6 s) 62.6 s into indexing | met (attempt 1) | met | met (105 = 105) | – | – |
| 4a | `restart postgres` at the first sentence (16.1 s) | – | met | – | met: error event "The AI provider returned an error. Please try again." | **not met**: no record |
| 4b | `restart postgres` 1.8 s into the question, before the first words | – | met | – | met: the same event, at 15.2 s | met: `failed` |
| 5 | `restart api` at the first sentence (18.1 s) | – | met | – | none to show: all 12 sentences and `done` arrived (the API finished the answer, then stopped) | met: `answered` |
| 5b | `restart api` 1.8 s into the question, before the first words | – | met | – | **not met**: connection closed at 12.0 s, no error event | **not met**: no record |
| 5c | as 5b, asked in Chrome | – | met | – | banner "network error" (`fault-5c/web-client.png`) | **not met**: no record |
| 6 | `stop ollama` at the first sentence (13.5 s) | – | met | – | met: error event "The AI provider returned an error. Please try again." after two sentences | met: `failed`, the answer as far as it came; event `provider_error` |
| 7 | `pause ollama` 2.3 s into the question, for 148 s | – | met | – | met: error event "The AI model did not respond in time. Please try again." at 132.8 s | met: `failed`; `provider_error`, `timed_out` |
| 7b | as 7, asked in Chrome, paused 148 s | – | met | – | met: banner with that sentence, the question box usable again (`fault-7b/web-client.png`) | met: `failed` |

After fault 7 a question was answered (10.2 s, GPU). After fault 6, with the provider still stopped, a question ended
at once with "An internal error occurred. Please try again." and a record `failed`; with the provider started again a
question was answered by `qwen3:8b` on the processor in 42.0 s (`checks/`).

## Proposed rating per requirement (this ticket's criteria only)

| NFR | Rating | Reason |
|---|---|---|
| NFR-04 | **partially met** | Nothing saved was lost, the killed job was run again without duplicates and the previous version answered meanwhile, and a stopped or silent provider gives an explicit error and a record; but a question cut by a restart of the database (after the stream began) or of the API (before the first words) leaves no question record, and the API's restart shows no error of the wiki's own. Under NFR-04's own sentence (Table 4), which asks for the error and the record only when the model provider fails, every criterion is met: fully met. |

## Findings

- **F1. A question whose answer is arriving when the database restarts is not recorded (4a).** The stream ends with an
  error event; the API tries once to write the record while the database is still away and logs "The question record
  could not be kept: gaierror". The chat keeps the question without an answer; no record, no security event. Steps:
  `nfr04_faults.py ... fault 4a`. `fault-4a/result.json`, `api.log`.
- **F2. A question that has not ended within the 10 s the API container is given to stop is cut without an error and
  not recorded (5b, 5c).** `restart api` 1.8 s into a question: the API waits for the open answer, is killed after
  10 s, the connection closes mid-stream. The harness's client sees a protocol error, the web client shows "network
  error"; no record. An answer that ends within the 10 s is completed and recorded (5). Steps: `fault 5b`,
  `browser 5c`. `fault-5b/result.json`, `fault-5c/web-client.png`.
- **F3. The database's restart is shown and logged as the provider's failure (4a, 4b).** The error event reads "The AI
  provider returned an error. Please try again." and names `qwen3:8b`; in 4b a security event `provider_error` for
  `qwen3:8b` was written, though the provider answered. `fault-4b/result.json`.
- **F4. A job whose worker was killed waits out its ten minutes** (`TAKEN_FOR`): version 2 became current 663 s after
  the worker was started again, against 120 s for a clean indexing. The previous version answered meanwhile; no
  criterion sets a time. `fault-1/timeline.jsonl`.
- **F5. Faults 2 and 3 did not interrupt the job**: the worker held no transaction at that moment and finished at its
  first attempt. Only fault 1 exercised "run again" (attempts 2).
- **F6 (the host, not the wiki). The runtime's container cannot be started with the GPU on this host until a
  reboot.** After `stop ollama`, `start ollama` and `up --force-recreate ollama` both fail: "failed to fulfil mount
  request: open /usr/lib/libEGL_nvidia.so.620.73.04: no such file or directory" (the libraries replaced by the upgrade
  of 19 December). `provider-started-again.txt`.

## Decisions

- **The clause "error shown and question recorded" is decided twice**: for the provider's faults (C4), which NFR-04's
  own sentence names, and for the restarts of the database and API during a question (C5), since Table 15 lists the
  clause without limiting it and the ticket asks for the record of every question. The rating follows Table 15 (C5
  counts); the reading by Table 4 is given beside it.
- "Error shown" is an `error` event in the stream or a refusal with a message; a connection that only breaks is not.
  In fault 5 nothing failed for the asker, so there was no error to show; it is not counted against the clause.
- **The API's restart was made twice** (5 after the stream began, 5b before the first words), as the ticket asks of
  the database: the first met a kind moment (the answer ended within the stop time), which decides little.
  5c repeats 5b in the browser to see what the web client shows.
- Fault 4b's restart came 1.8 s in, after the search (185 ms) and while the model wrote; fault 7's pause 2.3 s in,
  after the search (272 ms): the 120 s that passed are the wait for the first words.
- "No data lost" compares, per row, a hash of all columns except those the wiki itself changes later (`updated_at`,
  the current-version pointers, `is_latest`, `has_been_current`, a chat's title); for an indexing fault the state
  before is read after the second version was saved and the worker had it, for a question fault before the question.
- "Clean indexing of the same content": the same text saved as a new page of the hub and indexed with no fault.
- The indexing was made slow by the content scan (about 1 s a passage): a page of 105 passages, 139,000 characters of
  generated plain statements, about 110 s. The scan passed all of it.
- The asker is the first system administrator, hub administrator of the hub.
- **Fault 7b ran three times**: the first two were faults of the browser test (the command run from the wrong folder;
  a locator for an element the page does not have, which left the provider paused from 09:10 to 09:30 UTC). Both
  outputs are kept (`fault-7b-first-run-harness-fault/`, `fault-7b-second-run-harness-fault/`); in the second the
  page's snapshot already shows the banner and the record is `failed`. The third run decides.
- **After fault 6 the provider was started without the GPU overlay** (`compose.gpu-runtime.yaml` left out for that
  one `up --no-deps ollama`), since with it the container does not start (F6). `hex.service` was not touched.
- Evidence stays uncommitted except `report.md`, `verdict.toml`, `run.toml`, `env.sh`, `show.py`.

## Changes to the wiki / to the harness

- Wiki: none.
- d0981de `feat(harness)`: `evaluation/verification/nfr04_faults.py`, `frontend/e2e/fault.e2e.ts`,
  `fault.config.ts`. Tests: `evaluation/harness/tests/test_nfr04_faults.py` (5 pass).
- 0d5d83e `fix(harness)`: the browser test's folder, locator and time limits; faults 5b, 5c. The same tests.

## What the next ticket must know

- Everything is started and nothing paused (`state-at-end.txt`): 40 accounts, 12 hubs, 3,016 pages, 201,318
  passages, 222 question records; health `ok`.
- **`wikiverify-ollama-1` now runs without the GPU** (recreated without `compose.gpu-runtime.yaml`); `qwen3:8b` is
  100% CPU. **Until the host is rebooted, any `$C up` with the GPU overlay fails at the runtime's container** (F6):
  N04's fresh installation needs a reboot first, or `GPU` left out.
- `hex.service` is active, as found.

## Commands

```sh
. evaluation/runs/N03-faults_d0981de_2026-12-20/env.sh      # block 0, R, F
$F setup                                   # the hub and its pages; hub.json
$F check 1
$F fault 1; $F fault 2; $F --into 60 fault 3
$F fault 4a; $F fault 4b; $F fault 5
$F pages; $F fault 5b
$F fault 7; $F check 2
$F browser 7b; $F browser 5c
$F fault 6
$C start ollama                            # fails (F6); so does: $C up --detach --no-deps --force-recreate ollama
docker compose -p wikiverify --env-file production.env -f compose.production.yaml -f compose.demo.yaml up --detach --no-deps ollama
$F check 4; docker exec wikiverify-ollama-1 ollama ps
python3 $R/show.py 4a 4b 5 5b 5c 6 7 7b    # the results in short
uv run --group evaluation pytest evaluation/harness/tests/test_nfr04_faults.py
```
