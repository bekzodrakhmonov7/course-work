# 09: The ASVS 5.0 checklist: one subagent per section

**Status:** ready-for-agent
**Blocked by:** the reports of 02–08 (their measured criteria are evidence)
**Installation:** none; read only
**Table 15 row:** ASVS 5.0 Level 1 (chapters V1–V8, V11–V16) and the adopted Level 2 requirements

Everything but the rating of a single requirement is done by script. Prepared in `.scratch/verification/asvs/`:

| File | What |
|---|---|
| `asvs-5.0.0.flat.json` | the official release file, from `OWASP/ASVS` tag `v5.0.0`, `5.0/docs_en/OWASP_Application_Security_Verification_Standard_5.0.0_en.flat.json`; SHA-256 `8201b20e…532311`, checked by the script |
| `build_worklist.py` | worklist = Level 1 of V1–V8 and V11–V16 (61) + Level 2 the thesis cites by id or by section (28) = **89**; marks the 8 gaps Section 2.12 accepts |
| `worklist.json` | its output, in the release's order |
| `workflow.js` | the loop: 1 map agent → 43 agents, one ASVS section each (1–9 requirements, each rated apart), fixed prompt and answer schema → 1 agent runs the assembly; every agent `model: opus`, `effort: medium` |
| `assemble.py` | reads `results/<id>.json`; evidence that does not exist (file, line, criterion id) or a missing result becomes `unchecked`; writes `asvs-checklist.md` and `verdict.toml` |

## Procedure (the orchestrating session, not a subagent of its own)

1. Copy the folder to `evaluation/verification/asvs/` on `verification`; run `build_worklist.py` again and check
   its output equals `worklist.json` (89 entries); commit.
2. Run the workflow with `scriptPath` = `evaluation/verification/asvs/workflow.js` and `args` = the content of
   `worklist.json` as a JSON array.
3. One retry, for the requirements `assemble.py` left `unchecked` only: run the workflow again with `args`
   reduced to those entries (the map agent overwrites nothing useful: skip it by resuming, or accept its rewrite);
   then assemble again. What is still `unchecked` stays so.
4. Write `evaluation/runs/V09-asvs_<commit>_<date>/report.md` (the counts per chapter and rating, the two lists
   at the head of the checklist, the retried ids) and copy `verdict.toml` there. Commit.

A section agent never runs the wiki, a test or a scanner, changes no file but its results, and leaves a requirement at
`unchecked` after about 15 tool calls.

## Criteria (verbatim clauses of Table 15; decided by `assemble.py`)

- each requirement reported as fully met, partially met or not met: `met` when no requirement is left `unchecked`
  (`not applicable` is reported apart, with the feature the wiki lacks)
- the only Level 2 requirements not met or met only in part are those listed in Section 2.12: `met` when no
  Level 2 requirement outside those 8 is below fully met. Level 1 requirements below fully met are listed in the
  checklist's head and in the summary as findings
