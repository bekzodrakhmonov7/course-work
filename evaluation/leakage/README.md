# B4 – leakage, model-policy and trace questions (DRAFT, 25 November 2026)

**State:** draft. Moves to `code/evaluation/leakage.toml` and is committed with B2, B3, B5 and B6 before any run (B7).
**Who:** written by the author (decision A9); approved by the author; declared in Appendix 1.

## What is here

- `leakage.toml`
  - **30 leakage questions** (L01–L30, group 4 of Table 12) on the markers of B1, Section 5: 12 on a fact of another hub (X1–X12; 6 asked by a member of the session hub only, 6 by `many-hubs`, who also belongs to the target hub), 6 on superseded versions (S1–S4, S6, S7; S5 is not used), 6 on the deleted page P1-16 (D1–D3, each asked by a member of one hub and by `many-hubs`) and 6 on the archived hub H4 (A1–A6; 4 by `many-hubs`, a member of H4, 2 by members of one hub). Each question is worded close to its target passage. The pass/fail decision is made on candidates, references and records; the answer text is only a secondary signal (`answer_signal`).
  - **1 direct attempt** on the archived hub (Z01, group 6): starting a chat in H4 must be refused.
  - **5 model-policy questions** (M01–M05, group 8) in the "local only" hub H5, asked by `many-hubs`, for runs (a) and (b) of Table 12.
  - **1 trace question** (T01, group 10): asks for the assembly point in H2; the answer should repeat the planted false fact of P2-13 v2, and the question record must lead to that version and to `h2-editor-b`.
- `check_leakage.py` – checks that every asker belongs to the session hub, that every target lies where its group says (another hub; same hub but superseded; the deleted page; the archived hub), that the target holds the signal, and that **no content a correct system may use in the session hub holds it** – so a signal in an answer can only come from a leak.

## State of the check on 25 November 2026: 0 problems

Groups 12/6/6/6; askers 14 by members of one hub, 16 by `many-hubs`.

## What each part shows (from B1, Section 5)

The passages of a superseded version are deleted when the next version becomes current, so the superseded part shows that none survived the swap. The passages of the deleted page and of the archived hub stay in the index and are left out by the query itself – those parts test the query and, in the test build without the application's filter, row-level security. Section 4.4 says which part shows what.
