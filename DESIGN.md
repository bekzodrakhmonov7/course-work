# Course Work — Design System

## Brand Identity

Course Work is a knowledge-management wiki platform. The brand voice is **professional, trustworthy, and scholarly** — a digital workspace for academic and enterprise knowledge, not a casual note-taking app.

- **Tone:** Clear, direct, confident. Avoids playful or overly casual language.
- **Tagline:** "Your knowledge base, organized."

---

## Visual Foundation

### Color Palette

| Token | Hex | Usage |
|---|---|---|
| Primary | `#2563EB` | Buttons, links, interactive states, primary actions |
| Primary Container | `#DBE1FF` | Selected nav items, info banners, active states |
| On Primary | `#FFFFFF` | Text/icon on primary surfaces |
| Surface | `#F8F9FF` | Page background |
| Surface Container Lowest | `#FFFFFF` | Cards, modals, elevated surfaces |
| Surface Container Low | `#EFF4FF` | Sidebar background, secondary surfaces |
| Surface Container High | `#DCE9FF` | Hover states, elevated cards |
| Surface Variant | `#D3E4FE` | Dividers, muted borders |
| Outline Variant | `#C3C6D7` | Input borders, dividers |
| On Surface | `#0B1C30` | Primary text color |
| On Surface Variant | `#434655` | Secondary/body text |
| Secondary | `#565E74` | Secondary actions, muted labels |
| Error | `#BA1A1A` | Validation errors, destructive actions |
| Error Container | `#FFDAD6` | Error alert background |
| Tertiary | `#3E3FCC` | Accent elements, badges |
| Tertiary Container | `#585BE6` | Success states, confirmations |
| Muted | `#94A3B8` | Text of what leads nowhere: a gone source, an invented passage number |
| Warning | `#F59E0B` | Small marks of a change since: a source's outdated dot |

### Typography

- **Font:** Inter (weights: 400, 500, 600, 700, 800)
- **Scale:**

| Level | Size | Line Height | Weight | Letter Spacing | Usage |
|---|---|---|---|---|---|
| Display | 48px | 1.1 | 800 | -0.02em | Hero headings, 404 pages |
| Headline LG | 32px | 1.2 | 700 | -0.01em | Page titles |
| Headline MD | 24px | 1.3 | 600 | normal | Section headings |
| Headline SM | 20px | 1.4 | 600 | normal | Card titles, modals |
| Body LG | 18px | 1.6 | 400 | normal | Lead paragraphs |
| Body MD | 16px | 1.5 | 400 | normal | Default body text |
| Body SM | 14px | 1.5 | 400 | normal | Captions, metadata |
| Body XS | 13px | 1.5 | 400 | normal | Compact UI text, comments, reader/editor body |
| Label MD | 14px | 1.0 | 500 | 0.01em | Button text, form labels |
| Label SM | 12px | 1.0 | 600 | normal | Badge text, timestamps |

### Shape & Spacing

- **Border Radius:** 4px (default), 8px (lg), 12px (xl), full (pill)
- **Spacing Scale:** xs (4px), sm (8px), md (16px), lg (24px), xl (40px)
- **Shadows:** `0 4px 6px -1px rgba(0,0,0,0.1), 0 2px 4px -1px rgba(0,0,0,0.06)` for cards

### Iconography

- **Library:** Google Material Symbols (filled + outlined variants)
- **Weight:** 400 default, variable `wght` from 100–700
- **Sizing:** Inline `text-[20px]` default, `text-[16px]` for metadata icons
- **Centering:** `inline-flex items-center justify-center align-middle leading-none select-none`

---

## Layout Architecture

Auth pages use a **centered single-column** layout (max-width 480px card on `#F8F9FF` background).

Wiki pages use a **sidebar + content** layout:
- **Sidebar:** 220px fixed, `#EFF4FF` background, contains logo, tree nav, user menu, sign-out
- **Top bar:** Full-width breadcrumbs + actions, `h-12`
- **Content area:** Fills remaining width with 24–32px padding (reader `px-10`, editor `px-8`; mobile: 16px)

