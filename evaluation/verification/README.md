# Verification of the security requirements (16–17 December 2026)

Every security procedure of thesis Table 15 that had not been carried out, run on one computer, and one rating per
security requirement.

- **`summary.md`**: the rating of SR-01 … SR-16 and of the ASVS checklist, every criterion not met or unchecked,
  every defect found, the criteria with two readings, and the places of the thesis text three decisions touch.
- `asvs/asvs-checklist.md`: OWASP ASVS 5.0.0, 89 requirements, each rated with its evidence; `asvs/` holds the
  official release file, the script that builds the worklist and the loop.
- `plan/`: the plan (`spec.md`), the ten tickets and the scope of the fixes.
- `environment.md`: how the verification's installation is built.
- `../runs/V01…V09-*/report.md` with `verdict.toml`: the report of each ticket.

This branch holds the conclusions: the reports, the verdicts and the changes to the evaluation harness. The raw
evidence the reports name (logs, captures, scanner outputs) stayed on the computer the verification ran on.
