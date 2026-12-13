# Rating rule for answer correctness: the automatic rule

**Replaces** draft v1 of 25 November 2026 (rating by hand against key elements, sheets A, M and B, a second rater).
Since the deterministic answers an answer reaches the asker as the documentation's own sentences: every verified
sentence is followed by its quotes word for word, and "not found" is decided by the wiki. What the wiki controls is
which sentences of the documentation it shows, so that is what is rated. The answering model's own wording is not
rated: the wiki cannot steer what the model writes, only which sentences it shows.
**Based on:** Section 2.11 – correctness rated "correct, partially correct or incorrect against the reference". Table 12
– "correct" for ≥ 80% of the answerable questions, for the local model, with the cloud models reported beside it.
Table 9, risk 5 – the reference is fixed before the run and the rating does not depend on who reads the answer.

## 1. The reference: expected quotes

Every answerable question of `questions/questions.toml` lists 1 to 3 **key elements** (the facts a new employee needs
from the answer) and, parallel to them, its **expected quotes**: for each key element, the sentences of the current
version of the question's source that state it, cut exactly as the wiki cuts passages into sentences. Any one of an
element's expected quotes covers it.

- They are proposed by `expected-quotes` from the passages the wiki stored, never guessed: an element whose evidence is
  found in no sentence, only across two sentences, or in several list items is marked `needs_attention` and settled by
  the author by hand.
- The author approves them and commits them before any run. `expected-quotes --check` refuses a key element that has
  no expected quote, or none of whose expected quotes is a sentence of the current version of a page or attachment the
  question names, and notes an expected quote that is none beside one that is; the quotes suite refuses a question
  file with an unresolved `needs_attention`.
- An error found later in an expected quote is corrected in a new commit and the stored runs are rated again (the suite
  reads only the run folder and the question file); the question is listed in 4.3.

## 2. The rule (the whole rule; applied by the `quotes` suite, no person reads the answer)

A **shown quote** is a quote the asker sees under the answer: under a verified sentence, or under the note of a removed
sentence (a removed sentence's quote is shown, so it counts). A shown quote **matches** an expected quote when both are
equal once their spaces are normalised. A key element is **covered** when one of its expected quotes is a shown quote.

| Answerable question | When |
|---|---|
| **Correct** | every key element is covered |
| **Partially correct** | some, not all, key elements are covered |
| **Incorrect** | no key element is covered; or the answer ended "not found", failed or was stopped |

Extra shown quotes never lower the rating; they are counted as **noise** (shown quotes that are not expected).
An older value cannot be shown as a quote, as only the current version is indexed and quotes are verbatim, so there is
no "wrong element" mark.

A **question the documentation does not cover** is **right** only if it ended "not found", by either path – the
**relevance limit** (the best sentence scored below it, the answering model was not asked) or **no quote shown** (the
model was asked and showed none). An answer with quotes is **wrong** and listed with its quotes.

What is rated is the **first repetition** of each model (Table 12). The other repetitions give the agreement between
repetitions (same outcome, same set of shown quotes, same rating) and the times. A run holding an answer replayed from
answer memory is refused: `ask` empties answer memory before every repetition.

## 3. What is reported beside the rating (the `summary` command)

Per model, and for the Lithuanian hub H6 apart: the shares of correct, partially correct and incorrect answerable
questions; where an uncovered key element was lost – not in the passages found, not among the sentences given (the
reranking model, rebuilt by `sentences-given`), or given but not shown (the answering model); the uncovered questions
ended "not found" and by which path; the mean noise; the removed sentences by reason (`number`, `checking`,
`unchecked`); the agreement between repetitions; the median and 90th-percentile first-words and total times; and
whether correct reaches 80% of the answerable questions.

## 4. Optional: a manual check of the rule on a sample

Manual rating is not a result. If the automatic results call for it, the author (and, possibly, a second rater) may
rate a sample of answers by hand to validate the rule: `sheets` still writes the rating sheets of a sample with their
key file, and `rating` still computes the share of identical ratings, Cohen's kappa (Cohen, 1960) and the 3 × 3 table
of two raters' ratings. Kappa can be low when most ratings fall into one category even if the raters mostly agree
(Feinstein & Cicchetti, 1990). A disagreement between a manual and an automatic rating is listed, and the automatic
rating stands; if the rule proves inadequate (for example in what counts as covering an element), it is revised after
the first runs and every run is rated again. The faithfulness judge (`faithfulness`, Ragas with Claude Opus 5.5) is
likewise kept as a command for a second opinion and is not run by default.

### References
- Cohen, J. (1960). A coefficient of agreement for nominal scales. *Educational and Psychological Measurement, 20*(1), 37–46. https://doi.org/10.1177/001316446002000104
- Feinstein, A. R., & Cicchetti, D. V. (1990). High agreement but low kappa: I. The problems of two paradoxes. *Journal of Clinical Epidemiology, 43*(6), 543–549. https://doi.org/10.1016/0895-4356(90)90158-L
