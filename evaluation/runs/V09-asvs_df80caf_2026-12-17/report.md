# V09 The ASVS 5.0.0 checklist

Commit df80caf, 17 December 2026. Every agent Opus 5.5 at medium effort, read only; no installation. Source: the official release file `evaluation/verification/asvs/asvs-5.0.0.flat.json` (SHA-256 in `build_worklist.py`); worklist of 89 by `build_worklist.py`; one agent per section (43) after one map agent per run, in two runs: 33 sections (60 requirements) while ticket 08 waited, then the 10 sections of V3, V6 and V7 (29) once its verdicts existed; assembled by `assemble.py`, which turned no rating into unchecked. No retry was needed.

## Criteria

| # | Criterion (Table 15, verbatim clause) | SR | Hard | Result | Evidence |
|---|---|---|---|---|---|
| C1 | Each requirement reported as fully met, partially met or not met | – | no | met | `evaluation/verification/asvs/asvs-checklist.md` |
| C2 | the only Level 2 requirements not met or met only in part are those listed in Section 2.12 | – | no | not met | head of the checklist |

## The checklist's head

89 requirements: 42 fully met, 38 partially met, 7 not met, 2 not applicable, 0 unchecked.

Level 2 below fully met and not named in Section 2.12: V2.4.1, V5.2.3, V13.4.2, V14.1.2, V14.2.4, V15.2.2, V16.2.1, V16.2.2, V16.2.3, V16.2.4, V16.2.5, V16.3.2, V16.3.3, V16.3.4, V16.4.2.
Level 1 below fully met: V1.2.2, V1.2.3, V1.3.2, V1.5.1, V2.1.1, V3.4.2, V3.5.3, V4.1.1, V6.1.1, V6.2.4, V6.2.6, V6.2.7, V6.2.8, V6.4.2, V7.2.4, V11.4.1, V12.2.2, V13.4.1, V14.2.1, V14.3.1, V15.1.1, V15.2.1.

## Per chapter

| Chapter | fully met | partially met | not met | not applicable | unchecked |
|---|---|---|---|---|---|
| V1 Encoding and Sanitization | 3 | 4 | 0 | 1 | 0 |
| V2 Validation and Business Logic | 3 | 2 | 0 | 0 | 0 |
| V3 Web Frontend Security | 6 | 2 | 0 | 0 | 0 |
| V4 API and Web Service | 0 | 1 | 0 | 1 | 0 |
| V5 File Handling | 4 | 1 | 1 | 0 | 0 |
| V6 Authentication | 7 | 8 | 0 | 0 | 0 |
| V7 Session Management | 5 | 1 | 0 | 0 | 0 |
| V8 Authorization | 5 | 0 | 0 | 0 | 0 |
| V11 Cryptography | 2 | 1 | 0 | 0 | 0 |
| V12 Secure Communication | 3 | 0 | 3 | 0 | 0 |
| V13 Configuration | 0 | 4 | 0 | 0 | 0 |
| V14 Data Protection | 0 | 4 | 0 | 0 | 0 |
| V15 Secure Coding and Architecture | 2 | 2 | 1 | 0 | 0 |
| V16 Security Logging and Error Handling | 2 | 8 | 2 | 0 | 0 |

## Decisions

- Level 2 requirements in the worklist: those the thesis cites by id or by section (28); a section cited as a whole brings all its Level 2 requirements.
- `not applicable` is reported apart and does not count against C1.
- The ratings are each agent's reading of the code, the tests and the measured criteria of V02–V08; evidence was checked to exist, not re-judged.

## Changes to the wiki / to the harness

None to the wiki. The loop's files: `evaluation/verification/asvs/`.

## Commands

`python3 -I build_worklist.py …`; the workflow `workflow.js` twice (runs wf_b4595880-147, wf_431949cf-d27); `python3 -I assemble.py worklist.json results/ ../../.. > asvs-checklist.md`.
