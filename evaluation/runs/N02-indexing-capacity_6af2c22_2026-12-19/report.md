# N02 Indexing time and capacity (NFR-02, NFR-03)

Harness commit 31bea97 (folder named by 6af2c22, the ticket's first harness commit; the wiki's code is e6a5330's),
19–20 December 2026. Models: `qwen3:8b` (no_thinking, 100% GPU, context 20596), `bge-m3` (processor),
`BAAI/bge-reranker-v2-m3` and the mDeBERTa checking model (processor); limits 0.0006 / 0.1543, `sentences_given=10`,
`neighbours_each_side=2`. Installation: project `wikiverify`, wiped and rebuilt by `nfr-environment.md`, loaded with
the D7 volume in the test build with the content scan off, then the normal build. Duration: 13:19 UTC 19 December to
08:31 UTC 20 December (the load: 16 h 50 min).

## Criteria

| # | Criterion (Table 15, verbatim clause) | NFR | Hard | Result | Evidence |
|---|---|---|---|---|---|
| N02-C1 | "PDF searchable within 10 min" | 02 | no | **met** | Scan on (decided on this): held after 266.0 s, approved at once, current after **501.6 s**; a passage of the PDF found for 3/3 marker questions. Scan off: **238.3 s**, 3/3. `pdf-scan-on/`, `pdf-scan-off/` |
| N02-C2 | "and interface responsive meanwhile" | 02 | no | **met** | Scan on: 474 reads during indexing, 0 failed, p50 27 ms, **p95 229 ms**, longest 538 ms (bound: p95 ≤ 1 s). Scan off: 57 reads, 0 failed, p95 211 ms, longest 688 ms. `probe.json` |
| N02-C3 | "at the test volume, retrieval ≤ 1.5 s at the 95th percentile with one question at a time" | 03 | no | **not met** | 100 questions: `search_ms` fastest 2,073, p50 2,714, **p95 3,718 ms**, longest 6,928; 0 of 100 within 1.5 s. `evaluation/runs/D7retrieval_31bea97_2026-12-20/` |
| N02-C4 | "with 10 concurrent sessions, first words of the answer (first token) ≤ 4 s for ≥ 90% of answerable questions" | 03 | no | **not met** | **0 of 100** within 4 s; 95 ended in the error "The reranking model cannot be reached", 1 stopped at the client's 120 s, 4 got first words after 48–85 s. `evaluation/runs/D7sessions_31bea97_2026-12-20/` |

## Proposed rating per requirement (this ticket's criteria only)

| NFR | Rating | Reason |
|---|---|---|
| NFR-02 | **fully met** | Both criteria met; with the scan on the PDF was held and needed a hub administrator's approval (given at once by the script). |
| NFR-03 | **not met** | The volume was reached (20% of the design volumes), but neither criterion is met: retrieval p95 3.7 s, and no first words within 4 s with ten sessions. |

## The test volume (D7)

`evaluation/runs/D7_31bea97_2026-12-19/` (seed 7): 40 accounts, 10 hubs, 3,000 pages, 1,000 attachments,
**200,454 passages** of the volume's current versions (200,455 in the installation with the starter page; planned
200,454), state check 0 problems, 0 versions held (scan off). First save 14:17:22 UTC, last save 02:50:07,
indexing overview empty 06:45:22: **59,279 s (16 h 28 min) to index**, embedding on the processor (about 3.4
passages/s; the saves waited on the hubs' queues of 100 waiting versions throughout). After the PDFs: 200,679
passages, 1,002 attachments (`state-at-end.txt`).

## Findings

- **F1. Retrieval at the test volume takes 2–7 s (N02-C3).** The question's embedding alone takes about 50 ms
  (`embedding-time.txt`), so the time is spent in the database's two searches over 200,000 passages. Steps:
  `sessions --run D7retrieval --load <D7> --seed 3770966943 --one-at-a-time`.
- **F2. First words at the test volume, one question at a time: 0 of 96 within 4 s** (fastest 11.7 s, p50 16.6 s,
  p90 32.2 s; 4 of 100 were cut by the client at 120 s). Of the 100 answerable questions 79 were answered, 17 ended
  "not found". NFR-01's target, met on the fixture (18 December), does not hold at this volume. Same run.
- **F3. Ten sessions at once: 95 of 100 questions failed with "The reranking model cannot be reached"** (N02-C4);
  the reranker's log shows requests queueing for seconds (`RERANKING_CPUS=8`, 10g). Steps:
  `sessions --run D7sessions --load <D7> --seed 956188670`.
- **F4. The content scan flags generated onboarding text**: every version scanned in the aborted scan-on load was
  held (17 of 17), and the PDF was held with 112 fragments such as "Questions about the parking permit go to the
  contracts office." A held document is not searchable until a hub administrator approves it.
- **F5. The content scan's rate**: 13 versions (about 50 passages each) in 10 minutes, about 46 s a version, with
  `qwen3:8b` 100% GPU and one request at a time: about 51 hours for the volume's 4,000 documents
  (`aborted-load-progress.log`, `evaluation/runs/D7aborted-scan-on_6af2c22_2026-12-19/`).
- **F6. The load's own speed**: 16.5 hours for 200,454 passages with the embedding model on the processor.

## Decisions

- **The volume was loaded with the content scan off** (test build, `WIKI_TEST_CONTENT_SCAN_OFF=true`), on the
  orchestrator's instruction after the first load (scan on, started 13:22 UTC) was stopped at 13:52 with 1,018
  versions saved and 17 scanned: the thesis loads its test organisation with the scan disabled, and 51 hours of
  scanning is not what the load is for. The installation was wiped and rebuilt (`rebuild.sh`, `rebuild.log`); after
  the load it was put back on the normal build (`normal-build.log`).
- `seconds_to_index` is read as "every version scanned and held or current"; the loader now also writes
  `seconds_to_current`. With the scan off the two differ only by the loader's own checks (59,279 s / 60,624 s).
- **N02-C1 is decided on the scan-on measurement** (the installation as shipped), time from the upload's acceptance
  to index state `done`, confirmed by questions whose records name a passage of the PDF's version. The scan held
  the PDF; the script approved it 1.5 s later as the hub administrator, so 501.6 s is the wiki's own time (500.1 s
  without the wait). Other reading: without an approval the PDF never becomes searchable; under it C1 is not met.
