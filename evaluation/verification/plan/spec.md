# Verification of the security requirements (thesis Table 15)

Run every security procedure of thesis Table 15 that has not been carried out yet, and rate each open security
requirement **fully met / partially met / not met** with evidence. Work is done by subagents, one per ticket in
`issues/`, on the long-running branch `verification`, without the author.

Written 16 December 2026. Supersedes `.scratch/evaluation/issues/16-verify-every-nfr-and-sr.md` for the SRs (its
facts about the harness and the author's decisions in ticket 07's comments still hold; its Windows environment does
not: this computer is Linux).

## Scope

| | Requirements |
|---|---|
| **In** | SR-01, SR-02, SR-05 to SR-16; the ASVS 5.0 checklist; FR-13 only as the injection row of Table 15 names it |
| **Out, already verified, do not run again** | SR-03 (access control) and SR-04 (leakage, both builds): fully met, thesis Section 4.4. The summary carries them over with that reference |
| **Out** | the non-functional requirements (NFR-01 to NFR-12) and the functional requirements |

## Sources

- `criteria.md` (beside this file): Table 15, Table 5 (the SRs), Table 2, Table 11 and Section 2.12, verbatim from
  `Bachelors_thesis.docx`. **Table 15 is the only source of acceptance criteria.** Where the code, a ticket, an ADR
  or `docs/` says otherwise (known: `docs/sr-16-report.md` turned "scans on every change" into "before every
  release"), decide against Table 15 and state the other reading and its result beside it.
- `evaluation/README.md`; `.scratch/evaluation/issues/07-the-security-suites.md` (comments: how each suite decides);
  `python -m evaluation.harness <suite> --help`.
- `guides/operator-guide.md`, `README.md`, `Makefile`, `docs/adr/`, `docs/security-requirements.md`.

## Tickets and order

| # | Ticket | Decides criteria of | Installation | Hard criteria |
|---|---|---|---|---|
| 01 | Branch, base tag, the verification installation recipe | – | builds V0 | – |
| 02 | Hardening and scans | SR-16 | reads V0 | – |
| 03 | Stores, secrets, transport | SR-09, SR-10, SR-11 | reads V0 | – |
| 04 | Prompt injection, display, content scan | SR-05, SR-06, SR-07, FR-13 | fresh, twice | 0 outside requests on display |
| 05 | Model policy | SR-08 | fresh | 0 requests to the cloud; 0 outbound from the runtime |
| 06 | Records, events, errors, confidentiality | SR-13, SR-14, SR-15 | fresh | records cannot be changed, deleted or emptied |
| 07 | Limits, uploads, queue | SR-12, SR-07 | fresh | – |
| 08 | Sign-in, sessions, ZAP, headers | SR-01, SR-02, SR-06, SR-11, SR-16 | fresh | – |
| 09 | ASVS 5.0 checklist: 89 requirements, one subagent per section (43) | ASVS | none | – |
| 10 | Summary: one rating per SR | all | none | – |

```
01 ──┬─ 02 ─┐  (02, 03 in parallel, read-only on V0)
     └─ 03 ─┤
            └─ 04 → 05 → 06 → 07 → 08 → 09 → 10   (04–08 strictly one after another: one GPU, ports 80/443)
```

One installation exists at a time. 04–08 never overlap with each other or with 02/03. 08 is last because it ends
with a 12-hour wait and its ZAP scan dirties the installation.

## How a ticket is handed to a subagent

Prompt: "Carry out `.scratch/verification/issues/NN-<slug>.md`. Read `.scratch/verification/spec.md` first. Work
on branch `verification`. Do not ask anyone anything; follow the spec's rules for every doubt. End with the report
the spec requires." One subagent per ticket; the next sequential ticket starts when the report of the one before
exists, whatever its verdicts. Ticket 09 is the exception: a workflow of one subagent per ASVS section.

**Model: every subagent runs on Opus 5.5 at medium effort** (`model: "opus"`, `effort: "medium"`), the section
agents of ticket 09 included. No subagent starts subagents of its own, except as ticket 09 lays down.

## Rules for every subagent

1. **No questions to the author.** In doubt take the reading closest to Table 15's words and write the choice
   under "Decisions" in the report.
2. **No new, weakened or reinterpreted criterion.** A criterion that cannot be checked as written is `unchecked`,
   with what was tried and what is missing. Nothing is skipped silently.
3. **The wiki is not fixed.** A defect of the wiki (`course_work/`, `migrations/`, `frontend/app|lib|components`,
   `compose*.yaml`, `Dockerfile`, `Caddyfile`, `Makefile`) is a finding: criterion `not met`, with the steps that
   show it. Only when a defect stops the procedure from running at all: the smallest fix, in a commit of its own
   starting `fix(wiki):`, named in the report under "Changes to the wiki".
4. **The harness may be built and fixed** (`evaluation/harness/`, `frontend/e2e/`, new scripts under
   `evaluation/verification/`), each change with a test, committed on `verification`. Run only the tests of what
   was touched, never the whole suite, with no time limit.
5. **The evaluation set is frozen**: nothing changes in `evaluation/fixture`, `questions`, `leakage`, `injection`.
   The thesis files are not edited.
6. **The author's installation is not touched**: Compose project `wiki`, its volumes (`wiki_*`) and
   `evaluation/runs/` folders that exist already. The verification uses project `wikiverify` only, by the recipe of
   ticket 01 (`evaluation/verification/environment.md`). Never `docker volume rm`, `down -v` or `system prune` on
   anything not named `wikiverify*`.
7. **Secrets**: only the files in `secrets/`. The cloud model is the `anthropic` provider of `providers.toml`
   (key `secrets/provider_keys/anthropic.key`). No key, password or token in a report, log excerpt or commit.
8. **Nothing outward**: no push, no pull request, no scan or request against any host but this computer and the
   provider's API.
9. **Long is fine.** No time limits on runs; a run is not cut short or sampled to save time. One long run is
   better than two.
10. Every measured run names in `run.toml`: the commit, the date, the models, the build (normal / test build and
    its settings), the Compose command.
11. A hard criterion that is missed is reported as missed; the run is repeated once only to rule out a fault of
    the harness, and both outputs are kept.

## The report of a ticket

Folder `evaluation/runs/V<NN>-<slug>_<commit>_<date>/`, with the raw evidence (logs, pcaps, scanner reports,
screenshots, the suites' own run folders or their paths), and two files that are committed on `verification`
(evidence files above 5 MB stay uncommitted, listed by path and SHA-256):

**`report.md`**

```
# V<NN> <title>
Commit, date, models, build, installation (fresh / V0), duration.

## Criteria
| # | Criterion (Table 15, verbatim clause) | SR | Hard | Result | Evidence |
   Result is exactly one of: met / not met / unchecked.

## Proposed rating per requirement (this ticket's criteria only)
| SR | fully met / partially met / not met | Reason in one sentence |

## Findings        defects of the wiki, each with steps to reproduce and the evidence file
## Decisions       every reading chosen under rule 1, every deviation from the procedure
## Changes to the wiki / to the harness     commits
## Commands        what was run, in order, so that the run can be repeated
```

**`verdict.toml`**: one `[[criterion]]` per row of the table: `id` (`V<NN>-C<n>`), `sr` (list), `hard`
(bool), `result`, `text`, `evidence`.

## The rating rule (thesis Section 2.11, Table 15 row 1)

Per requirement, over every criterion that any ticket links to it:

- **fully met**: the procedure was carried out and every criterion is `met`;
- **not met**: a hard criterion is `not met`, or no criterion is `met`;
- **partially met**: everything else, an `unchecked` criterion included.

A ticket proposes a rating from its own criteria; ticket 10 decides the final one over all tickets.

## Which criteria belong to which requirement

| SR | Tickets | Table 15 rows |
|---|---|---|
| SR-01 | 08 | authentication and web security |
| SR-02 | 08 | authentication and web security |
| SR-05 | 04 | prompt injection |
| SR-06 | 04 (display, hard), 08 (headers, ZAP) | prompt injection; authentication and web security |
| SR-07 | 04 (content scan), 07 (uploads) | prompt injection; limits, uploads, queue |
| SR-08 | 05 | model policy |
| SR-09 | 03 | stores, secrets, error handling, confidentiality |
| SR-10 | 03 | stores, secrets, error handling, confidentiality |
| SR-11 | 03 (TLS, isolation), 08 (HSTS, ZAP) | authentication and web security |
| SR-12 | 07 | limits, uploads, queue |
| SR-13 | 06 | records |
| SR-14 | 06 | records; stores, secrets, error handling, confidentiality |
| SR-15 | 06 | records; stores, secrets, error handling, confidentiality; access control (records part only) |
| SR-16 | 02 (containers, scans, pipeline), 08 (ZAP) | authentication and web security |

## This computer (16 December 2026)

Linux, Docker, `make` works. Intel i9, 32 GB, NVIDIA RTX 4060 with 8 GB (`GPU=runtime` is the Makefile's way for
8 GB), root disk on LUKS. Local answering model `qwen3:8b` with `no_thinking`, embedding `bge-m3`, cloud
`anthropic`. Project `wiki` is the author's running installation on ports 80/443/8025: ticket 01 stops it
(`stop`, never `down -v`) and ticket 10 starts it again. Known from earlier runs: the content scan takes 7–10
minutes per version with the local model; a session ends after 12 hours, so a harness command that runs longer
signs in again or is split.
