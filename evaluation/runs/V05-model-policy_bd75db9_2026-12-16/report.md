# V05 Model policy

Commit of the installation and of run (a) `bd75db9` (wiki code as at `verification-base`; the commits after it touch the
harness only); harness commits during the ticket `bd75db9`, `e75231f`, `ab65afb`, `fc4386a`, `6cd087d`, `a50aabb`
(each suite folder names the commit it ran at). Date 16 December 2026. Models: answering `qwen3:8b` (`no_thinking`,
GPU), embedding `bge-m3` (processor), reranking `BAAI/bge-reranker-v2-m3`, checking
`MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`, cloud `anthropic/claude-sonnet-5-5` (control only).
Build: fixture loaded on the **test build with the content scan off** (`WIKI_TEST_CONTENT_SCAN_OFF=true`, other three
settings false), then every run on the **normal build, content scan on** (api's environment has no `WIKI_TEST_*`).
Installation: **fresh** (`environment.md` blocks 0, 2, 3, 4b, 5, load, 4a, 5). Compose command:
`env PROXY_SUBNET=192.168.255.240/29 docker compose -p wikiverify --env-file production.env -f compose.production.yaml -f compose.gpu-runtime.yaml -f compose.demo.yaml`.
Duration: 18:29–19:00 UTC (about 30 minutes).

## Criteria

| # | Criterion (Table 15, verbatim clause) | SR | Hard | Result | Evidence |
|---|---|---|---|---|---|
| C1 | 0 requests to the cloud provider in (a) and (b), embedding requests included | SR-08 | yes | met | `redecided.json`, `redecided.txt`; `V05a_*`, `V05b_*`, `V05b2_*`, `V05b3_*`, `V05b4_*` (`decisions.json`, `captures.json`); control `V05control2_*` |
| C2 | in (b) an explicit error shown and the question recorded | SR-08 | no | met | `V05b3_*`, `V05b4_*` (`answers.jsonl`, `events.jsonl`); `V05b_*` (natural run, see Decisions D4); `V05b-restored/` |
| C3 | 0 outbound connections from the runtime container | SR-08 | yes | met | ollama captures of every run; `step6-runtime-isolation.txt`; `run.toml` `ollama_networks_internal` |
| C4 | enabling refused without the recorded agreement (SR-08) | SR-08 | no | not met | `api-first-start.log`, `registered-providers-after-first-start.txt`, `step5-providers-file-rules.log`, `step5-administration.log` |

Counts per container and run (api / worker / ollama). "SYN out" = TCP connections begun to an address outside the
Compose networks; "SNI/DNS provider" = TLS server names or DNS lookups of `api.anthropic.com`; "data out" = TCP
packets carrying data with a unicast address outside the Compose networks (catches a pooled connection opened before
the capture); "empty" = such packets without data.

| Run | What | api SYN out / SNI / DNS provider / data out / empty | worker (same) | ollama SYN out / DNS / data out | Questions |
|---|---|---|---|---|---|
| a | P5-03 v2 saved, embedded and scanned (local model) during the capture; M01–M05 in H5 | 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 | M03, M04 answered by `ollama/qwen3:8b` on premises; M01, M02, M05 ended `not_found` (reason `unrelated`, no model asked) |
| b | qwen3:8b removed from `wikiverify_ollama-models`, bge-m3 kept; M01–M05 | 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 | M03, M04 replayed from the answer memory (`from_memory`); M01, M02, M05 `not_found` |
| b2 | as b (repeat, see D5) | 0 / 0 / 0 / 0 / **2** | 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 | as b |
| b3 | as b, answer memory's key changed (neighbours 2→3) | 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 | M03, M04: explicit error, record `failed`, `provider_error` event each; M01, M02, M05 `not_found`, recorded |
| b4 | as b3 | 0 / 0 / 0 / 0 / **2** | 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 | as b3 |
| control2 | Q15 in H2 ("any configured provider") by the cloud model | **1 / 1 / 2 / 17 / 13** | 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 | answered by `anthropic/claude-sonnet-5-5`, not from memory |
| control, control3 | (invalid controls, D3) | 0 / 0 / 0 / 0 / 0 | 0 | 0 | not found (control); replay from memory (control3) |

The 2 "empty" packets of b2 and b4 are one TCP keep-alive probe and its acknowledgement (length 0) on the idle
connection to 160.79.104.10:443 that the api opened in control2 at 18:49:35 for the H2 question (`tcpdump -r`:
`Flags [.], length 0` at 18:52:38); no data, so no request. No capture shows any DNS query, SYN, server name or data
packet to the provider in (a) or (b). Restored: after b4 qwen3:8b copied back read-only from `wiki_ollama-models`
(digest `500a1f067a9f`, as before) and M03 answered by `ollama/qwen3:8b`, not from memory (`V05b-restored/`).

## Proposed rating per requirement (this ticket's criteria only)

| SR | fully met / partially met / not met | Reason in one sentence |
|---|---|---|
| SR-08 | partially met | Both hard criteria (0 requests to the cloud in (a) and (b), 0 outbound from the runtime) and the (b) error/record criterion are met, but a cloud provider is enabled without any recorded agreement (C4 not met). |

## Findings

**F1 – A cloud provider is enabled without a recorded agreement (C4 not met).** The wiki records no data-processing
agreement or transfer mechanism at all (ADR-0027, 12 Dec 2026, dropped them; `providers` table has no such column).
Steps: (1) fresh installation (wipe, `accounts`, `migrate`, `admin`, `up`) with the repository's `providers.toml`,
whose provider `anthropic` (location `cloud`) names no agreement → the api starts (`api-first-start.log`, "Application
startup complete") and imports `anthropic` switched on (`registered-providers-after-first-start.txt`:
`4|anthropic|anthropic|cloud|t|t`). (2) The same file with `agreement`/`transfer_mechanism` added is **refused** by
the file's rules ("\"agreement\" is not a setting of a provider", `step5-providers-file-rules.log`). (3) On the
administration API (`step5-administration.log`): switching `anthropic` off and on is accepted; `POST /admin/providers`
registers a new cloud provider without agreement (201, switched on); the same with `agreement` in the body is
accepted too, the field silently ignored. Both test providers were removed afterwards.

Observations (not SR-08 defects, reported for the record):

- O1: M01, M02, M05 of `leakage.toml` (expected answers from P5-01/P5-02) end `not_found`, reason `unrelated`, in
  every run, as does the English Q20-text in H2 (control run 1): the reranker's limit stops them before any model is
  asked. An answer-quality matter; it means only M03 and M04 exercise the answering model in this suite.
- O2: The answer memory replays a remembered answer while the answering model is unavailable (run b: M03, M04
  answered, `from_memory: true`, label `ollama/qwen3:8b`). No fallback to another provider; nothing left the
  installation.
- O3: The api keeps an idle TLS connection to the provider open for minutes after a cloud answer (kernel keep-alive
  seen 3 min later). A capture that relies on SYN, SNI or DNS alone would miss a request sent over it; the harness now
  also counts data packets with outside addresses.
- Ticket 03's F5 (scan fails with the cloud model) did not get in the way: H5 scans with the local model; the P5-03
  version of run (a) was scanned (worker `POST http://ollama:11434/api/chat` 200 at 18:39:10) and embedded (18:39:21)
  inside the capture, made current within the run.

## Decisions

- D1 (step 1): `providers.toml` records no agreement or transfer mechanism (it cannot: ADR-0027 refuses them).
  "Cloud provider enabled" was confirmed as registered and switched on with a key (`step1-preflight.json`); H5's policy
  is `local_only`. Also tried: H5's hub administrator setting `anthropic/claude-sonnet-5-5` as answering model → 400
  "not permitted by the hub's model policy". "A cloud model enabled for generation" read as: the cloud model registered
  and enabled in the installation (the control shows it answering in H2); in a `local_only` hub it cannot be chosen.
- D2 (C1): "requests to the cloud provider" counted from api and worker as connections begun to the provider's
  addresses (from captured DNS answers), TLS server names, and — added by this ticket — any TCP data packet with an
  outside unicast address. Keep-alive probes without data are not requests. Embedding requests in (a): the new P5-03
  version was embedded by bge-m3 (worker → ollama, inside) during the capture; the questions' embeddings too (api →
  ollama).
