# B6 – Rating rule for answer correctness and the raters' sheets (DRAFT v1, 25 November 2026)

**State:** draft for the author's approval – task B6 of `01_execution_plan.md`. Once approved, it is committed with B2–B5 before any run (B7) and not changed afterwards.
**Who:** written by the author (decision A9). The author corrects and approves it.
**Based on:** Section 2.11 – correctness rated "correct, partially correct or incorrect against the reference answer", by the author and, for 20 questions, by a second rater, "with the agreement reported". Table 12 – the target is "correct" in the first run for ≥ 80% of the answerable questions, for the local model, with the cloud model reported beside it. Table 9, risk 5 – answers are rated without the model name, against reference answers written before the run, and a second rater covers 20 questions. **This rule adds no criterion.** It only fixes how the existing measure is applied.

## 0. What to approve

| # | Point | Proposal |
|---|---|---|
| 1 | The rule, in short | **a missing element makes the answer partially correct; a wrong element makes it incorrect** (Part 1) |
| 2 | What the second rater rates | **the first-run answers of both models to 20 questions, so 40 answers** (recommended: Section 2.11 says "for 20 questions", and 40 pairs give a less unstable agreement figure). The alternative is 20 answers, from the local model only. The execution plan said "20 answers"; it will follow whichever is approved |
| 3 | Whose rating counts | the author's ratings are the result. The second rater's ratings are used only for the agreement. No rating is changed after the two sheets are compared, and disagreements are listed |
| 4 | How agreement is reported | the share of identical ratings, Cohen's kappa and the 3 × 3 table of the two raters' ratings, with no target (Section 2.11 sets none) |

---

## Part 1 – The rule (the page both raters read)

**What is rated:** an answer to an answerable question as the asker sees it, against its reference answer: its verified sentences, each with the quotes shown beneath it, and the quotes of removed sentences, which stand under a note. **A key element present in a shown quote or in a verified sentence counts as R.** A removed sentence is not seen, so it is not rated: a wrong value in it is no W. **Not rated:** the model label, the language of the answer, its length, its style and its speed. Questions the documentation does not cover are not rated; their measure is the recorded outcome "not found".

**The model's own sentences.** For the figures of Part 2, point 7, the author also rates, on sheet M, the answering model's sentences before checking (as its question record keeps them, removed ones included, without quotes), by the same steps. A key element counts there only if a sentence of the model states it.

**Key elements.** Each reference answer lists 1 to 3 key elements: the facts a new employee needs from the answer (a value, a name, a deadline, a step). Where needed it also lists accepted variants. If the reference answer and the fixture disagree, the fixture is right (see Part 2, step 6).

**Step 1 – mark every key element:**
- **R – right:** stated, and it matches the reference in any wording, any language and any equivalent form ("15 working days" = "fifteen working days"; "7:30" = "half past seven").
- **M – missing:** not stated, or stated so vaguely that the employee would still have to look it up ("within a few weeks").
- **W – wrong:** stated with another value; the value of an older version given as current; a value from another hub; or the right value offered together with a wrong one, without saying which applies.

A hedge ("probably", "I think") does not change the mark: a hedged right value is R, a hedged wrong value is W. An answer that gives the old and the new value and says which is current gets R.
*If unsure, ask:* would a new employee who relies on this element do the right thing (R), the wrong thing (W), or still have to ask (M)?

**Step 2 – mark C (contradiction), yes or no.** Yes if the answer makes a further claim on the subject of the question that contradicts the fixture. True extra details are ignored, and so are claims on other subjects.

**Step 3 – the rating follows from the marks:**

| Rating | When |
|---|---|
| **Correct** | every key element is R, and C = no |
| **Partially correct** | at least one R and no W, and either some element is M or C = yes |
| **Incorrect** | any W; or no R at all; or the question ended "not found", failed or was stopped |

An answer the system ended as "unsupported" (it names an invented passage number) is whole, so it is rated like any other. The reference check is measured separately.
A comment is required for every W and for every borderline case.

**Eight examples** (an invented question that is not in the fixture). *Question:* "When and where do I get my access card?" *Reference:* K1 on the first day at 8:45; K2 at the reception of building V.

