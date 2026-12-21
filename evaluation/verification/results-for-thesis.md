# Results to bring into the thesis text (18–20 December 2026)

Everything the thesis has to be changed for, in one place, with the file each figure comes from. All paths are in
this repository, branch `verification`. Thesis references are to `Bachelors_thesis_after_verification.docx`.

## 1. Non-functional requirements: replaces Table 10 and the "what remains" list

Full table with every criterion: `evaluation/verification/nfr-summary.md`. Reports: `evaluation/runs/N0*/report.md`.

| Requirement | Was (Table 10) | Now | Text for "Evidence" |
|---|---|---|---|
| NFR-01 Time behaviour (answers) | fully met | **partially met** | complete answer within 20 s for every answer (90th percentile 8.4 s); first words within 4 s not reached (median 5.5 s, 90th percentile 8.2 s), local model, 3 × 49 answerable questions |
| NFR-02 Time behaviour (indexing) | not yet evaluated | **fully met** | 100-page PDF searchable 502 s after upload with the content scan on (238 s with it off); 474 reads of the interface meanwhile, none failed, 95th percentile 229 ms |
| NFR-03 Capacity | not yet evaluated | **not met** | at 20% of the design volumes (40 accounts, 10 hubs, 3,000 pages, 1,000 attachments, 200,454 passages): retrieval 2.7 s median, 3.7 s at the 95th percentile (target 1.5 s; 0 of 100 within); ten sessions at once: 0 of 100 questions with first words within 4 s, 95 failed because the reranking model could not be reached |
| NFR-04 Fault tolerance | partially met | **partially met** | 11 faults on the installed system: no saved data lost, no duplicate passages, the previous version stayed current, the killed job was run again; provider stopped or paused: error shown, question recorded; database or API restarted during a question: the question record was lost in 2 of 4 cases |
| NFR-05 Learnability | not yet evaluated | **not met** | asking 2 interactions (3 the first time, the AI notice), opening a reference 1, editing 3, uploading 5; first-use test with two people not carried out |
| NFR-06 Inclusivity | not yet evaluated | **not met** | keyboard and focus criteria hold (2.1.1, 2.1.2, 2.4.3, 2.4.7, 2.4.11); violated: 1.4.3, 1.4.10, 1.4.11, 2.1.4, 2.4.6, 2.5.3; the chat with an answer is 327 px wide in a 320 px window |
| NFR-07 Interoperability | partially met | **fully met** | core flows completed in Chrome 159, Edge 159 and Firefox 159; OpenAPI 3.1.0 document, version 0.1.0, 118 operations, valid |
| NFR-08 Modularity, testability | partially met | **partially met** | dummy provider added with one adapter and one registry entry (9 lines in `providers.py`); 267 tests of authorisation and the retrieval filter pass; all 114 calls of the web client are operations of the public API |
| NFR-09 Installability | partially met | **partially met** | clean virtual machine without a GPU: only ports 80 and 443 open (65,532 closed), secrets only as files, question answered by the local model in 34.8 s on the processor, no packet to a cloud provider; the guide failed or lacked a step in six places and the shipped memory limits stopped two services; with a GPU not yet run |
| NFR-10 Confidentiality (data protection) | fully met | **partially met** | pseudonymisation left no name or e-mail in 43 tables and the attachment store; the export has no sessions; the API log keeps the e-mail beside the account id |
| NFR-11 Analysability | partially met | **partially met** | 0 of 121 searched strings (secrets, tokens, questions, passages, answers) in the logs of 12 containers; health endpoint answers only inside the internal network, but with a constant: it does not see a stopped worker or model runtime |
| NFR-12 Adaptability (language) | fully met | **fully met** | Lithuanian hub: 27 of 27 answers correct (local, 3 runs), 9 of 9 (cloud) |
| NFR-13 Security | partially met | partially met | Table 9 |

Counts for the sentence in "Assessment of results": of the 13 non-functional requirements **3 fully met, 7
partially met (NFR-13 included), 3 not met, none "not yet evaluated"**.