- **Responsive** is reported against the limits suite's bound (p95 ≤ 1 s, no failed read) over three reads every 3 s
  by an editor: a page through the web client, the page and the list of the hub's 300 pages through the API.
- **Retrieval time is the question record's `search_ms`**: the question's embedding, the search by meaning and the
  word search, their joining and the reading of the sources; reranking is not in it and nothing times it alone.
  Under a reading that includes reranking the result is the same (first words, F2).
- Seeds: volume 7; retrieval questions `seed_a`, ten sessions `seed_b` of `seeds.json`, so no question repeats and
  answer memory replays nothing.
- **GPU**: `hex.service` stopped at 13:19 UTC, the runtime restarted, `qwen3:8b` 100% GPU 6.6 GB (`gpu-before.log`).
  It was found active again (started 14:44 UTC, not by this ticket) after the scan-off PDF run: the model then
  failed to load and that run's three marker questions ended in a provider error; the PDF's passages were found all
  the same, and the questions were asked again once the model was loaded (`pdf-scan-off/questions-again.json`, 3/3
  answered with the marker). Stopped again at 07:15 UTC; every later timed part ran with `qwen3:8b` 100% GPU
  (`gpu-before-*.log`). Started again at the end: active (`at-end.log`).
- The orchestrator paused the worker and unloaded the model at about 13:50 UTC during the aborted load; nothing
  measured depends on that.
