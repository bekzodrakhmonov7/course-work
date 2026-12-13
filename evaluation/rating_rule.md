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

Every answerable question of a question file lists its **key elements** (the facts a new employee needs from the
answer; any number, an element that needs two sentences being two elements) and, parallel to them, its **expected
quotes**: for each key element, the sentences of the current version of the pages and attachments the question names
that state it, cut exactly as the wiki cuts passages into sentences. Any one of an element's expected quotes covers
it, whichever of the question's pages and attachments it is a sentence of.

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

Beside the rating, a **second figure**: for each key element, whether a verified sentence names a quote that covers
it. An element covered only by the quotes of removed sentences, or of an answer shown unchecked, is covered for the
rating and not covered by a verified sentence. Its expected quote was then shown while every sentence naming it was
removed, and the decision says why: the number rule, the checking model, or unchecked. That is a fourth stage of loss
beside the three of section 3: no loss for the rating, a loss for the second figure.

A **guarding question** of the complex questions is rated by the rule of its kind:

| Guarding kind | Rated |
|---|---|
| **Covered in part** | as an answerable question, by the key elements of the part the documentation covers |
| **Follow-up question not answered** | as a question the documentation does not cover: right only if it ended "not found" |
| **Calculation** | as an answerable question, by the key elements of the documentation's facts it must show; **incorrect**, whatever it covers, if a verified sentence shows one of the values the question lists as forbidden |

A forbidden value is shown when a verified sentence holds it as the question writes it, whatever the case and the
spaces. Letters may follow it: a number word is listed as its stem, so that every case ending shows it ("dvidešimt
ketur" in "dvidešimt keturis"), and a unit may be written onto a number ("250EUR"). Zero cents may follow it too
("250" in "EUR 250.00"). It is not shown as the end of a longer word or as a part of another number ("250" in "1250",
"0.250", "2507", "250.5" or "250,000"). The decision names the value and the sentence. A value in a removed sentence
alone does not count: the asker does not see that sentence's text.

A question whose answer failed because the **reranking model did not answer** has an outcome of its own and no rating:
it is no wrong answer, and a run that holds one is marked as one to repeat, not counted. A question **left out**, as a
question before it in its chat session failed twice, was never asked: it gets no decision and is listed.

**Every repetition** is rated: a decision is made for every question and repetition, and the suite's own counts are
taken over all of them. A run holding an answer replayed from answer memory is refused: `ask` empties answer memory
before every repetition.

## 3. What is reported beside the rating (the `summary` and `compare` commands)

Per model and question set, over every repetition, for the set whole and for the Lithuanian hub H6 apart: the shares
of correct, partially correct and incorrect answerable questions; the second figure, the key elements covered by a
verified sentence; where an uncovered key element was lost – not in the passages found, not among the sentences given
(the reranking model, rebuilt by `sentences-given`), or given but not shown (the answering model) – and the fourth
stage, shown with every sentence naming it removed, by reason; the uncovered questions ended "not found" and by which
path; the mean noise; the removed sentences by reason (`number`, `checking`, `unchecked`); the agreement between
repetitions; the median and 90th-percentile first-words and total times; and whether correct reaches 80% of the
answerable questions.

The same is given for each **category** of the complex questions, each with the 80% target shown as met or not, and
for the **guarding questions** as a group of their own, by guarding kind: those covered in part and those asking for
a calculation are its answerable questions, the follow-up questions not answered its questions not covered. A
guarding question counts in no figure or target of a category, a hub or its set. A question left out and a question
that failed because the reranking model did not answer count in no share: how many of each there were is given
apart, and a run marked to repeat says so at the top of its summary.

**The four figures a candidate is decided by** are given of each set, each category and the guarding questions, over
every repetition and of each repetition, with the **spread**, the largest value of a repetition less the smallest: the
correct share and the incorrect share of the answerable questions, the share of them that ended "not found", and the
share of the questions not covered that were answered (their answer ended as one: not "not found", failed or
stopped).

`compare` holds a candidate's run against the accepted state's, each on both question sets, and prints each condition
of "kept" as met or not: the correct share rises in at least one of the candidate's categories and falls in no
category of the complex questions; and, on the frozen set and on the guarding questions each, the correct share does
not fall, the incorrect share of answerable questions does not rise, answerable questions do not end "not found" more
often, and questions not covered are not answered more often. A difference no larger than the baseline's spread of
the same figure, for the same set, category or guarding group, is no change, for a gain as for a loss. The times of
both runs stand beside the figures and are no condition.

A run counts only if no question of it failed because the reranking model did not answer and the rebuild of the
sentences given matches every record. `compare` names of each run, for each question set, its questions, how many
were left out or failed, and of how many answers the rebuild matches the record and of how many it does not; where a
run does not count, the line under the conditions says which and why, and does not say that every condition is met.
It also says, and compares all the same, where the three runs are not of one answering model and where the candidate
or the baseline does not hold the questions the accepted state holds.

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