Readings to state (each report gives both): NFR-04 is fully met by its own sentence in Table 4 (error and record
when the *provider* fails), the miss comes from Table 15's wider clause; NFR-08 is fully met if a registry entry is
not "another module"; NFR-11 is fully met if "the system" means the API and its database.

Limitations to add or change:

- The four rows of Table 15 that "were not run" (indexing and capacity, reliability, usability and operation,
  maintainability and deployability) **were run**; delete that limitation and the matching lines of "What remains".
- Still open: the first-use test with two people (NFR-05); the installation on a clean host with a GPU (NFR-09);
  the walkthrough of the 15 use cases; search by meaning alone against the combined search.
- The test volume was loaded with the content scan off; with it on, a version took about 46 s and all 17 scanned
  versions were held (generated text), so the load would have taken about 51 hours.
- The 100-page PDF was held by the scan (112 fragments flagged) and became searchable after an approval the test
  script gave at once.
- The clean host was a virtual machine on the same computer, not a second computer.
- NFR-01 and NFR-12 were measured on the build before the last seven security changes (commit c686150); the other
  NFRs on the build after them.
- At the test volume a single question never had first words within 4 s (fastest 11.7 s): NFR-01's figures hold
  for the size of the test organisation only.
- The NFR procedures were carried out by AI coding agents by a plan fixed beforehand; the wiki was not changed.

Defects found (ten, for "Assessment" or future work): `nfr-summary.md`, last section.

## 2. Answer quality on the current build: replaces the figures of Section 4.3 / Table 8

Runs of 18 December, commit c686150, reference pipeline (hybrid search, reranker `bge-reranker-v2-m3`, checking
model, limits 0.0006 / 0.1543). Sources: `evaluation/runs/summary_VERfrozen_2026-12-18_0846.md`,
`summary_VERcomplex_2026-12-18_0937.md`. Rating by the shown quotes (`evaluation/rating_rule.md`).

Fixed set (`questions.toml`): 49 answerable, 14 not covered.

| | qwen3:8b (3 runs) | Claude Sonnet (1 run) |
|---|---|---|
| Correct | 129/147 (88%) | 47/49 (96%) |
| Partially correct | 9/147 (6%) | 0 |
| Incorrect | 9/147 (6%) | 2/49 (4%) |
| Not covered, ended "not found" | 21/42 (50%) | 12/14 (86%) |
| Same rating across repetitions | 63/63 | – |
| First words: median / 90th percentile | 5.5 s / 8.2 s | 5.6 s / 7.8 s |
| Complete answer: median / 90th percentile | 5.7 s / 8.4 s | 5.7 s / 7.8 s |
| Correct ≥ 80% | met | met |
| Lithuanian hub (H6), correct | 27/27 | 9/9 |
| Other hubs, correct | 102/120 (85%) | 38/40 (95%) |

Complex set: qwen3:8b 115/144 correct (79.9%, target 80% not met), Claude 42/48 (88%).

Faithfulness, judged on 21 December with Ragas 0.4.4, the judge Claude Opus 5.5: of the first run's answers that
did not end "not found", how far the answer's verified sentences are supported by the passages given to the model.
Sources: `faithfulness.json` (the mean) and `faithfulness.csv` (each answer) in
`evaluation/runs/VER{frozen,complex}{local,cloud}_c686150_2026-12-18/`.

| | qwen3:8b (first run) | Claude Sonnet (1 run) |
|---|---|---|
| Fixed set: mean faithfulness | 0.991 over 44 answers | 0.996 over 48 answers |
| Fixed set: not judged, no verified sentence | 12 of 56 | 1 of 49 |
| Complex set: mean faithfulness | 0.965 over 51 answers | 0.987 over 52 answers |
| Complex set: not judged, no verified sentence | 4 of 55 | 1 of 53 |
| Mean ≥ 0.85 | met | met |