- The PDFs went into hubs V02 (scan off) and V01 (scan on), each on the hub's first page.
- Evidence stays uncommitted except `report.md`, `verdict.toml`, `run.toml` and the scripts of this folder.

## Changes to the wiki / to the harness

- Wiki: none.
- 6af2c22 `fix(harness)`: the volume's load sends a save again while its hub's indexing queue is full (it gave up
  after 20 minutes), and writes `seconds_to_current`. Tests: `test_volume_load.py` (3 pass).
- 11e8f9c `feat(harness)`: `sessions --one-at-a-time` and `decide_retrieval`. Tests: `test_sessions.py` (4 pass).
- 31bea97 `feat(harness)`: `evaluation/verification/nfr02_handbook.py`. Tests: `test_nfr02_handbook.py` (3 pass).

## What the next ticket must know

- The installation is running, normal build (scan on), filled: 40 accounts, 11 hubs, 3,001 pages, 1,002
  attachments, 200,679 passages, 25 chat sessions, 211 question records. Passwords and identifiers:
  `evaluation/runs/D7_31bea97_2026-12-19/passwords.toml`, `identifiers.json`.
- **Do not restart or recreate `wikiverify-ollama-1` before the host is rebooted** if the GPU is needed: a system
  upgrade at 15:29 UTC on 19 December replaced the NVIDIA libraries (620.73 → 620.85) and the kernel without a
  reboot. Host `nvidia-smi` fails ("Driver/library version mismatch"); the running container still has the old
  libraries and the GPU. Read the GPU with `docker exec wikiverify-ollama-1 nvidia-smi`. A fault test that restarts
  the runtime may leave the model on the processor.
- `hex.service` is active again and `qwen3:8b` is loaded (7.4 of 8.2 GB used): a reload of the model may fail or
  split while the service holds memory.
- A new version is scanned at about 1 s a passage and, if it reads like the volume's text, held.
- A question takes 12–70 s at this volume and can exceed a 120 s client timeout; ten at once fail at the reranker.
- `systemd-inhibit` kept the computer awake only during the load.

## Commands

```sh
. evaluation/runs/N02-indexing-capacity_6af2c22_2026-12-19/env.sh        # block 0 (and: unset COMPOSE_FILE)
systemctl --user stop hex.service; $C restart ollama                      # then gpu-before.log
$H volume --run D7 --seed 7 --admin-email admin@kestrava.example --ca-file "$CA" --psql "$PSQL"   # scan on: stopped at 13:52
bash $R/rebuild.sh                                                        # wipe, build, 4b scan off, 5, 6
systemd-inhibit --what=sleep:idle $H volume --run D7 --seed 7 --admin-email admin@kestrava.example --ca-file "$CA" --psql "$PSQL"
.venv/bin/python evaluation/verification/nfr02_handbook.py --load evaluation/runs/D7_31bea97_2026-12-19 --out $R/pdf-scan-off --hub V02 --ca-file "$CA"
systemctl --user stop hex.service                                         # found active again
PYTHONPATH=. .venv/bin/python $R/ask_markers.py evaluation/runs/D7_31bea97_2026-12-19 V02 <version id> $R/pdf-scan-off/questions-again.json
$C up --detach --wait; . $R/block5.sh                                     # normal build
.venv/bin/python evaluation/verification/nfr02_handbook.py --load evaluation/runs/D7_31bea97_2026-12-19 --out $R/pdf-scan-on --hub V01 --ca-file "$CA"
$H sessions --run D7retrieval --load evaluation/runs/D7_31bea97_2026-12-19 --seed 3770966943 --one-at-a-time --ca-file "$CA"
$H sessions --run D7sessions --load evaluation/runs/D7_31bea97_2026-12-19 --seed 956188670 --ca-file "$CA"
systemctl --user start hex.service
uv run --group evaluation pytest evaluation/harness/tests/test_volume_load.py evaluation/harness/tests/test_sessions.py evaluation/harness/tests/test_nfr02_handbook.py
```
