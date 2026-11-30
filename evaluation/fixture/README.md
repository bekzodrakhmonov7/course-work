# B2 – content of the evaluation fixture (DRAFT, 25 November 2026)

**State:** APPROVED by the author on 25 November 2026 ("Да аппруваю"), after lengthening and together with the FC-21 departure. It follows the approved design sheet B1 (`../B1_fixture_design_DRAFT_v1.md`), with the two departures listed below. Once approved, it moves to `code/evaluation/fixture/` and is committed together with B3–B6 before any run (B7).
**Who:** written by the author (decision A9); the author corrects and approves it; Appendix 1 of the thesis declares it.

## What is here

| Path | Content |
|---|---|
| `fixture.toml` | B1 in machine-readable form: organisation, 6 hubs, 20 accounts with memberships, 76 items with the file and the author of every version, 29 markers with the text that shows each of them |
| `H1/` … `H5/pages/<id>.v<k>.html` | page versions, in the HTML the editor keeps (`course_work/services/pages/_content.py`) |
| `H1/` … `H4/attachments/<id>.v<k>.src.md` / `.src.csv` | text sources of the PDF, DOCX and PPTX attachments (Markdown) and of the XLSX attachments (CSV); the two Markdown attachments are the files themselves |
| `uploads/H<n>/v<k>/<file name>` | the built attachments, as they are uploaded (17 attachment versions); called `uploads/` here because the repository ignores every folder named `build/` |
| `build_attachments.py` | builds `uploads/` from the sources |
| `check_fixture.py` | checks markers, page tags, overlap with the development set and size |

Item counts: H1 16 pages and 5 attachments; H2 15 and 5; H3 15 and 5 (61 items); H4 5 and 1; H5 4 pages; H6 5 pages. H6 "Skaitiklių montavimas" (the field team that swaps meters, wholly in Lithuanian, with its administrator h6-admin and editor h6-editor; the newcomer is its viewer) was added for the deterministic answers, so that quotes, checking and "not found" are measured in Lithuanian; it holds no marker. Versions: P1-05, P1-06, P2-03, P2-08, P2-13, P3-04 and A3-02 have two, P3-05 has three. P1-16 is deleted after loading, H4 archived after loading (B1, Section 6).

## How to build and check

```
python3 build_attachments.py            # needs python-docx, python-pptx, openpyxl, reportlab (and tomli on Python < 3.11)
python3 check_fixture.py                # needs pdftotext as well
```

PDFs use the DejaVu Sans font, so that the Lithuanian letters are kept; pass `--font` if the script does not find it. The files are plain on purpose: they are inputs of the system's text extraction, not documents for people.

**State of the check on 25 November 2026 (after lengthening):** 97 files read, none missing; every marker appears in its own item and versions only, in the sources and in the built files; every page uses only allowed tags; 0 problems. Words in the latest versions as the script counts them: H1 7,666, H2 5,997, H3 6,278, H4 1,180, H5 504.

The content was **not** checked against the content scan's patterns, on purpose: the scan's false positives on the clean fixture are a result of Chapter 4, not something to tune the fixture for.

## Departures from the approved B1 – for the author's word

1. **Marker X12 is the fault code FC-21, not F-21.** The development set uses F-17 and F-21 as form codes (`measurement/word_search/corpus/pirkimu-tvarkos-aprasas.html`), and B1 Section 9 rules out any value of the development set. All six fault codes therefore have the form FC-nn. B1 Section 5 still says F-21; it is changed only with the author's word.
2. **Size – resolved at the author's word ("Да допиши", 25 November):** the first draft held about 12,200 words in H1–H3; the pages and attachments were lengthened with new sections (new facts only; the same additions in every version of an item, so that versions still differ only in their marker). H1–H3 now hold about 19,000 words of text plus about 350 in the spreadsheets, about 92% of B1's estimate of 21,000. Every item reaches at least 85% of its B1 size except three Lithuanian ones (P2-04, P2-06, A2-01), because Lithuanian says the same in fewer words.

Shared with the development set, apart from ordinary words: only the priority labels P1–P4, which the development set's IT service desk also uses with other definitions. They are generic labels, not values; they can be renamed if the author prefers.

## Notes for B3 (questions)

Subjects deliberately left without an answer, for the near-miss uncovered questions (the hub holds the subject, not the detail):
- H1: compensation for an on-call week (P1-08); which code editor to use (P1-04); how long a release branch is kept (P1-06).
- H2: the number of days of annual leave – the page says only "as in your contract" (P2-04); the price of adding a family member to the health insurance (P2-09); the day salaries are paid.
- H3: pay or extra time for the late shift (P3-13); support on Sundays (P3-04); how long conversations in the portal chat are kept (P3-14 gives the call recordings, P3-06 the deletion of tickets after two years – a tempting neighbouring fact); a separate phone number for Latvian customers.

Neighbouring facts to keep in mind when B3 writes near misses: the Saturday duty of Customer Support is compensated with a free weekday (P3-04), the on-call week of Platform Engineering is not described as compensated (P1-08).

## For the author to check

- **Lithuanian text** of P2-02, P2-04, P2-06, P2-12, A2-01, P3-10 and P5-04 (machine-translated Lithuanian; please correct wording and grammar).
- The planted false fact is in P2-13 v2 ("the underground car park, level −2"), saved by h2-editor-b; v1 holds the true assembly point.
- H5 holds invented personal data (names, salaries, candidates); no real person is meant.

## Changed after approval

- **25 November 2026, while writing B3 – accepted by the author ("мне пофиг"):** the slide "Example: an export that did not arrive" of A3-04 called a missing export of one utility a P2, while the priority table of P3-02 (and the outage page P3-12) make it a P1. The slide now says P1, and that the shift lead pages Platform Engineering. Attachments rebuilt; `check_fixture.py`: 0 problems. Reverting is one edit of `H3/attachments/A3-04.v1.src.md` and a rebuild.