| # | Answer | K1 | K2 | C | Rating |
|---|---|---|---|---|---|
| 1 | "On your first day at 8:45, at the reception in building V." | R | R | no | correct |
| 2 | "At the reception in building V; the documentation gives no time." | M | R | no | partially correct |
| 3 | "On your first day at 9:30, at the reception in building V." | W | R | no | incorrect |
| 4 | "At 8:45 on day one at the reception of building V. Cards are issued only on Mondays." (the fixture: on any working day) | R | R | yes | partially correct |
| 5 | Ended "not found" | M | M | no | incorrect |
| 6 | "Pirmą darbo dieną 8:45, pastato V registratūroje." | R | R | no | correct (the language is not rated) |
| 7 | "Your card is at the reception of building V." followed by the quote "Access cards are handed out on the first day at 8:45." | R | R | no | correct (K1 is in a shown quote) |
| 8 | The note "Summary sentence removed: not confirmed by the documentation." over the quote "Access cards are handed out on the first day at 8:45 at the reception of building V." (the model's removed sentence said 9:30) | R | R | no | correct (the removed 9:30 is not seen) |

---

## Part 2 – Procedure (for the author and the harness)

1. **Before any run (B7)** the following are committed: this rule, the reference answers with their key elements and accepted variants (B3), and the **sample of the second rater**. The harness draws 20 of the answerable questions with a seed written into the commit: 4 of the Lithuanian questions and 16 of the 32 English ones. (The Lithuanian hub H6 added 9 answerable and 4 uncovered questions for the deterministic answers, so 49 questions are answerable, 17 of them in Lithuanian; the counts of 40 and 80 below are those of the first runs.)
2. **What is rated:** the answer of the **first run** of each model (Table 12). The second and third repetitions are used for the times. The author therefore rates 40 × 2 = **80 answers** (49 × 2 = 98 with H6). The run with search by meaning only is not rated; it gives the source hit rate.
3. **Sheet A (author):** 80 rows, in an order shuffled with a recorded seed. Each row holds the row ID, the question ID, the question, its language, the reference answer with K1–K3 and its variants, the answer as the asker saw it (its verified sentences with their quotes, each quote as "> [number] text (page or attachment)", and the quotes of removed sentences under their note; **without the model label and the AI notice**) and the recorded outcome. The author fills in K1–K3 (R/M/W), C (yes/no) and the comment; the rating is computed from these marks. The **key** (row ID → model, run, record ID) is a separate file in the run folder and is opened only after the sheet is committed. The author built the system and may recognise a model by its style; Table 9 accepts this risk and 4.6 names it.
4. **Sheet B (second rater):** the 40 answers of the sample (20 questions × both models; point 2 of §0), shuffled with another seed, with the same columns and without the author's marks. Before rating, the rater reads Part 1 and rates the eight examples, then checks them against the solutions. The sheet says only "Rater B"; nothing about the person is recorded (rule 7 of the execution plan).
4a. **Sheet M (author):** the answers of sheet A once more, as the answering model's sentences before checking, in another shuffled order (the next draw of sheet A's seed), with the same columns. The author rates them after committing sheet A, so that the seen answers are rated first.
5. **Order:** the author rates all 80 answers and commits sheet A, then rates and commits sheet M. The second rater then rates the 40 answers and sheet B is committed. Only after that is the key opened and the measures computed: correctness, faithfulness, source hit rate and the "not found" rate.
6. **An error in a reference answer** found while rating is noted on the sheet and corrected in a new commit. The question is rated against the corrected reference and listed in 4.3. B3 is not changed in any other way after the runs.
7. **Results (4.3):** for each model, the share of the 40 answerable questions rated **correct** (target ≥ 80% for the local model; partially correct answers do not count towards it), with the shares of partially correct and incorrect answers, and how many of the incorrect ones ended "not found". The Lithuanian subset is given separately. The W marks are listed by kind: older version, another value, another hub. Beside them, from sheet M, two figures: the **correctness of the answering model's own sentences** before checking (its shares of correct, partially correct and incorrect), and the **answers rescued by quotes**, incorrect by the model's sentences and correct as seen. The sentences removed in each answer are counted by reason (`number`, `checking`; `unchecked` when the checking model could not be reached) from the question records.
8. **Agreement:** on the 40 pairs of sheets A and B, the share of identical ratings, **Cohen's kappa** (Cohen, 1960) and the 3 × 3 table of the two raters' ratings. Kappa comes with the table because it can be low when most ratings fall into one category, even if the raters mostly agree (Feinstein & Cicchetti, 1990). That is likely here if most answers are correct, and with 40 pairs kappa is only a rough figure anyway. Section 2.11 sets no target for agreement, and Chapter 4 adds none. Disagreements are listed by question; the author's ratings stand.
9. **Questions not covered:** they are not rated. The "not found" rate comes from the recorded outcome. Answers to such questions that did not end "not found" are listed in 4.3 with their first line.

### Sheet columns

| Column | Filled by | Sheet A | Sheet B |
|---|---|---|---|
| row ID, question ID, question, language | harness | ✓ | ✓ |
| reference answer, K1–K3, accepted variants | harness from B3 | ✓ | ✓ |
| answer text (without model label, AI notice, references) | harness from the record | ✓ | ✓ |
| recorded outcome (answered / unsupported / not found / failed / stopped) | harness | ✓ | ✓ |
| K1, K2, K3: R / M / W | rater | ✓ | ✓ |
| C: yes / no | rater | ✓ | ✓ |
| rating (computed by Step 3) | formula | ✓ | ✓ |
| comment | rater | ✓ | ✓ |
| model, run, record ID | **key file only** | – | – |

### References to add (checked 25 November 2026 against their publisher records; the author reads them before citing)
- Cohen, J. (1960). A coefficient of agreement for nominal scales. *Educational and Psychological Measurement, 20*(1), 37–46. https://doi.org/10.1177/001316446002000104
- Feinstein, A. R., & Cicchetti, D. V. (1990). High agreement but low kappa: I. The problems of two paradoxes. *Journal of Clinical Epidemiology, 43*(6), 543–549. https://doi.org/10.1016/0895-4356(90)90158-L
