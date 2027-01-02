# Web UX research: tax practice, notice management and litigation drafting

Research notes for the F-74 web frontend (branch
`feature/74_extensible_web_frontend`), dated 2027-01-01. The goal was to look at
how established tax, notice-management and litigation-drafting products lay out
their pages, tables, client records and split-screen editors, and to bring the
useful ideas into the browser interface without the constraints of the PyQt6
desktop screens.

## Patterns reviewed

### Tax practice and notice management

Reviewed public product tours and help pages across tax practice management,
GST notice tracking and general matter-management tools. The notes below keep
only the reusable interface patterns, without naming or linking any product.

Common patterns observed:

1. **One clickable summary row** at the top (open work, overdue, due this
   week, hearings, fees outstanding) that filters the main list instead of
   opening separate reports.
2. **Action-first queues** that sort open notices by deadline and show an
   overdue/due-soon/fresh label before the full record.
3. **Master-detail tables** with sortable column headers, a persistent side
   panel for the selected row, and a timeline/history underneath the summary.
4. **Month calendar** for deadlines with colour by event type, a selected-day
   list and an export to the user's own calendar.
5. **Matter-centric fee tracking** showing agreed, billed, received and
   outstanding amounts in the same place as linked cases.
6. **Client search and filters** that stay visible above the table, with clear
   empty states and plain-language validation.

### Litigation drafting and review

Reviewed public feature pages and help content for Indian litigation drafting,
document workspace and review tools, along with long-standing word-processor
review conventions, as baseline expectations for any web editor. Product names
and links are deliberately omitted.

Common patterns observed:

1. **Three-pane split view**: document navigator on the left, editor in the
   centre with a live preview beside it, and a context panel on the right.
2. **Resizable dividers and view toggles** (split, editor only, preview only)
   so staff can choose how much of each pane to see.
3. **Case context beside the draft**: linked case, client, PAN, assessment
   year, notices, deadlines, hearings and history, with one-click insertion.
4. **Template gallery and standard clause library** (prayers, grounds,
   verifications) with merge fields such as `{{client_name}}` and `{{pan}}`.
5. **Autosave, snapshots and restore**, plus export to Markdown/HTML/print.
6. **Pre-filing checks and quick fixes**: unresolved merge fields, bracketed
   placeholders, missing verification/date, linked-case deadline warnings, and
   one-click jump to the field or insertion of a missing clause.
7. **Deterministic local checks** rather than claiming legal advice or
   unverifiable AI output.

## GitHub issue research

