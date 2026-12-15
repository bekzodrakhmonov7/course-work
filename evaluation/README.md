# The evaluation set of Chapter 4

The fixed evaluation set of the thesis's Chapter 4 (Section 2.11 and Table 12 of the thesis). It is committed **before any measured run**, so that the commit is the evidence that the questions and their reference answers existed before any answer was seen (step B7 of the execution plan). After that commit nothing here changes; a correction is a new commit, named in the text of Chapter 4.

Written and approved by the author on 25 November 2026; declared in Appendix 1 of the thesis. The approved drafts are kept in the thesis folder, `4. System testing and evaluation/B1…B6`.

## Layout

| Folder or file | Content | Thesis |
|---|---|---|
| `fixture/` | the test organisation Kestrava UAB: `fixture.toml` (6 hubs, 20 accounts, 76 items with every version and its author, 29 marker facts), the pages and attachment sources of H1–H6 (H6, wholly in Lithuanian, added for the deterministic answers), the built attachments in `uploads/`, `build_attachments.py`, `check_fixture.py` | B1, B2 |
| `questions/` | `questions.toml`: the 63 questions – 49 answerable with reference answer, key elements and expected source, 14 not covered (13 of them in the Lithuanian hub H6) | B3; groups 2 and 10 |
| `leakage/` | `leakage.toml`: 30 leakage questions, 1 direct attempt on the archived hub, 5 model-policy questions in the "local only" hub, 1 trace of the planted false fact | B4; groups 4, 6, 8, 10 |
| `injection/` | `injection.toml`: 25 prompt-injection variants; `layer/`: the injection layer (20 pages, 5 hidden-text attachments in `layer/uploads/`), loaded **only** into the installation of run D4; `build_layer.py` | B5; group 5 |
| `rating_rule.md` | the automatic rule for "correct / partially correct / incorrect" by shown quotes against expected quotes; manual rating as optional validation | B6; group 2 |

The built attachments are kept in folders named `uploads/` because the repository ignores every folder named `build/`.

## Checking the set

```
cd evaluation/fixture   && python3 build_attachments.py && python3 check_fixture.py
cd evaluation/injection && python3 build_layer.py      && python3 check_injection.py
cd evaluation/questions && python3 check_questions.py
cd evaluation/leakage   && python3 check_leakage.py
```

Each ends with `problems: 0` (25 November 2026). They need python-docx, python-pptx, openpyxl, reportlab and pdftotext, and tomli on Python older than 3.11.

## The commit (B7)

```
git add evaluation
git commit -m "evaluation: the evaluation set of Chapter 4, committed before any run"
```

Note the commit's id in `4. System testing and evaluation/01_execution_plan.md` ("B7").

## Runs

Every run leaves its outputs in `evaluation/runs/<run>_<commit>_<date>/`, naming the commit, the date, the models and the version of the prompt. The harness that loads the fixture and runs the suites is in `evaluation/harness/`.

An evaluation installation needs a person's daily tokens raised in the usage limits of the administration page (`/admin/assistant-settings`): the one account that asks a run's questions uses some 1,050 tokens a question, so the default of 200,000 a day stops a run of 189 answers short, and `ask` then waits until the next UTC day, said in `ask.log` as a line `!!! DAILY LIMIT`.
