# B3 – the 50 evaluation questions (DRAFT, 25 November 2026)

**State:** accepted by the author on 25 November 2026 ("мне пофиг, давай дальше"); the Lithuanian questions were not proofread by him. `questions.toml` moves to `code/evaluation/questions.toml` and is committed with B2, B4–B6 before any run (B7).
**Who:** written by the author (decision A9); the author corrects and approves it; Appendix 1 of the thesis declares it.

## What is here

- `questions.toml` – 50 questions: 40 answerable (Q01–Q40) and 10 not covered (U01–U10); and, added for the deterministic answers, 13 of the Lithuanian hub H6: 9 answerable (Q41–Q49) and 4 not covered (U11–U14), 63 in all. Each answerable question has its hub, language, expected source (an item of the fixture), a reference answer, 1–3 key elements for the rating rule of B6, accepted variants, and the exact text of the source that shows each key element. Each question not covered says whether it is a near miss or an absent subject and why no item answers it.
- `check_questions.py` – checks the questions against the fixture and the targets of B1, Section 8.

## State of the check on 25 November 2026: 0 problems

| Target of B1 §8 | Result |
|---|---|
| answerable H1/H2/H3 = 14/13/13 | 14/13/13 |
| of them in Lithuanian 2/4/2 | 2/4/2 (H1 both on English content; H2 all four on Lithuanian content; H3 one on P3-10, one on English content) |
| not covered 3/4/3, in Lithuanian 0/1/1 | 3/4/3, 0/1/1 |
| 7 near misses, 3 absent subjects | 7 and 3 |
| at least 10 attachment sources, each format once | 11 (PDF 4, XLSX 3, DOCX 2, PPTX 1, Markdown 1) |
| at least 4 tables | 8 |
| at least 5 on items with superseded versions | 7 (P1-05, P1-06, P2-03, P2-08, P3-04, P3-05 with three versions, A3-02) – in each, the current value is not in any older version |
| at least 6 with two key elements | 21 |
| 2 English questions on Lithuanian content | 2 (Q19, Q20) |
| no question on P2-13, P1-16, H4 or H5 | none |
| every key element shown in the current version of its source | yes |
| no question like one of the 82 of the development set | none |

Questions not covered were also checked by searching all five hubs for their subject: none is answered by another hub, an old version or the deleted page. Neighbouring facts that may tempt a model are named in their `why`.

## Notes

- Question Q08 asks about the port of wellspring, not its owner squad: the owner is also named on the welcome page, and a question needs one expected source.
- While writing the questions an inconsistency in the fixture was found and fixed: a slide of A3-04 called a missing export of one utility a P2, while the priority table of P3-02 makes it a P1. The slide now follows the table. B2's checks were run again: 0 problems.
- The 20 questions of the second rater are not chosen here: the harness draws them with a seed committed at B7 (B6, Part 2, step 1).
- The Lithuanian questions Q13–Q18, Q39, Q40, U07 and U09 are machine-translated Lithuanian; please correct them.
