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

---

## Page Patterns

### Login (`/login`)
- Email + password fields
- Password visibility toggle (eye icon)
- "Sign in" primary button with arrow_forward icon
- "Forgot password?" link under the password field, to `/forgot-password`
- During a lockout the error banner reads "Too many sign-in attempts. Please try again in 15 minutes, or get an email with a link to sign in sooner.", with a secondary "Email me a link" button under it. The button sends the address in the form; after a press it rests for a minute and the page confirms, the same whatever the address: "If this address has an account, we've sent a link to it."
- Reached from an unlock link, the page shows the note "You can sign in again." above the form; reached from a password reset, "Your password was changed. You can sign in now."
- Footer links: Help Center, Contact Support, Terms

### Accept invitation (`/accept-invitation?token=...`)
- Reached from the link in an invitation email, without a session; the same card as Login
- Full name + password fields, password visibility toggle
- The password requirements listed under the field and checked as the person types
- "Accept invitation" primary button; on success the person is signed in and lands on the dashboard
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

### Hub Dashboard (`/hubs/[hubId]`)
- Top header: `h-12`, breadcrumbs + New Page button (no Search — no search endpoint)
- Welcome card: `p-4` with hub description
- Page grid: compact cards (`p-3`, 2–3 columns) with title, snippet, updated date

### Wiki Reader (`/hubs/[hubId]/pages/[pageId]`)
- Top bar: `h-12`, breadcrumbs + Edit button only (no Bookmark/More — no backend support)
- Page title (h1, `text-2xl`)
- Metadata line: last updated time, author, version history dropdown (`text-[13px]`)
- HTML rendered content: `max-w-5xl`, 13px body, compact heading scale
- Auto-generated TOC sidebar (right, `w-48`) on large screens
- Footer: minimal — just copyright or nothing (no likes/share/views — no backend support)

### Wiki Editor (`/hubs/[hubId]/pages/[pageId]/edit`)
- Minimal top bar: `h-12`, back arrow, hub name, Cancel/Save/Close buttons
- Formatting toolbar: Bold, Italic, H1-H3, Lists, Blockquote, Code Block, Link, Attach (`p-1.5` icon buttons)
- Single-pane Tiptap editor: `max-w-5xl`, 13px body, compact heading scale
- Footer: word count (no Draft badge — no publish workflow in backend)

### New Page (`/hubs/[hubId]/pages/new`)
- Title input with auto-slug generation
- Content textarea (markdown)
- Create / Cancel buttons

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