- [`dkbholusaria/AayDocCapio#129`](https://github.com/dkbholusaria/AayDocCapio/issues/129)
  - reviewed e-Proceedings / GST / Litigation mockup
  (`docs/eproc_gst_litigation_mockup.html` in the repository). It established
  the cross-module hub with KPI cards, tabs for Dashboard / Calendar / Matters /
  Tribunals, a master-detail layout and a side panel.
- [`dkbholusaria/AayDocCapio#131`](https://github.com/dkbholusaria/AayDocCapio/issues/131)
  - F-131 Litigation drafting workspace epic. Phases #151-#162 cover the shell
    and editor, autosave/snapshots, templates and sections, numbering and cross
    references, grounded assistant chat, precedents, bundle/annexures/export,
    review/redline/redaction/citation checks, search and backup. The web
    workspace implements the self-contained first slice: split editor/preview,
    templates, standards, case context, autosave, snapshots, local checklist
    and export.
- Fork issues used as requirements input:
  - `test2a/AayDocCapio#26` - unified litigation hub across modules.
  - `test2a/AayDocCapio#40` - KPIs, timeline and history.
  - `test2a/AayDocCapio#47` - sortable tables and filters.
  - `test2a/AayDocCapio#45` - month calendar, selected-day details and ICS.
  - `test2a/AayDocCapio#46` - tribunal case states and actions.
  - `test2a/AayDocCapio#44` - e-Proceedings and GST proceedings workspaces.
  - `test2a/AayDocCapio#59`, `#64`, `#70` - client/matter linking, fee
    tracking and notice download shortcuts.

## What was implemented in the web view

### Litigation hub (`/litigation`)

- Eight clickable KPI cards: total cases, open, overdue, due in 7 days,
  upcoming hearings, closed, linked matters and fee outstanding. Clicking a case
  KPI filters the table; linked matters and fee outstanding open the Matters
  tab. A one-line breakdown by module, under appeal, matters and ignored follows.
- Tabs for **Dashboard**, **Calendar**, **Matters** and **Tribunals**.
- Dashboard: sortable master-detail table (Module, Client, Type, Issued, Reply
  due, Status, Urgency, Case), with a side panel showing case detail, next
  milestone, actions (open case in e-Proceedings/GST/Litigation, close/reopen,
  ignore/unignore, mark replied, link to matter, add hearing date, add note),
  timeline and history. Below/next to it are a **Next hearing** focus card
  with a relative countdown and case shortcut, Next 7 days with
  Today/Tomorrow/In Nd labels, Portfolio mix and Matters with fee exposure.
- Calendar: Monday-first month grid with reply, hearing and limitation colours,
  previous/today/next controls, selected-day event list, ignore/restore deadline
  actions, summary counts and a `.ics` download. The ICS export masks client
  names by default and only includes them when requested explicitly.
- Matters: searchable matter list with agreed, billed, received and outstanding
  cards, linked cases, add/edit/delete matter, and a fee/billing/reimbursement
  ledger with add and delete.
- Tribunals: ITAT, GSTAT and CESTAT cases with the same detail and action panel.
- Backend additions in `server/routers/litigation.py` expose unified cases and
  events from `core.litigation.adapters.collect_all` (no Qt), KPI/breakdown
  values, case state/replied/event-ignore/link actions, matter and fee CRUD and
  the ICS endpoint.

### Drafting workspace (`/litigation/drafting`)

- Focused three-pane workspace: a compact drafts library on the left, a
  document editor with optional preview in the centre, and one collapsible
  right panel with **AI helper** and **Case** tabs. The writing surface comes
  first; tools that are only occasionally needed are behind menus or toggles.
- Editor: title, linked-context chips, compact formatting bar with find/replace
  behind a toggle, Editor / Split / Preview modes, word/character count, Save
  and Export in the header, and a Draft actions menu for versions/snapshots,
  duplicate, print and two-step delete. Markdown is rendered as React elements
  with no raw HTML injection.
- Templates belong to creation, not writing: New draft opens a dialog with
  **Blank draft** and compact starting formats (reply to show cause notice,
  grounds for CIT(A) and ITAT, stay application, written submissions, synopsis
  and list of dates, condonation of delay, rectification) that fill merge fields
  server-side from the linked case. There is no permanent template gallery or
  Standards tab while drafting.
- Case panel: one Linked case selector (no separate matter selector), compact
  summary with Open case, Insert case summary and Insert list of dates, linked
  client documents grouped by folder with download links, and collapsed Events,
  History, Hearings and Add note sections.
- AI helper panel: when an agent is configured in Settings it shows the model,
  quick prompts, conversation and Insert at cursor / Copy for replies; when
  off it links to Settings. Prompts include the current draft, linked case and
  linked client documents; replies are suggestions to review, not legal advice.
- Pre-filing checks live behind the header **Before you file** button: local
  readiness summary, unresolved `{{merge}}` and `[bracket]` fields with
  jump-to-field selection, verification and filing-date checks with one-click
  verification clause insert, linked-case deadline warning, empty content/title/
  case-link checks and save-state warning.
- Backend additions in `server/routers/drafting.py` store drafts and snapshots
  in the vault setting `web_drafting`, expose linked context and AI assist
  endpoints, and keep all endpoints session-gated with CSRF on mutations.
  Drafts contain no passwords or dates of birth.

### Related gap-fix pages delivered in the same pass

- `/income-tax/proceedings` - Income Tax e-Proceedings workspace with
  clickable KPIs (`?kpi=`), a deadline-sorted action queue of unreplied notices,
  case due badges, case search/filter, documents with safe download links,
  appeals, limitations and close/reopen. Supports `?case=` preselection from
  the Litigation hub; the deep link is applied once so selecting another case
  afterwards works normally.
- `/gst/proceedings` - GST notices and orders workspace with clickable KPIs
  (`?kpi=`), a deadline-sorted action queue of unreplied notices, case due
  badges, notice types, linked chains, documents, timeline, limitations and
  close/reopen/mark replied. Supports `?case=` preselection.
- `/income-tax/computation` - Computation of Income from saved ITR JSON, 26AS
  and AIS with Parts A/B/C, gaps and Excel download.
- GST full-year preview combines saved periods for one return type.

## Deliberately left for later

- Precedent search, tracked-change redlining and citation verification from
  later F-131 phases. The drafting helper is optional and off by default; when
  enabled, prompts go only to the endpoint configured in Settings.
- Live portal fetch actions beyond the existing download presets, and TDS/TCS
  challan generation, remain in the desktop app.
- ICS export is all-day and deliberately omits client identity by default.
- Styling and layout are not tied to the PyQt6 desktop screens; the desktop app
  is unchanged.
