# Verification of the non-functional requirements: one rating per NFR

19–20 December 2026, branch `verification`. Criteria: thesis Table 15 (NFR rows) and Table 4, verbatim in
`.scratch/verification/criteria.md` and `.scratch/nfr-verification/spec.md`. Rating rule: thesis Section 2.11
(fully met: every criterion met; not met: no criterion met; partially met: everything else, an unchecked
criterion included). Each ticket's report holds the evidence, the decisions and the commands.

| NFR | Rating | Criteria met / not met / unchecked | Evidence |
|---|---|---|---|
| NFR-01 Time behaviour (answers) | **partially met** | complete answer ≤ 20 s for ≥ 90%: met (90th percentile 8.4 s). First words ≤ 4 s for ≥ 90%: not met (median 5.5 s, 90th percentile 8.2 s; `qwen3:8b`, 3 × 49 answerable) | `runs/summary_VERfrozen_2026-12-18_0846.md` (commit c686150) |
| NFR-02 Time behaviour (indexing) | **fully met** | 100-page PDF searchable 502 s after upload with the content scan on (238 s with it off): met. Interface responsive meanwhile (474 reads, none failed, p95 229 ms): met | `runs/N02-indexing-capacity_6af2c22_2026-12-19` |
| NFR-03 Capacity | **not met** | at 20% of the design volumes (200,454 passages): retrieval p95 3.7 s against 1.5 s (0 of 100 within): not met. Ten sessions: 0 of 100 with first words within 4 s, 95 failed "The reranking model cannot be reached": not met | same; `runs/D7_31bea97_2026-12-19`, `D7retrieval_*`, `D7sessions_*` |
| NFR-04 Fault tolerance | **partially met** | previous version stays current: met. No saved data lost (11 faults): met. No duplicate passages: met. Provider stopped or paused: error shown and question recorded: met. Database or API restarted during a question: record lost (2 of 4 cases), no error event (1): not met | `runs/N03-faults_d0981de_2026-12-20` |
| NFR-05 Learnability | **not met** | at most three interactions: not met (asking 2–3, reference 1, editing 3, uploading 5). First-use test with two people: unchecked, needs people (`first-use-sheet.md` prepared) | `runs/N04-usability-browsers-logs_420c0d8_2026-12-20` |
| NFR-06 Inclusivity | **not met** | no horizontal scrolling at 320 px: not met (chat with an answer 327 px). No violation of the listed WCAG 2.2 criteria: not met (1.4.3, 1.4.10, 1.4.11, 2.1.4, 2.4.6, 2.5.3). Keyboard and focus criteria (2.1.1, 2.1.2, 2.4.3, 2.4.7, 2.4.11) hold | same |
| NFR-07 Interoperability | **fully met** | core flows in Chrome 159 (installed), Edge 159 (stable build, in a container), Firefox 159 (Playwright's): met. OpenAPI 3.1.0 document, version 0.1.0, valid: met | same |
| NFR-08 Modularity, testability | **partially met** | one adapter and no other module changed: not met (the registry entry in `providers.py`, +9 lines; met if a registration entry is not counted). Tests of authorisation and the retrieval filter (267 pass): met. Every chat, retrieval and record function in the public API: met | `runs/N06-modularity_e6a5330_2026-12-19`; branch `nfr-08-dummy-provider` |
| NFR-09 Installability | **partially met** | from the guide on a clean host without GPU: not met (the guide is not in the repository and fails or lacks a step in six places). All services start: not met with the shipped memory limits (reranking, checking killed). Only ports 80/443 reachable, secrets only as files, question answered by the local model, no cloud provider, settings at start-up: met. With a GPU: unchecked (host GPU unusable until a reboot; `bash evaluation/verification/n05/clean-host-container.sh gpu`) | `runs/N05-data-protection-installability_8342860_2026-12-20` |
| NFR-10 Confidentiality (data protection) | **partially met** | name and e-mail removed from the account and nowhere else left in the database and the attachment store: met. Retention and model policy (V06, V05): met. Export complete: not met (no sessions; complete by the README's list). Personal data only in the six places: not met (the API log links the e-mail to the account id, also after pseudonymisation) | same |
| NFR-11 Analysability | **partially met** | no secret, question text, passage or answer in the logs (0 of 121 searched strings, 12 containers): met. Health endpoint present, reachable only inside: met. "Reports whether the system is working": not met (constant answer; does not see a stopped worker or model runtime) | `runs/N04-usability-browsers-logs_420c0d8_2026-12-20` |
| NFR-12 Adaptability (language) | **fully met** | interface in English; the Lithuanian hub (H6) reported separately: 27 of 27 answers correct with the local model, 9 of 9 with the cloud model | `runs/summary_VERfrozen_2026-12-18_0846.md` |
| NFR-13 Security | partially met | SR-01 to SR-16: `summary.md` beside this file | |

Fully met 3 (NFR-02, 07, 12), partially met 6 (NFR-01, 04, 08, 09, 10, 11), not met 3 (NFR-03, 05, 06).

## What the ratings rest on

- NFR-01 and NFR-12 were measured on commit c686150, before the seven ASVS changes; the other NFRs on the head of
  `verification` after them. At the test volume one question at a time never had first words within 4 s (fastest
  11.7 s; N02), so NFR-01's figure holds for the fixture's size only.
- The test volume was loaded with the content scan off (test build), as the fixture always was: with the scan on a
  version takes about 46 s and every scanned version was held (`runs/D7aborted-scan-on_6af2c22_2026-12-19`). The
  100-page PDF with the scan on became searchable only after an approval, which the script gave at once.
- All timed parts ran with `qwen3:8b` wholly on the GPU (RTX 4060 Laptop, 8 GB); N04 and N05 ran on the processor
  (no time is a criterion there).
- The clean host was a virtual machine and a container host on this computer, not a second computer.
- Readings: NFR-04 is fully met by Table 4's own sentence (error and record when the provider fails); NFR-08 by the
  lenient reading of "no other module changed"; NFR-11 if "the system" is the API and its database. The ratings
  above take Table 15's words.
- Carried out by AI coding agents by `.scratch/nfr-verification/spec.md`; the wiki was not changed.

## Unchecked, and who can check it

| What | Why | How |
|---|---|---|
| First-use test, two people (NFR-05) | needs people | `runs/N04-usability-browsers-logs_420c0d8_2026-12-20/first-use-sheet.md` |
| Clean host with a GPU (NFR-09) | the host's NVIDIA libraries were replaced by an upgrade; a reboot is needed | after the reboot, `wikiverify` stopped: `bash evaluation/verification/n05/clean-host-container.sh gpu` |

## Defects found (the wiki was not fixed)

1. Retrieval at the test volume takes 2–7 s, spent in the database's searches (N02).
2. Ten questions at once: the reranker cannot be reached (N02).
3. A database restart while an answer arrives loses the question record; an API restart before the first words
   breaks the stream with no error event and no record; a database fault is shown and logged as a provider error (N03).
4. A killed worker's job waits 10 minutes before it is taken again (N03).
5. Uploading takes five interactions: only inside the editor (N04).
6. WCAG: text contrast `--color-fg-subtle` 2.56:1, field borders 1.48:1, icon buttons named by the icon's ligature,
   a single-key shortcut that cannot be turned off, the sidebar and the chat with an answer at 320 px (N04).
7. `/health` returns a constant; `/api/health/` redirects to the internal name `api-for-proxy:8000` (N04).
8. The export leaves out sessions; the API log keeps the e-mail beside the account id (N05).
9. Installation: `guides/` not in the repository and written for the older build; first `make models` fails;
   shipped memory limits kill reranking and checking; no addresses for reranking and checking and no way to correct
   providers after the first start; placeholder limits end every question "not found" (N05).
10. A new provider kind needs an entry in `providers.py`, and `serving.py` and the administration page know the
    kinds (N06).
