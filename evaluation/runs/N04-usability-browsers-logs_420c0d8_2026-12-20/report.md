# N04 Interactions, accessibility, browsers, OpenAPI, logs, health (NFR-05, 06, 07, 11)

Harness commit 0aff9a7 (folder named by 420c0d8, the head when the installation was built; the wiki's code is
unchanged), 20 December 2026, 09:25–10:00 UTC. Models: `qwen3:8b` (no_thinking) on the processor, `bge-m3`, reranking
and checking models on the processor. Build: normal (content scan and malware scan on). Installation: project
`wikiverify`, **fresh** (blocks 0, 2–6 of `nfr-environment.md`, **without the GPU overlay**: `env.sh`, `install.sh`),
a demonstration hub made by script, never the fixture. No timing is a criterion here.

## Criteria

| # | Criterion (Table 15, verbatim clause) | NFR | Hard | Result | Evidence |
|---|---|---|---|---|---|
| N04-C1 | "Three-interaction criterion met" (asking, opening a reference, editing and uploading take at most three interactions each) | 05 | no | **not met** | From the hub's page, by the rule: asking 2 (a person's first question 3: the AI notice), opening a reference 1, editing 3, **uploading 5**. Every act counted apart: 3 (4), 1, 4, 6. From the list of hubs, where signing in lands: one more each. `walkthrough/walkthrough.json`, 25 screenshots; first question: `walkthrough-run-1-first-question/` |
| N04-C2 | "all first-use participants complete both tasks without help" | 05 | no | **unchecked** | Needs two people. Sheet for the author: `first-use-sheet.md` |
| N04-C3 | "no horizontal scrolling at a window width of 320 CSS pixels" | 06 | no | **not met** | Chat with the answer: scrollWidth 327 > clientWidth 320, in Chrome, Edge and Firefox; the other 7 pages of the flows 320 = 320. `browsers/report.md`; `by-hand/chat-with-the-answer-320.png` |
| N04-C4 | "no violations of the WCAG 2.2 success criteria listed in NFR-06 in the core flows" | 06 | no | **not met** | Fail in all three browsers: 1.4.3 (axe `color-contrast`), 2.5.3 (axe `label-content-name-mismatch`), 2.1.4 (G then A opens the administration), 1.4.10 (C3). By script in Chrome: 1.4.11 fails (fields' borders 1.48:1, two icon buttons 2.46–2.56:1), 2.4.6 judged not met. Pass: 2.1.1, 2.1.2, 2.4.3, 2.4.7, 2.4.11, 3.2.1, 1.3.1, 3.3.2, 4.1.2. `browsers/report.md`, `by-hand/by-hand.json` |
| N04-C5 | "works in the three browsers of NFR-07" (core flows in Chrome, Edge, Firefox) | 07 | no | **met** | Sign in, hub, page, question, reference, sign out done by keyboard to the end in Google Chrome 159.0.8154.112 (installed), Microsoft Edge 159.0.4402.72 (stable, in a container), Firefox 159.0 (Playwright's build): 8 of 8 pages reached in each. The tests end "failed" only by the accessibility violations of C4. `browsers/run.json` |
| N04-C6 | "versioned OpenAPI 3 document published" | 07 | no | **met** | `GET /api/openapi.json` (signed in: 200; without a session 401): `openapi: 3.1.0`, `info.version: 0.1.0` (= `pyproject.toml`, `course_work.__version__`), 90 paths, 118 operations, 127 schemas; 0 errors against the OpenAPI 3.1 schema (openapi-spec-validator 0.9.0); equal to the snapshot in the repository. `openapi/openapi.log`, `openapi.json` |
| N04-C7 | "no secrets, question texts, passages or answers in application logs" | 11 | no | **met** | 0 occurrences of 121 needles in the logs of all 21 services (12 containers, 395 kB): 37 of the secret files, 5 session tokens, 4 link tokens, 1 tried password, 3 marker words, 3 questions, 8 passage sentences, 1 answer sentence, 59 lines of the (public) certificates. `logs/counts.json`, `logs/flows.json` |
| N04-C8 | "health endpoint present" | 11 | no | **met** | `GET /health` of the API: 200 `{"status":"ok"}`; Compose's healthcheck of `api` asks it every 10 s. `health/health.log` |
| N04-C9 | "and reachable only from the internal network" | 11 | no | **met** | From this host through the proxy: `https://localhost/api/health` 404, `/health` 404, five other spellings 404 or a redirect that leads nowhere, port 80 308; no container publishes the API's port. From inside: 200 from `api`, from `worker` (`https://api:8000/health`) and from a new container put on `wikiverify_internal`. `health/health.log`, `health-addendum.log` |
| N04-C10 | "reports whether the system is working" (Table 4, NFR-11; no procedure in Table 15) | 11 | no | **not met** | Database stopped: 500. API stopped: no answer, Docker `unhealthy`. **Worker stopped: 200 "ok". Model runtime stopped: 200 "ok".** The route returns a constant; it says the API process answers (and, by a side effect, that the database does). Read as "the API and its database": met. `health/health.log`, `course_work/main.py:426` |

## The interactions (C1)

Rule: one click, one key press that acts, or one entry (text typed, file chosen) with its submit is one interaction.
Start: the hub's page `/hubs/<id>`. Signing in lands on the list of hubs `/dashboard`; opening the hub is one click more.
A member with the hub role editor, in Chrome, by mouse and keyboard.

| Task | Interactions performed | By the rule | Every act | From the list of hubs (rule / every act) |
|---|---|---|---|---|
| Asking | Chat (sidebar) · question typed + Enter | 2 | 3 | 3 / 4 |
| Asking, a person's first question | Chat · "I understand" of the AI notice · question + Enter | 3 | 4 | 4 / 5 |
| Opening a reference | the source chip under the answer | 1 | 1 | 1 / 1 (from the answer) |
| Editing | the page · Edit page · text typed + Save | 3 | 4 | 4 / 5 |
| Uploading | the page · Edit page · Attach file · Choose a file to upload · file chosen + Upload & Insert | **5** | **6** | 6 / 7 |

Uploading exists only inside the editor; the file is stored at "Upload & Insert" (201), a further Save keeps its link
in the page's text. The question box has the focus after the AI notice is acknowledged, not on a later visit (a click
into it is then part of the entry). The editor has the focus when it opens.

## Accessibility and browsers (C3–C5)

Second run of `npm run test:browsers` decides (the first: a fault of the harness, see Decisions).

| Criterion | Chrome | Edge | Firefox | What |
|---|---|---|---|---|
| 1.4.3 Contrast (Minimum) | fail | fail | fail | sidebar group label (`.pb-1`), "time ago" in the list of pages (`.text-fg-subtle`): `--color-fg-subtle` is still #a1a1aa (2.56:1 on white) |
| 2.5.3 Label in Name | fail | fail | fail | the hub switcher (`.hover:border-line-strong`): name "Switch hub, now: …" against the text shown |
| 2.1.4 Character Key Shortcuts | fail | fail | fail | G then A outside a field opens `/admin/users` |
| 1.4.10 Reflow | fail | fail | fail | chat with the answer, 327 > 320 |
| 2.1.1, 2.1.2, 2.4.3, 2.4.7, 2.4.11, 3.2.1, 1.3.1, 3.3.2, 4.1.2 | pass | pass | pass | |
| 1.4.11 Non-text Contrast (by script, Chrome) | fail | – | – | 98 components measured on 6 pages: fields Email, Password, Question: border #d4d4d8 on white 1.48:1; icon buttons "Rename chat", "Delete chat" 2.46–2.56:1; other 23 icon controls 7.41–7.73:1; focus indicators 4.70–5.17:1 or the browser's own outline |
| 2.4.6 Headings and Labels (listed by script, judged by the agent) | not met | – | – | headings describe their pages (the chat with an answer has none); but icon buttons are named by their icon's ligature: "left_panel_close", "phonelink_lock", "password", "logout", "edit", "add", and links carry it before their text ("chat_bubble Chat", "restore_from_trash Deleted pages"): `by-hand/*.aria.yml` |

**The three violations the thesis names as found earlier and open are still there**: 1.4.3, 2.5.3, 2.1.4
(`.scratch/evaluation/issues/14-the-accessibility-violations.md`), on the same elements. Other axe finding, not of
NFR-06's list: `target-size` (2.5.8) on the sign-in page's "Forgot password?".

## Proposed rating per requirement (this ticket's criteria only)

| NFR | Rating | Reason |
|---|---|---|
| NFR-05 | **not met** | No criterion is met: uploading takes five interactions (three of the four tasks stay within three), and the first-use test is unchecked for want of people. |
| NFR-06 | **not met** | Six of the listed success criteria are violated in the core flows (1.4.3, 1.4.11, 2.1.4, 2.4.6, 2.5.3, 1.4.10) and the chat with an answer scrolls horizontally at 320 CSS pixels; the keyboard and focus criteria hold. |
| NFR-07 | **fully met** | The core flows run to the end in the current Chrome, Edge and Firefox, and a valid, versioned OpenAPI 3.1 document is published. |
| NFR-11 | **partially met** | No secret, token, question, passage or answer in any container's log, and the health endpoint exists and answers only inside; but it says "ok" with the worker or the model runtime stopped. By Table 15's own clauses alone (C7–C9): fully met. |

## Findings

- **F1. Uploading a file takes five interactions (six acts) from the hub's page** (C1): page, Edit page, Attach file,
  Choose a file, file + Upload & Insert. A page's view has no upload control. `walkthrough/upload-*.png`.
- **F2. The three accessibility violations found earlier are unfixed** (C4): 1.4.3, 2.5.3, 2.1.4, in every browser.
- **F3. Non-text contrast** (C4, 1.4.11): the border of every text field (`--color-line-strong` #d4d4d8) is 1.48:1
  against the page; the chat list's Rename and Delete icons (`fg-subtle`) 2.46–2.56:1. `by-hand/by-hand.json`.
- **F4. Icon names are the accessible names** (C4, 2.4.6): `components/ui/icon.tsx` writes the icon's ligature as
  text, not hidden from assistive technology, so a button with only an icon is named "left_panel_close" and its
  `title` ("Collapse sidebar") is not used. `by-hand/page.aria.yml`.
- **F5. At 320 CSS pixels the sidebar stays open and leaves the page 80 pixels** (C3): the chat with an answer then
  scrolls sideways (327), and on the other pages content is cut off without a scroll bar (the "New Page" button, page
  titles, the question box). With the sidebar collapsed by its button no page scrolls (320 = 320 on all six), but the
  hub's name in the list of hubs is cut (to 327) and the page's version-history button lies outside the window
  (367–436). `by-hand/*-320.png`, `*-320-sidebar-collapsed.png`.
- **F6. The health endpoint does not see the worker or the model services** (C10): `{"status":"ok"}` is a constant.
- **F7. A path with a trailing slash under `/api/` is redirected to the API's internal address**:
  `GET https://localhost/api/health/` → 307, `Location: https://api-for-proxy:8000/health` (the name and port of the
  internal network shown outside; the address is not reachable from outside). `health/health-addendum.log`.
- **F8. The content scan held a harmless edit**: version 4 of "Visitor badges" (fragment "Badges are Badges are
  numbered.numbered.", the walkthrough's sentence typed twice) is `held`; left so. `state-at-end.txt`.
- Not a defect, noted: the API's log names people by email address in its security-event lines (13 lines with the
  member's address); the reverse proxy writes `REDACTED` for the cookie and for `token=` of a request it could not
  pass on; from the Docker host itself the API's container addresses answer `/health` (no other computer is routed
  there).

## Decisions

- **C1's starting point and rule**: the hub's page, by the ticket's rule (entry with its submit is one). Both other
  readings are in the table; uploading exceeds three in every reading, the other three tasks in none by the rule from
  the hub's page. Opening a reference is counted from the answer on the screen. The AI notice's "I understand" is
  counted for a person's first question only (it brings that to exactly 3).
- Choosing a file is counted as the click that opens the system's dialog plus the entry (the file) with its submit.
  Counted as one entry with its submit, uploading is 4: still above three.
- **The browser tests ran twice.** Run 1 reported 2.4.7 on the question box: a fault of the harness (the box's focus
  ring is on its frame, the check looked at the field only). Fixed (034987d), run 2 decides; run 1 kept in
  `browsers-run-1-harness-fault-2.4.7/`. Everything else is the same in both.
- **The walkthrough ran three times**: runs 1 and 2 stopped at a locator of the test (Save, Upload: the buttons' names
  begin with their icon's name, F4). Run 1 holds the first question with the AI notice (kept); run 3 holds all four
  tasks. The edit's sentence therefore stands twice in the page.
- **Edge**: Table 15 says "the installed Chrome and Edge". No Edge is installed and none can be; the real stable
  Linux build ran in Playwright's container (`playwright install msedge`), reaching the wiki at the same address.
  Counted as Edge. Firefox as before, Playwright's build in that container.
- **1.4.11 by script** (`frontend/e2e/contrast.ts`, `by-hand.e2e.ts`): from computed styles, per field the border
  or background (its own or of the frame around it) against the background beside it; per control with an icon and no
  text the icon against what it lies on; per control what appears on keyboard focus. 3:1 at least. Controls with
  text are not judged (1.4.3). Chrome only, the six pages of the flows as a member. Not covered: states other than
  focus (hover, selected), graphics inside page content.
- **2.4.6**: headings and accessible names listed per page by script; "describe topic or purpose" judged by the agent
  from the lists, not by a person. An icon's ligature as a control's whole name is judged not to describe its purpose.
- **C3** is decided by the tests' own measure (scrollWidth ≤ clientWidth) with the page as it loads; the cut content
  is a finding, not counted into C3.
- **C10** is not in Table 15; it is NFR-11's own clause, checked as the ticket says (a component stopped). Decided by
  the literal reading (the system includes indexing and answering); the other reading is beside it.
- **Logs**: every service of the project, profiles included (`$C --profile '*' logs`), and every container by Docker;
  the search is exact (case kept); a case-insensitive `grep` for the four marker words: 0. Of a secret file: its whole
  content, each line (keys line by line), a database address's password. The browser sessions' cookies of the three
  walkthrough runs were written to `var/`, searched and deleted. Ran twice: run 2 added a request with a session
  cookie while the API was stopped and an emailed link opened while the web client was stopped, which make the proxy
  log the request (`logs-run-1/` kept). The sentence the checking removed from answer 1 arrived empty; the marker word
  it would hold was searched (0).
- **No GPU**: built without `compose.gpu-runtime.yaml`. Answers took 2–20 s on this small hub.
- The content scan held nothing the tests needed; nothing was approved.
- Evidence stays uncommitted except `report.md`, `verdict.toml`, `run.toml`, `env.sh`, `install.sh`,
  `first-use-sheet.md`, `health/health.sh`, `openapi/openapi.py`. Files above 5 MB (six Playwright traces):
  `large-files.sha256`. `setup.json` holds the member's password and is not committed.

## Changes to the wiki / to the harness

- Wiki: none.
- 034987d `fix(harness)`: 2.4.7 counts an indicator drawn on a container of the focused element
  (`frontend/e2e/focus.ts`, `checks.ts`). Test: `e2e/focus.test.ts`.
- d816cb1 `feat(harness)`: `WIKI_E2E_EDGE=container` (`e2e/firefox-in-container.ts`, `settings.ts`, `setup.ts`,
  `playwright.config.ts`, README). Test: `e2e/firefox-in-container.test.ts`.
- 0aff9a7 `feat(harness)`: `e2e/interactions.e2e.ts`, `interactions.ts`, `by-hand.e2e.ts`, `contrast.ts` with their
  configs; `evaluation/verification/nfr_n04.py`. Tests: `e2e/interactions.test.ts`, `e2e/contrast.test.ts`,
  `evaluation/harness/tests/test_nfr_n04.py`. Run: 32 frontend tests of `e2e/`, 5 of the harness, all pass.

## What the next ticket must know

- Everything is started (`state-at-end.txt`): 2 accounts (`admin@kestrava.example`, `n04.member@kestrava.example`,
  editor of "Kestrava office"; password in `setup.json`), an open invitation to `n04.invited@kestrava.example`,
  4 hubs (Starter Hub, Kestrava office, two "Browser tests …"), 5 pages, 1 attachment, 11 chat sessions, 15 question
  records, one version held. Health `ok`. The member has chats, questions, a page version and an upload of their own:
  a usable test user for N05 part A.
- **No GPU**: `wikiverify-ollama-1` runs on the processor; `$C` of `env.sh` has no GPU overlay. With the overlay `up`
  fails until the host is rebooted.
- Images pulled: `mcr.microsoft.com/playwright:v1.65.1-noble`, `curlimages/curl:latest`. No test container is left.
- `hex.service` is active, as found; project `wiki` was not touched.

## Commands

```sh
R=evaluation/runs/N04-usability-browsers-logs_420c0d8_2026-12-20
bash $R/install.sh > $R/install.log 2>&1                      # blocks 2 to 6, no GPU overlay
. $R/env.sh
N=".venv/bin/python evaluation/verification/nfr_n04.py --out $R --ca-file $CA"
$N setup                                                       # hub, two pages, the member: setup.json
E="WIKI_E2E_EMAIL=admin@kestrava.example WIKI_E2E_PASSWORD=$WIKI_EVAL_ADMIN_PASSWORD WIKI_E2E_EDGE=container"
env $E WIKI_E2E_REPORT_DIR=$PWD/$R/browsers npm run test:browsers --prefix frontend -- --output=$PWD/$R/browsers/test-results
# var/n04-walk-input.json, var/n04-by-hand-input.json: from setup.json (fields in the tests' headers)
(cd frontend && WIKI_WALK_INPUT=$PWD/../var/n04-walk-input.json npx playwright test -c e2e/interactions.config.ts)
(cd frontend && WIKI_BY_HAND_INPUT=$PWD/../var/n04-by-hand-input.json npx playwright test -c e2e/by-hand.config.ts)
bash $R/health/health.sh > $R/health/health.log 2>&1
PYTHONPATH=$PWD uv run --with openapi-spec-validator python $R/openapi/openapi.py $R/openapi
$N logs --needles var/n04-walk-needles-all.json                # flows, every container's log, the search
npm test --prefix frontend -- e2e/
uv run --group evaluation pytest evaluation/harness/tests/test_nfr_n04.py
```