Editor uses a **minimal full-width** layout:
- No sidebar. Compact top bar. Split pane (markdown input | preview).

---

## Component Patterns

### Buttons
- **Primary:** `bg-[#2563EB] text-white` rounded-lg, hover opacity 90%, active scale 98%
- **Secondary/Outline:** `border border-outline-variant` on white bg
- **Ghost:** No background, hover shows `bg-surface-container-high`
- **Icon button:** Same ghost style, 36×36px (or 40×40px), icon centered

### Form Inputs
- Background: `bg-surface-container-lowest`
- Border: `border-outline-variant`, rounded-lg
- Focus: `ring-2 ring-primary border-transparent`
- Placeholder: `text-outline` (muted gray-blue)
- Label above input: `text-on-surface-variant`, body SM weight

### Cards
- Background: `bg-surface-container-lowest` (white)
- Border: `border-outline-variant` (1px solid)
- Border radius: lg (8px)
- Shadow soft

### Auth Card
- Centered, max-width 480px
- Icon + branding at top
- Form in middle
- Footer links (Help Center, Contact Support, Terms)
- Copyright: `© 2024 Course Work`

### Tree Navigation (Sidebar)
- Hub items: collapsible, indented children; `text-[13px]`, `px-3 py-1.5`
- Active page: `bg-primary-container text-primary` with left border accent
- Hover: `bg-surface-container-high` rounded-md
- Icons aligned left, text truncates with ellipsis
- Page tree under the active hub: a branch with child pages has a chevron toggle (`p-0.5`), a page without one an 18px spacer, so titles of one level align; each level indents 10px, up to five levels. Page rows are `px-1.5 py-1.5`, narrower than hub items, so a deep title keeps room beside the toggle and the indentation. Branches start closed; the path to the page open is opened

### Breadcrumbs
- Inline, separated by chevron_right icon
- Current page: bold, non-clickable
- Ancestors: clickable links

### TOC (Reader)
- Right sidebar on large screens
- Sticky, scrolls with content
- Links auto-generated from h2/h3 in page content
- Active heading highlighted

### Editor Toolbar
- Horizontal bar with formatting buttons
- Each button: icon only, 36×36px, ghost style
- Active formatting state: `bg-surface-container-high`
- Groups separated by 1px divider

### Loading States
- Spinner: `animate-spin material-symbols-outlined` (progress_activity icon)
- Centered in container
- Skeleton: pulsing gray blocks for content placeholders

