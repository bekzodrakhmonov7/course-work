# 10: The summary: one rating per security requirement

**Status:** ready-for-agent
**Blocked by:** 02–09
**Installation:** none

## Procedure

1. Read every `verdict.toml` and `report.md` of V02–V09. A report that is missing, or a criterion of the spec's
   table "Which criteria belong to which requirement" that no report decides, counts as `unchecked`.
2. Check each report against the spec: every Table 15 clause of its ticket has a row; every `met` has evidence
   that exists and shows it (open the file); a hard criterion is marked hard. A row that does not hold is
   corrected to `unchecked` in the summary, with the reason; the reports themselves are not edited.
3. Apply the spec's rating rule per requirement over all tickets. No judgement beyond the rule.
4. Write `evaluation/verification/summary.md`:
   - **the table**: SR-01 … SR-16 | rating before (Table 9 in `criteria.md`) | **rating now** | hard criteria and
     their results | criteria met / not met / unchecked | the reason in one sentence | reports. SR-03 and SR-04:
     "fully met, verified before this verification (thesis Section 4.4), not run again". Then the ASVS row;
   - every `not met` and `unchecked` criterion with its ticket, its evidence and what would close it;
   - every finding (defect of the wiki), ordered by severity, with the report that shows it;
   - every difference between Table 15 and the repository's later decisions, with both results;
   - every change made to the wiki (`fix(wiki):` commits) and to the harness;
   - commit, tag, dates, models, total duration.
5. Start the author's installation again as ticket 01 found it (`evaluation/verification/author-installation.txt`)
   after stopping project `wikiverify` (stop only; its volumes stay for inspection).
6. Commit on `verification`. No merge, no push.

## Done when

- [ ] `summary.md` has exactly one of fully met / partially met / not met for each of SR-01 … SR-16
- [ ] every rating follows from the verdict files by the rule, and the table says from which
- [ ] the author's installation runs again