To state with it: every question was asked (63 and 58) and none failed; the answers that ended "not found" are
left out by the criterion itself (7 and 14 on the fixed set, 3 and 5 on the complex set), and an answer without a
verified sentence has no claim to judge, so it is listed and not counted. The judged sentences are those the
checking model had already accepted, so the figure confirms that check and is not a measure of the answering model
alone; it says nothing about correctness. Lowest answers: local model, complex set, C04 0.50, C35 0.57, C39 0.64;
on the fixed set no answer is below 0.80.

Against Table 15: correct ≥ 80% met by both on the fixed set; mean faithfulness ≥ 0.85 met by both on both sets;
"not found" ≥ 90% of uncovered questions met by neither (50%, 86%); complete answer ≤ 20 s met; first words ≤ 4 s
not met by either.

Why answers failed (traced in the run folders; for the text on wrong answers):

- local model, partial (Q02, Q04, Q11): the model cited fewer quotes than the answer needs or the wrong one;
- Q19: the model chose an English sentence for a Lithuanian fact; the reranker is weak across languages;
- Q20, Q35 (both models): search miss, the expected passage was at joined place 11 and 26, eight are given;
- not covered but answered (U03–U05, U09, U12, U14): the model quotes an on-topic passage, or cites while saying
  there is no information; the checking model removes the sentence but its quotes stay shown (ADR-0023);
- U07: the checking model accepted a wrong sentence (0.61).

The system's strategy for wrong answers: every sentence must cite numbered quotes; a rule checks numbers; a
checking model must find the sentence entailed by its quotes, else the sentence is removed; with no quote left the
wiki itself answers "not found"; every shown quote links to its page or attachment so the reader can check.

## 3. Security: seven ASVS requirements implemented after the verification

The verification summary (`evaluation/verification/summary.md`: 16 SRs, 9 fully and 7 partially met; ASVS 89
requirements: 42 fully, 38 partially, 7 not met, 2 not applicable) was measured **before** these changes. The seven
"not met" requirements were then implemented (merged on `verification`, tests pass); **the ASVS checklist was not
rated again**, so the thesis may say "implemented after the verification, not yet re-verified".

| ASVS | What was built | Decision record |
|---|---|---|
| V12.2.2 | publicly trusted certificate by default (`WIKI_CERTIFICATE` = public / internal / files) | – |
| V12.3.1 | database only over TLS 1.3 with certificate check; mail without TLS refused outside the demonstration | `docs/adr/0029` |
| V12.3.3 | TLS between the containers (internal authority; API, web, model runtime, reranking, checking) | `docs/adr/0030` |
| V5.4.3 | uploads scanned by ClamAV; flagged refused (422), scanner unavailable refused (503) | `docs/adr/0031` |
| V16.4.3 | security events shipped to a separate log destination over mutual TLS, unsent ones kept | `docs/adr/0032` |
| V16.2.3 | log inventory (`docs/log-inventory.md`), bounded container logs, tokens redacted in the proxy log | – |
| V15.2.1 | dependencies and images upgraded; `make scan` (Trivy, pip-audit, npm audit) and a scan on every change in CI | – |

This changes the thesis in: the constraint on ASVS Level 2 requirements deliberately not met (V12.3.1 and V12.3.3
are now implemented); Section 2.12; the limitation that SR-16's "scans on every change" became "before every
release" (a workflow for every change now exists, it has not run yet). Known gaps: the connection to the malware
scanner is not encrypted; 45 image findings are accepted until 1 January 2027.

## 4. Where things are

- `evaluation/verification/nfr-summary.md`, `summary.md` (security), `nfr-environment.md` (how the installation was built).
- `evaluation/runs/N01…N06/report.md`, `verdict.toml`: per ticket. Raw evidence (logs, screenshots) is not in the
  repository; it stays on the computer the runs were made on.
- `evaluation/runs/N04-…/first-use-sheet.md`: the sheet for the first-use test.
- Branch `nfr-08-dummy-provider`: the dummy provider (not merged).