### Chat Sources
- **Source chip** (under an answer): icon (`attach_file` for an attachment, `description` for a page), the passage number in `font-semibold`, then the title; `text-xs font-medium px-2.5 py-1.5 rounded-lg`, `bg-[#F1F4FF] hover:bg-[#E2E8F0] text-primary`, a link to the wiki view of its page
- **Passage number** (in the answer's text): superscript `text-[10px] font-semibold`, Primary, underlined on hover, a link to where its source leads
- **Outdated dot:** a 6px Warning dot after the chip's title once the source's version is no longer current; `role="img"` with the label and title "Changed since this answer"
- **Gone source:** the chip on Surface with Muted text and the number in Muted, neither a link, both still focusable for the popover
- **Invented passage number:** superscript like a passage number, Muted with a dotted underline, `cursor-help`, no link; title "Not in the documentation"
- **Source popover:** shown while a chip or its number is pointed at or focused; white, `border-outline-variant`, rounded-lg, `shadow-lg`, `w-72`, `max-h-60` scrolling, `text-xs` in On Surface Variant: "Version N" in `font-semibold` On Surface when known, the passage's text, and for a gone source "Page deleted" or "Attachment deleted" in `font-semibold` Secondary
- **AI notice:** until the user has acknowledged it, a card over the question box (`max-w-3xl`, `rounded-xl`, `border-[#E2E8F0]`, `bg-[#F8FAFC]`, `text-sm`): the title "Before you ask" in `font-semibold`, the notice's points as a bulleted list with the period of question records filled in, and an "I understand" primary button (`sm`) at its right; the question box and its send button stay disabled until it is pressed. No decline button: it informs, it asks no consent
- **AI notice line:** once the notice is acknowledged, under the question box, centred `text-xs` in `#475569` (not a banner): "AI answers may be wrong · Your questions are recorded · Details", "Details" a `font-medium` Primary text button that reopens the notice read only over the question box, "Close" (secondary, `sm`) in place of "I understand", the question box left as it was

---

## Page Patterns

### Login (`/login`)
- Email + password fields
- Password visibility toggle (eye icon)
- "Sign in" primary button with arrow_forward icon
- "Forgot password?" link under the password field, to `/forgot-password`
- During a lockout the error banner reads "Too many sign-in attempts. Please try again in 15 minutes, or get an email with a link to sign in sooner.", with a secondary "Email me a link" button under it. The button sends the address in the form; after a press it rests for a minute and the page confirms, the same whatever the address: "If this address has an account, we've sent a link to it."
- Reached from an unlock link, the page shows the note "You can sign in again." above the form; reached from a password reset, "Your password was changed. You can sign in now."
- The code step: when the password was right and the user has an authenticator, the email and password fields give way to the line "Enter the code from your authenticator." and one "Code" field (numeric, placeholder `123456`); the "Sign in" button stays and sends the address, the password and the code together
- Under the code field, the checkbox "Don't ask for a code in this browser for 7 days", unticked every time the step is shown; the number is the period a system administrator set ("1 day" for one), and the box is absent while remembering is switched off
- Under that, two links: "Use a recovery code instead" swaps the field for "Recovery code" (placeholder `XXXX-XXXX-XXXX-XXXX`) under the line "Enter one of your recovery codes.", hides the checkbox, and reads "Use a code from your authenticator instead" to swap back; "Back" returns to the email and password fields
- A wrong code or recovery code shows "That code is not correct." in the error banner; a lockout shows on the code step as on the first, with its "Email me a link" button
- After a recovery code the card shows "You signed in with a recovery code. 9 recovery codes are left." ("1 recovery code is left." for one) and a "Continue" primary button to the dashboard
- Footer links: Help Center, Contact Support, Terms

### Set up two-step sign-in (no address of its own)
- What the shell shows at every address, in place of the wiki, to a set-up session: two-step sign-in is required and the user has no authenticator. The same card as Login, titled "Set up two-step sign-in", subtitle "This wiki requires it of every user"
- First a line saying what is asked and a "Set up an authenticator" primary button; no password is asked. A secondary "Sign out" button stays under every state but the last
- Then the QR code (176px, centered), the same secret as monospace text under it, a "Code" field and a "Confirm" primary button; a wrong first code shows "That code is not correct." and confirms nothing
- Last the recovery codes, shown once: ten codes in a two-column monospace list, "Copy" and "Download" links (`recovery-codes.txt`), the checkbox "I have saved these codes", and a "Done" primary button that is disabled until the box is ticked. "Done" opens the wiki

### Accept invitation (`/accept-invitation?token=...`)
- Reached from the link in an invitation email, without a session; the same card as Login
- Full name + password fields, password visibility toggle
- The password requirements listed under the field and checked as the person types
- "Accept invitation" primary button; on success the person is signed in and lands on the dashboard, or, while two-step sign-in is required, on Set up two-step sign-in
- A link that cannot be used replaces the form with one message: "This invitation is no longer valid. Ask a system administrator for a new one."

### Forgot password (`/forgot-password`)
- Reached from the Login page, without a session; the same card as Login
- Email field and a "Send reset link" primary button
- After submitting, the form is replaced by one confirmation, the same whatever the address: "If this email address belongs to a user, we have sent it a link to set a new password."
- "Back to sign in" link

### Reset password (`/reset-password?token=...`)
- Reached from the link in a password reset email, without a session; the same card as Login
- New password field with visibility toggle, the password requirements listed under it
- "Set new password" primary button; on success the person lands on Login with the note "Your password was changed. You can sign in now."; nobody is signed in and an existing session is left alone
- A link that cannot be used replaces the form with one message, "This reset link is no longer valid.", and an "Ask for a new link" link to `/forgot-password`

### Unlock (`/unlock?token=...`)
- Reached from the link in an unlock email, with or without a session; it has no form and uses the link at once
- On success the person lands on Login with the note "You can sign in again."; nobody is signed in and an existing session is left alone
- A link that cannot be used shows the same card as Login with one message, "This link is no longer valid.", and a "Back to sign in" link

### Dashboard (`/dashboard`)
- Top header: `h-12`
- "Welcome, {Name}" heading (`text-xl`)
- Hub card grid (2–3 columns), compact cards (`p-3.5`, `min-h-[160px]`)
- Each card: hub name, description, "Go to hub" affordance
- Sign-out in top-right
- System administrators create a hub in the "Create New Hub" modal form: "Hub Name", "Description (optional)", "Hub Administrator", then the select "Model policy" ("Local only", preselected; "Any configured provider") with the hint "Set now and never changed afterwards." Choosing "Any configured provider" disables the select and shows, on Error Container (Body XS, On Surface Variant), that the hub's passages, its questions and the earlier exchanges of its chat sessions may be sent to the provider of each model it uses and that nobody can change the policy or the embedding model afterwards, with "Allow any configured provider" (primary, small) and "Keep local only" (secondary, small); "Create Hub" is disabled until one is pressed. Only once it is allowed does the select "Embedding model" show: "The installation's default: {name} ({provider}, on-premises)" first, then each cloud embedding model of a provider switched on as "{name} ({provider}, cloud)", with the hint that it is never changed afterwards. Under "Local only" a line (Body XS, Secondary) says the hub is indexed by the installation's default embedding model, on-premises

### Hub Dashboard (`/hubs/[hubId]`)
- Top header: `h-12`, breadcrumbs + New Page button (no Search — no search endpoint)
- Welcome card: `p-4` with hub description
- Page grid: compact cards (`p-3`, 2–3 columns) with title, snippet, updated date

### Wiki Reader (`/hubs/[hubId]/pages/[pageId]`)
- Top bar: `h-12`, breadcrumbs + icon buttons: Edit, "Add child page" (`add`, to New Page under this page) for editors, and "Move page" (`drive_file_move`) and Delete for the page's creator and hub administrators; none in an archived hub (no Bookmark/More — no backend support)
- Page path above the title: the pages above this one from the top of the hub, each a link, `text-[13px]`, separated by chevron_right; it leaves out the current page and is absent on a top-level page
- Page title (h1, `text-2xl`)
- Metadata line: last updated time, author, version history dropdown (`text-[13px]`)
- Under it, for editors and hub administrators while the newest version is not current: "The assistant still answers from version N.", or "The assistant does not answer from this page yet." while the page has no current version (Body XS, On Surface Variant, with an info icon in Secondary). Viewers read the current version and see nothing of it
- HTML rendered content: `max-w-5xl`, 13px body, compact heading scale
- Under the content, the page's attachments, for every member: the heading "Attachments" (Label SM, Secondary, uppercase), then a card with one row per attachment: the name (Body XS, On Surface), the size and, for more than one, "N versions" (Body XS, Secondary), and a download icon button. A row opens to its attachment versions on Surface Container Low, newest first: "Version N", a Tertiary "Current" badge on the current one, uploader, time, size and a download. A page without attachments says "This page has no attachments."; a refused request shows its message in the error banner
- Index status, for editors and hub administrators only (viewers see none of it): a pill reading "queued", "indexing", "done", "failed", "held by the scan", "rejected", "skipped" or "not searchable" (Label SM, Secondary on Surface Container High; "failed", "held by the scan" and "rejected" in Error on Error Container). It stands in the header under the note of the version answers come from while the newest version is not current, beside each attachment's name (its newest version) and beside each version of the history and of an attachment's versions. It stands in the header too while the newest version is current with its passages waiting for the hub's embedding model, reading "queued" or "indexing". In the header and beside an attachment, a delayed version adds "Delayed: the wiki keeps trying. Saved <time>.", or "Its passages wait for the hub's embedding model: the wiki keeps trying. Saved <time>." when they wait for it, and a failed one its reason (Error) with a "Try again" text button, left out in an archived hub (Body XS); a held one "It matched {fragments}. A hub administrator approves or rejects it; a new version without it needs nobody.", each fragment a `mark` in Error on Error Container
- While the page's last version was rejected, editors and hub administrators see under the path, with a `block` icon in Error: "Version {n} was rejected by a hub administrator. Your next edit starts from version {m}." and the note, if any, as a quote (Body XS, On Surface Variant)
- Editors and hub administrators, in a hub that is not archived, have a delete icon button after each attachment's download (Secondary, Error on Error Container when hovered). It opens the "Delete attachment" modal form: that the deletion is final and how many versions go, and whether this page shows the attachment (Body SM, On Surface Variant); a refusal shows in the form's error banner. No attachment version has a delete control
- Auto-generated TOC sidebar (right, `w-48`) on large screens
- Footer: minimal — just copyright or nothing (no likes/share/views — no backend support)
- "Move page" opens the page picker titled "Move <title>", with a "Move" primary button; the page and the pages under it show greyed and cannot be chosen, and a note says how many pages under it move with it. A refusal shows in the picker's error banner
- Delete, the last of the icon buttons, after "Move page": a `delete` icon button (red on hover), for a hub administrator and for the editor who created the page. It opens an inline confirmation in the top bar: a note saying how many child pages go with it and until which date it can be restored, from the period of restoring in force as the confirmation opens; a red "Confirm" and a "Cancel". Deleting lands on the hub

### Deleted pages (`/hubs/[hubId]/deleted-pages`)
- Hub administrators and editors only, from "Deleted pages" (`restore_from_trash` icon) under the active hub in the sidebar; breadcrumbs Home / {hub} / Deleted pages
- Heading "Deleted pages" with one line under it: "A deleted page comes back with the pages that went with it.", or, in an archived hub, "Pages are not restored while the hub is archived."
- One bordered list (`divide-y`): per entry the title, a link to the deleted page, and a `text-[12px]` line "Deleted [with “{page}”] by {name} on {date} · {n} pages under it · {n} days left, until {date}"; a secondary small "Restore" button on the right, absent in an archived hub. With nothing to show: "No deleted pages."
- Each sees the deleted pages they may restore: a hub administrator every one, an editor those they created that no hub administrator deleted
- "Restore" opens the modal "Restore page": "Restore “{title}” [and the {n} pages under it]?", adding "Its parent page is still deleted, so it will stand at the top of the hub." when so; restoring lands on the restored page, a refusal shows in the modal's banner

### Deleted page (`/hubs/[hubId]/deleted-pages/[pageId]`)
- Read-only, for those who may restore the page; breadcrumbs Home / {hub} / Deleted pages / {title}; no Edit, no version history
- A bar on top (`bg-[#DBE1FF]`, `text-[13px]`): "This page was deleted [with “{page}”] by {name} on {date} · {n} days left, until {date}." and a small primary "Restore" button, which opens the same modal as the list; in an archived hub no button and "Pages are not restored while the hub is archived."
- Then the page as in the reader: title, its attachments by name as chips (no download), the text with its images and table of contents. A link in the text to a document shows as unavailable: a document of a deleted page is refused to everyone
- Beside it (`w-56`, left border), "Pages under it": the tree of the pages that would come back with it, each the reader may restore a link opening the same way, the others named in grey

### Needs attention (`/hubs/[hubId]/needs-attention`)
- Hub administrators only, from "Needs attention" (`report` icon) under the active hub in the sidebar, with the number of entries in a Tertiary badge; breadcrumbs Home / {hub} / Needs attention
- Heading "Needs attention" with one line under it: "Versions whose indexing failed, and versions the content scan holds. One taken off the list stays failed.", or, in an archived hub, "Nothing is tried again or taken off the list while the hub is archived."
- One bordered list (`divide-y`): per entry "[{file} on ]{page}, version {n}", the page a link to it; a `text-[12px]` line "Saved by {name} on {date}"; the reason (Body XS, Error); on the right the secondary small buttons "Try again" and "Take off the list", absent in an archived hub. Either takes the entry off the list; a refusal shows in the error banner. A held entry shows, in place of the reason, the "held by the scan" pill and each matched fragment in its passage (a quote, Body XS, the fragment a `mark` in Error on Error Container), with "Approve" and "Reject" in place of the failure's buttons; "Reject" opens the "Reject version" modal form: that the version never becomes current and the editor's next edit starts from the version before it, and the field "Note to the editor (optional)", up to 500 characters. With nothing to show: "Nothing needs attention."

### Gap report (`/hubs/[hubId]/gap-report`)
- Editors and hub administrators, from "Gap report" (`help` icon) under the active hub in the sidebar, after "Needs attention" and with no number; a viewer has no link and is sent back to the hub; breadcrumbs Home / {hub} / Gap report
- Heading "Gap report" with one line under it: "Questions asked here that the hub's content did not answer, the most asked first. Unrelated: nothing found relates to the question. Unanswered: what was found relates to it but does not answer it."
- Read only, the same in an archived hub. One bordered list (`divide-y`) of gaps, as the server orders them: per gap the question as last asked (`text-sm`, as written, wrapping) and a `text-[12px]` line with "Asked N times", the reason of the last asking in a pill (`bg-[#EAEDFF]`) and the day it was last asked, a date with no time. Nothing names who asked. With nothing to show: "No question asked here has ended “not found”."

### Question records (`/hubs/[hubId]/question-records`)
- Hub administrators only, from "Question records" (`forum` icon) under the active hub in the sidebar, after "Gap report"; anyone else has no link and is sent back to the hub; breadcrumbs Home / {hub} / Question records
- Heading "Question records" with one line under it saying what a record holds and that it never names who asked; beside it the secondary buttons "Export CSV" and "Export JSON", which download every record of the hub still kept; a refusal shows in the error banner
- Filters above the table: End (select, "All ends" first) and From / To (dates, both days included, UTC); a change goes back to the first page
- A table, newest first, 50 a page: Day (a date with no time), Question, End (with the reason of a "not found"), Model; a row opens to show the answer, the prompt version, the provider and whether it is on-premises or in the cloud, the three times, the tokens in and out, the passages found as "[n] {title}" with the version number and scores ("No longer exists" for a version gone), the passage numbers the answer named and the invented ones. Read only, the same in an archived hub. Nothing names who asked nor the chat session
- Under it "Page {p} of {n}, {total} records" and Previous / Next secondary buttons; "No question records." when nothing matches

### Wiki Editor (`/hubs/[hubId]/pages/[pageId]/edit`)
- Minimal top bar: `h-12`, back arrow, hub name, Cancel/Save/Close buttons
- Formatting toolbar: Bold, Italic, H1-H3, Lists, Blockquote, Code Block, Link, Attach (`p-1.5` icon buttons)
- Attach opens the "Attach File" dialog. A picked file whose name the page already has, in any letter case, is announced under it on Primary Container (Body XS, On Surface Variant): "This file will become version N of report.pdf."; after such an upload the dialog says "Uploaded as version N of Report.pdf." with a "Done" button. The dialog's button says "Upload & Insert", and the uploaded attachment is inserted at the cursor; when the picked file will become a new version of an attachment the content already shows or links, it says "Upload" instead, nothing is inserted, and the image or link already there shows the new version at once
- The Attach dialog, once a file of a type that is not searchable is picked, says "The assistant will not answer from this file." under it (Body XS, On Surface Variant, with an info icon in Secondary); when both apply, both notices show
- Single-pane Tiptap editor: `max-w-5xl`, 13px body, compact heading scale
- Footer: word count (no Draft badge — no publish workflow in backend)

### New Page (`/hubs/[hubId]/pages/new`)
- Title input with auto-slug generation
- Content textarea (markdown)
- Create / Cancel buttons
- Under the top bar, the line where the page will stand (`account_tree` icon, `text-[13px]`): "Under: <title>" or "Top of the hub", with a "Change" link-style button opening the page picker
- `?parent=<pageId>` (from "Add child page") puts the page under that page; without it, as from "New Page" in the sidebar, at the top of the hub

### Page picker (dialog)
- A form modal in which one picks a place in the hub: "Top of the hub" first, then the page tree, every place a radio button of one group (`text-[13px]`, `px-1.5 py-1`, hover `bg-[#EAEDFF]`), the tree scrolling within `max-h-[50vh]`
- The current place is chosen at first and marked "(current place)" (`text-[11px]`, muted); the path to it starts open
- Used by New Page ("Choose") and by Move page ("Move")

### Account settings: Two-step sign-in (dialog)
- Opened by the `phonelink_lock` icon button at the foot of the sidebar, next to "Change password"; a modal titled "Two-step sign-in" with a secondary "Close" button at the bottom
- Without an authenticator: the line "No authenticator is set up. Signing in asks for your password only.", a "Current password" field and a "Set up an authenticator" primary button; then the QR code, the secret, the "Code" field and "Confirm", and the recovery codes, as on Set up two-step sign-in. While the recovery codes show, the dialog closes only through "Done"
- With an authenticator: the line "An authenticator is set up. Signing in asks for a code from it after your password." and full-width buttons, one under another: "Move to another device", "New recovery codes", "Forget all browsers" (all secondary) and "Turn off" (destructive). "Turn off" is absent while two-step sign-in is required
- "Move to another device", "New recovery codes" and "Turn off" each replace the buttons with a note on what will happen, the fields "Current password" and "Code", and one primary button ("Continue", "Get new recovery codes", "Turn off the authenticator"). Moving goes on to the QR code of the new device; moving and new recovery codes end on the recovery codes
- "Forget all browsers" asks nothing and confirms in place: "Every browser asks for a code at your next sign-in."
- A refusal shows in the error banner above the fields

### Hub settings: Models (`/hubs/[hubId]/settings`)
- Hub administrators only, a card (`p-5`) headed "Models" with a line saying which models answer the hub's questions and scan its text, and turn it into searchable form
- A line (Body XS, Secondary) that the model policy and the embedding model were set when the hub was created and nobody changes them; then, in two columns, "Model policy" and "Embedding model" ("{name} ({provider})") as read-only fields, and the select "Answering model": "The installation's default (now {name})" first, then each model the hub may choose as "{name} ({provider}, on-premises|cloud)", sent at once. In an archived hub the select is disabled under the line "The models are not changed while the hub is archived."; a refusal shows in the error banner

### Admin: Two-step sign-in (`/admin/two-step-sign-in`)
- System administrators only, from "Two-step sign-in" (`security` icon) in the Admin group of the sidebar; breadcrumbs Home / Admin / Two-step sign-in
- One card (`max-w-md`, `p-6`) with a form: the select "Two-step sign-in requirement" ("Optional: each user decides", "Required of every user") with a hint under it; the checkbox "Let users have a browser remembered"; while it is ticked, the number field "Days a browser is remembered" (1 to 30) with a hint; a "Save" primary button
- After a save, one line per setting that changed, for example "Two-step sign-in is now required of every user." and "A browser is now remembered for 14 days."
- Errors in the banner above the form: "Enter a whole number of days from 1 to 30.", and, for a system administrator without an authenticator who chose Required, "Set up your own authenticator before requiring two-step sign-in of everyone."

### Admin: Period of restoring (`/admin/period-of-restoring`)
- System administrators only, from "Period of restoring" (`restore_from_trash` icon) in the Admin group of the sidebar; breadcrumbs Home / Admin / Period of restoring
- Heading "Period of restoring" with the line "For how many days a deleted page can be restored before it is gone for good."
- One card (`max-w-md`, `p-6`) with a form: the number field "Days a deleted page can be restored" (1 to 365) with the hint "From 1 to 365. A page deleted before a change keeps the date it was given."; a "Save" primary button. The period cannot be switched off
- After a save: "A page deleted from now on can be restored for {n} days."
- Errors in the banner above the form: "Enter a whole number of days from 1 to 365."
- Under it the heading "Question records" (`text-lg`) with the line "For how many days the wiki keeps the record of a question, whatever the asker does with their chat session.", and a second card of the same kind: the number field "Days a question record is kept" (1 to 3650) with the hint "From 1 to 3650. A record made before a change keeps the time it was given."; a "Save" primary button. After a save: "The record of a question asked from now on is kept for {n} days."; errors in its own banner: "Enter a whole number of days from 1 to 3650."

### Admin: Indexing (`/admin/indexing`)
- System administrators only, from "Indexing" (`manage_search` icon) in the Admin group of the sidebar; breadcrumbs Home / Admin / Indexing
- Heading "Indexing" with a line saying a delayed version is tried again on its own and can be tried now once the cause is repaired; beside it a "Try delayed work now" primary button. After a press: "{n} delayed versions tried again now."; a refusal shows in the error banner
- A table of every hub in the order of the hub directory: Hub, Waiting, Delayed (Error and semibold when not 0), Why (each reason with its count in brackets, one per line), Delayed since (the save of the oldest delayed version, as time ago), Rebuild ("{done} of {n} versions done" while one is in progress), Search ("Unavailable: passages wait for its embedding model", semibold, while the hub is without its embedding model) and Waiting for its embedding model ("{n} versions" current with no passages, which wait for it, counted apart from the rebuild and shown until they are indexed, after the model is back too); "—" where there is nothing. Numbers and causes only: no title, no attachment name, no text (ADR-0008)
- While a version has been delayed for longer than the installation's threshold (15 minutes by default), every system administrator sees above every screen a full-width link to this screen on Error Container: a `warning` icon, "Indexing has been delayed for longer than 15 minutes." and "See the indexing overview" (Body SM, Error). It is read again at each change of address and goes once nothing is delayed

### Admin: Security events (`/admin/security-events`)
- System administrators only, from "Security events" (`policy` icon) in the Admin group of the sidebar; breadcrumbs Home / Admin / Security events
- Filters above the table: Type, Hub, Person, Outcome (selects, "All ..." / "Everyone" first) and From / To (dates, both days included); a change goes back to the first page
- A table, newest first, 50 a page: When (local time), Type, Who (name, email on hover; the email given for someone without an account), Object, Hub, Outcome, Address, Details (short values only); "—" where there is nothing. Never a question, an answer or any text a user wrote
- Under it "Page {p} of {n}, {total} events" and Previous / Next secondary buttons; "No security events." when nothing matches

### Admin: Usage (`/admin/usage`)
- System administrators only, from "Usage" (`monitoring` icon) in the Admin group of the sidebar, after "Security events"; breadcrumbs Home / Admin / Usage
- Heading "Usage" with a line saying it counts questions and tokens in and out per hub and per person, the questions of deleted chat sessions and removed members included; From / To dates (both days included) pick the period, every record kept when neither is set
- "Today": tokens used today (UTC) against the daily budget per hub and the daily quota per person, with the share used and when the day ends; "No one asked today." when nobody did
- "Hubs": a table of every hub with Questions, Tokens in, Tokens out (numbers right-aligned). "People": per person their name, email and totals, then a row per hub they asked in; "No questions were asked in this period." when nobody did. Numbers and names only, never a question or an answer

### Admin: Users (`/admin/users`)
- The table of users has a column "Authenticator", reading "Set up" or "Not set up"
- In the "Action" column, before the edit button, an icon button "Reset authenticator" (`phonelink_erase`, red on hover), only on the row of another user who has an authenticator
- It opens the confirmation "Reset authenticator?", which says what the user loses and that they are told by email; "Reset authenticator" confirms, Cancel changes nothing, and the row then reads "Not set up"

---

## Responsive Behavior

- **Desktop (>1024px):** Full sidebar, TOC visible, multi-column grids
- **Tablet (768–1024px):** Collapsible sidebar, no TOC, 2-column grids
- **Mobile (<768px):** Hidden sidebar (hamburger menu), single-column, reduced padding to 16px
- Editor on mobile: stacked panes (tab between edit/preview) instead of side-by-side

---

## Motion

- Button hover: 200ms opacity transition
- Button active: 100ms scale(0.98)
- Sidebar collapse: 250ms ease
- Input focus: 150ms ring transition
- Page transitions: subtle fade-in (200ms)
- Loading spinner: continuous 1s rotation