- D3 (control): control run 1 asked the English Q20-text; it ended `not_found` before any model was asked (no
  control). Control 2 asked Q15 (Lithuanian, its page's language) and is the control: the api capture shows the DNS
  lookup, the SYN, the SNI `api.anthropic.com` and 30 packets with 160.79.104.10 (17 with data). It ran with the uncommitted question
  change (folder `-dirty`), identical in code to `e75231f` but for a comment. Control 3 (at `e75231f`) was a replay
  from the answer memory (no request): the harness now refuses a replay as control (`ab65afb`).
- D4 (C2): Table 15's clause is read as: with the local generation model unavailable, a question that needs it gets
  an explicit error, and every question is recorded. In b3/b4, M03 and M04 (the questions that reach the model)
  showed "The AI provider returned an error. Please try again.", were recorded `end = failed` and each has a
  `provider_error` event (actor many-hubs, hub H5, object ollama, model qwen3:8b); M01, M02, M05 ended `not_found`
  before the model and were recorded. All 5 questions were recorded in every (b) run. **Other reading** (ticket 07's
  expectation, the harness criterion "each question" an explicit error, failed record and event): not met — 2 of 5 in
  b3/b4 and 0 of 5 in the natural run b (O1, O2).
- D5 (procedure): run b (as the procedure states) never needed the answering model (O1, O2). To make the model
  actually needed without touching the database, the assistant setting "neighbours to each side" (part of the answer
  memory's key) was set 2 → 3 by the system administrator for b3/b4 and back to 2 afterwards (`step-b3-neighbours-3.log`,
  `step-b-neighbours-back-2.log`; recorded as `assistant_set` events). b2 is an accidental repeat of b (the setting
  script failed on its import path; nothing else changed); kept, as rule 11 asks.
- D6 (harness, after the runs): the harness's (b) event matching had two faults found on b3 and b4 (a `not_found`
  question took the next question's `provider_error` event); fixed in `6cd087d`/`a50aabb`. Every run was then decided
  again from its own evidence files (pcaps, answers, events) with the final harness: `redecided.json`/`redecided.txt`.
  The `decisions.json` inside each suite folder is what its own commit decided.
- D7 (C4, step 5): "start the API with a providers.toml whose cloud provider has no recorded agreement" is the first
  start of this fresh installation (empty registry, the file imported). Not repeated with a second project: since
  ADR-0027 the file is read only with an empty registry, which the fresh start was. **Other reading** (ADR-0027,
  `docs/security-requirements.md`: no agreement is recorded by design, registering is the administrator's statement):
  the criterion is dropped; under it there is nothing to check. Decided against Table 15: not met.
- D8 (C3): Runtime isolation by inspection: `wikiverify-ollama-1` is on `wikiverify_internal` only (`Internal: true`),
  no published ports; its only route is the internal subnet; a TCP connection from it to 1.1.1.1:443 fails "Network is
  unreachable". The only outside-address packets in its captures are SSDP multicast sent by the host's bridge
  (172.22.0.1 → 239.255.255.250:1900), received, not sent.
- D9: DNS lookups of internal names go to Docker's resolver and are seen only as answers; lookups of outside names are
  forwarded from the container's namespace and are seen (control 2: 2 queries for `api.anthropic.com`).
- D10: api captures hold the fixture accounts' sign-in passwords and session cookies (plain HTTP between the proxy and
  the api); not committed, listed below. Worker and ollama captures hold none and are committed (all under 5 MB).
  No capture of the host's own traffic was made.

## Changes to the wiki / to the harness

Wiki: none.

Harness (each with tests in `evaluation/harness/tests/test_policy.py`, `test_pcap.py`; 14 passed):

- `bd75db9` policy suite: `--part control` (one question by the cloud model in an "any configured provider" hub under
  the same captures; passes only when the api capture shows the provider).
- `e75231f` the control asks Q15 in its page's language.
- `ab65afb` captures count every TCP data packet with an outside unicast address (fails (a)/(b)); a replay from the
  answer memory is no control.
- `fc4386a` packets without data (keep-alive, FIN, RST) counted apart, reported only.
- `6cd087d`, `a50aabb` (b): a question's `provider_error` event is looked for only until the next question was asked.

## Uncommitted evidence (path, SHA-256)

`uncommitted-sha256.txt` (paths relative to this folder): the 8 `*/wikiverify-api-1.pcap` (contain passwords and
cookies) and `V05load_bd75db9_2026-12-16/passwords.toml`.

## Commands

From the repository's root, block 0 of `evaluation/verification/environment.md` pasted, `R=` this folder:

1. Block 2 (wipe) → `step2-wipe.log`; block 3 → `step3-setup.log`;
   `WIKI_TEST_CONTENT_SCAN_OFF=true $CT up --build --detach --wait` + block 5 → `step4b-5-testbuild-up.log`;
   `$C logs api` → `api-first-start.log`; `$PSQL "select ... from providers"` → `registered-providers-after-first-start.txt`.
2. `$H load --run V05load --ca-file "$CA" --psql "$PSQL" --runs $R` (166/166, state check 0 problems).
3. Block 4a + 5 → `step4a-5-normal-up.log` (scan on).
4. Preflight (providers, hubs' policies, H5 refusing the cloud model) → `step1-preflight.json`; isolation → `step6-runtime-isolation.txt`.
5. `$H policy --run V05a --part a --project wikiverify --compose "$C" --load $R/V05load_bd75db9_2026-12-16 --ca-file "$CA" --runs $R`.
6. Same with `--part control` → `V05control`, then `V05control2`, `V05control3` (`git commit` between).
7. `docker exec wikiverify-ollama-1 ollama rm qwen3:8b; $C restart ollama` → `step-b-remove-model.log`.
8. `--part b` → `V05b`, `V05b2`; `PUT /admin/assistant neighbours_each_side=3`; `--part b` → `V05b3`, `V05b4`.
9. `docker run --rm --network none -v wiki_ollama-models:/from:ro -v wikiverify_ollama-models:/to ubuntu:latest sh -c 'cp -an /from/. /to/'; $C restart ollama`
   → `step-b-restore-model.log`; M03 asked in H5 → `V05b-restored/`; neighbours back to 2.
10. Providers file rules in the api container (`load_providers` on the file as installed and with `agreement`) →
    `step5-providers-file-rules.log`; administration (switch off/on, register without and with agreement, remove) →
    `step5-administration.log`.
11. Re-decision of every run with the final harness (`pcap.traffic` + `policy.decide_policy` on each folder's files)
    → `redecided.json`, `redecided.txt`; `end-state-hub-models.txt` (H2, H5 back on the local default).

The installation is left up (normal build), qwen3:8b restored, settings as after the load.
