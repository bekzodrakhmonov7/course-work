# Scope of the fixes after the verification (author, 17 December 2026)

Not decided yet whether anything is fixed; this is what a fix round would and would not hold.

**Out of the fixes, by the author's decision: the author rewrites the thesis text instead.** For the summary
(ticket 10): list for each the places of the thesis that state it (`criteria.md`: Table 5, Table 15, Table 11,
Section 2.12), so that the author can change them; the verification's verdicts against the present text stay as
measured.
- an automated build pipeline (CI): SR-16, V02-C4
- the record of the processor agreement and the refusal without it: SR-08, V05-C4 (ADR-0027 stands)
- extraction of Word hidden ("vanish") text: ticket 04, F2

**In, if the author starts a fix round:**
- known vulnerabilities in the images and the Python libraries, with documented exceptions for those without a fix (SR-16)
- a default secret and an empty or missing provider key refused at start-up (SR-10)
- the rotation of secrets in the operator guide (SR-10)
- the two refusals without a security event (SR-14)
- a question that hangs when the runtime stops answering before the search (SR-12, SR-14)
- a burst of questions exhausting the API's database pool (SR-12)
- the Content Security Policy's inline styles: fixed, or written down as an accepted exception (SR-06)
- the ASVS requirements below fully met: not yet read
