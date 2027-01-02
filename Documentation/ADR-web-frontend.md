# ADR: Local Web Frontend on the LAN (F-74)

- **Date:** 2027-01-01
- **Status:** Accepted — Phases 0, 1, 2, 3 and 4 implemented, plus the web UX
  refresh for e-Proceedings, Computation, GST proceedings, the litigation
  workbench and the drafting workspace. Plan:
  `PlansofThisProject/F-74_extensible_web_frontend.md`.
- **Issue:** [#74](https://github.com/test2a/AayDocCapio/issues/74)

## Context

The desktop app is a single PyQt6 process with a mature, Qt-free automation
layer (`automation/`, `vault.py`, `core/`). Staff want to use AayDocCapio from a
laptop, tablet or phone on the same local network without replacing the desktop
app. The existing codebase has no HTTP server or browser UI.

Requirements, phasing and test gates are recorded in the plan. This ADR records
the decisions that are hardest to change and the security trade-offs.

## Decisions

### D1 — Frontend stack: React + TypeScript + Vite + Tailwind + shadcn/ui

React with TypeScript strict mode, Vite, Tailwind CSS and shadcn/ui-style
components on Radix primitives. TanStack Query handles server state, React
Router handles routes, Zustand holds small UI state, and Lucide supplies icons.
The stack has a large component ecosystem for the workspace screens in
Phases 2–4, and every direct dependency uses an accepted permissive licence.

### D2 — LAN access: open on the LAN by default, optional access token

The discovery plan recommended a shared access token as the default. During
planning the product owner chose **open on the LAN** for everyday ease of use.
The implementation therefore:

- defaults `web_access_mode` to `"open"` and shows a clear warning in the
  desktop Settings page and log whenever the server is reachable on the LAN;
- still implements the shared-token gate (`web_access_mode = "token"`): a
  machine-generated token is stored encrypted in the vault
  (`web_access_token_enc`), verified with a constant-time compare, exchanged
  for a signed HttpOnly `SameSite=Strict` session cookie, rate-limited after
  failed attempts, and never returned by the browser API;
- offers "This device only (127.0.0.1)" as a one-click bind mode.

**Risk accepted:** with open access, anyone who can reach the bound address on
the network can view the client vault and use the web interface. APIs never
return stored passwords, DOB or the access token, but `GET
/api/clients/export` returns the client export workbook including decrypted
passwords (mirroring the desktop export), so anyone with open access can also
download client credentials. Staff should use the access token or loopback mode
on untrusted networks. This decision can be reversed in desktop Settings
without a data migration.

### D3 — Build order: Phase 0 skeleton, then Phase 1 clients and downloads

Phase 0 delivered the walking skeleton: in-process server, bind/port settings,
login gate, static SPA, dashboard shell, registry stub and tests. Phase 1 built
Clients (list/add/edit/delete, import/export, template) and live Downloads
(queue, stop, SSE progress and logs) on the shared job runner. Phase 2 added
the Documents page and safe server-side file API (browse, download, zip,
26AS/AIS conversions). Phase 3 added the Income Tax, GST, TDS, Litigation &
Drafting, Mail Docs, Activity Log and Help workspaces with their session-gated
APIs (see D8). Phase 4 added editable per-profile dashboard layouts, local
plugin discovery and the sample plugin. The UX refresh (see D9) added the
remaining desktop-parity web workspaces and the litigation/drafting discovery
from online research and GitHub issues #129 and #131.

### D4 — Commit the built frontend (`web/dist`)

`web/dist` is committed so `python app.py` from a source checkout and packaged
builds need no Node runtime. CI rebuilds the frontend, runs tests and fails if
the committed build is stale. `node_modules` is ignored.

### D5 — Shared Qt-free job layer and per-job browser runner

Phase 1 extracted the batch execution out of `app.py` into Qt-free modules so
desktop and web run the same code:

- **`core/batch_runner.py` + `core/years.py`** — `run_batch()` with
  `BatchHooks` performs portal login, document-type handlers in the same order,
  a single transient-error retry pass, terminal status persistence
  (`vault.record_download`), log-history recording (`core/log_history.py`) and
  collection of 26AS TXT results. The desktop adapter in `app.py` supplies its
  Qt/PAN-keyed callbacks; the web runner supplies target-aware callbacks so
  GST-only clients sharing an empty PAN stay distinct. Status strings remain
  identical across both UIs.
- **`core/automation_gate.py`** — one process-wide `AUTOMATION_GATE`
  (token-based acquire/release) ensures only one browser batch runs at a time
  across desktop and web. Its holder label appears in the "already running"
  message; the desktop refuses to start while a web job holds the gate, and a
  queued web job waits and reports that it will start when the gate is free.
  The gate is always released in `finally`, including on failure or stop.
- **`core/vault_lock.py`** — a process-wide per-vault-path re-entrant lock
  (`vault_lock(path)`) shared by every `VaultManager` instance for the same
  vault file. It serialises public vault read-modify-write operations across
  the desktop UI, web API handlers and the job worker so concurrent writes
  cannot lose updates.
- **`core/jobs.py` (`JobQueue`)** — one daemon FIFO worker thread
  (`aaydoc-job-worker`) runs one job at a time and waits for the automation
  gate when the desktop holds it. A job tracks per-client/year rows, logs,
  progress, a cancellation event and a monotonically increasing per-job `seq`.
  Retained events support SSE resume (`Last-Event-ID` or `?since=<seq>`) with a
  fresh snapshot fallback when the cursor is older than the buffer. Recent
  history (up to 50 jobs, last 200 logs each, no credentials) is persisted to
  `web_jobs.json` next to the vault; non-terminal records reload as `stopped`
  after a server restart. `server/runtime.py` creates the queue on the server's
  asyncio loop so `stop()` can cancel the running asyncio task, and
  `shutdown()` stops queued jobs when the web server stops.
- **`server/job_runner.py`** — resolves selected clients, years and document
  types fresh from the vault/config, creates a fresh `BrowserManager()` per
  job and runs it headless (`interactive=False`, `warmup=True`), with
  `BatchHooks` callbacks updating job rows/logs through the queue. It never
  exposes local file paths in rows or events, masks PANs and redacts
  secret-like `password`/`dob`/`token`/`secret` values in every logged line
  (`_safe_log_line`), and runs best-effort post-batch 26AS TXT conversion like
  the desktop. Job params reference client ids only; credentials stay in the
  vault.

### D6 — Phase 2: files stay on the server; browser downloads copies safely

Downloaded files are not moved into the browser or a web upload store. They
stay in the configured server download folder (`download_root_dir` vault
setting or the default download folder) and the browser lists metadata and
fetches copies.

- `core/files.py` owns all file access. A client's folders are resolved from
  the vault record (PAN / GST username / TDS username / TAN and safe folder
  names), matching the desktop folder layout. Only folders and files inside
  that client's own folders are listed or served.
- Requests reject `..`, absolute and drive paths, NUL bytes, and paths that
  resolve outside the client folder. Every path component is also checked for
  symlinks and Windows junctions/reparse points; folder walks do not follow
  links.
- Single-file downloads use `FileResponse` with an attachment filename and
  guessed MIME type. Zip downloads are built in a temporary file and removed
  after the response with a background cleanup task (and on build errors).
- 26AS TXT to Excel/HTML and AIS JSON to Excel conversions run server-side.
  The AIS converter receives the client's PAN and DOB from the vault in memory
  and never returns them in the API response; missing PAN/DOB returns `400`.
  `POST /api/files/convert` is a mutating request, so it requires the
  `X-Requested-With: AayDocCapioWeb` header.
- File API errors return plain messages with `400`/`404`; local paths are not
  exposed in responses or logs beyond the requested relative file name.

### D7 — Phase 4: plugin registry and per-profile dashboard layout

- `server/registry.py` registers built-in navigation (Dashboard, Clients,
  Income Tax, GST, TDS, Litigation, Mail Docs, Activity Log, Help, Settings)
  and widgets, then discovers local plugin
  folders under `plugins/` (`__init__.py` or `plugin.py`, names not starting
  with `_` or `.`). Enabled plugins come from the vault setting `web_plugins`
  (list or comma-separated ids, default empty/off). Each plugin exposes
  `register(api)` with `add_nav`, `add_widget` and `add_router` (plus short
  aliases). A missing or broken plugin is logged and skipped so it cannot stop
  the server. Plugin routers are mounted with the same session authentication
  dependency as core `/api/*` routes. Plugins are trusted local Python code;
  enabling one is an explicit administrator choice in desktop Settings or the
  vault setting.
- Widget manifests are declarative (`id, title, description, kind,
  defaultSize, minSize, order`, optional `dataEndpoint`, `configSchema`,
  `permissions`, `plugin`), and nav entries may carry `dataEndpoint` and
  `plugin`. The frontend generic renderer fetches a widget or page
  `dataEndpoint` returning `{markdown, items}` or `{value, hint}`, so a plugin
  adds a page/widget without editing core frontend files or rebuilding.
- Dashboard layout is stored per profile in `web_preferences.json` via
  `PUT /api/preferences` (`dashboard: {widgets: [{id, w, h, order, hidden}]}`)
  and returned by `GET /api/preferences`. `server/prefs.py` validates the
  shape (at most 60 unique widget ids) and clamps width 1–3, height 1–4 and
  order 0–9999. The frontend merges saved entries with the registry, skips
  unknown ids, and supports move (drag or up/down), resize, hide/remove,
  re-add and reset in edit mode. The layout is a preference, not an
  authorisation boundary.
- `plugins/sample_notice/` is the documented example (nav `/sample-notice`,
  endpoint `/api/plugins/sample_notice/notice`, widget
  `sample-plugin-notice`), off by default and enabled by the desktop Settings
  checkbox or `web_plugins`.

### D8 — Phase 3 workspace APIs and desktop-only limits

Phase 3 exposes the remaining workspaces through dedicated routers under
`server/routers/` (`tax.py`, `gst.py`, `litigation.py`, `mail.py`,
`activity.py`, shared helpers in `_deps.py`). The UX refresh adds
`proceedings.py`, `computation.py` and `drafting.py`. All endpoints require a session
and mutating calls require the CSRF header. The web workspaces show saved or
vault data and start new downloads through the Downloads tab inside each tax
workspace; they do not duplicate desktop-only portal actions.

- **Income Tax (`tax.py`)** — `GET /api/income-tax/return-status?year=` reads
  saved return status rows from the vault (`years`, `rows` with PAN, client id,
  name, year, status/dates, acknowledgment number, sections and refund status).
  `GET /api/income-tax/challans` and `GET /api/tds/challans` list saved challans
  from `automation.challan_index.scan_saved_challans`; their download endpoints
  accept only a validated relative path under the download root and a file that
  is currently in the challan index for the matching type (traversal, absolute/
  drive paths, NUL bytes and link-like components are rejected). The page links
  to the Income Tax Downloads tab presets (`26as`, `filed_returns`, `ais_tis`,
  `e_proceedings`, `challans`, `filed_forms`; `tds_challans` for TDS). The
  e-Proceedings workspace (`proceedings.py`, `/api/income-tax/proceedings`) and
  Computation of Income (`computation.py`, `/api/income-tax/computation`) show
  saved cases and build Part A/B/C computations with Excel download. Downloaded
  files can also be browsed in Documents. Generating new TDS/TCS challans
  remains desktop-only.
- **GST (`gst.py`)** — `GET /api/gst/overview?client_id=&fy=` returns stored
  returns, ledger windows, report specs, FY choices and GSTINs for a client
  under the configured download root. `GET /api/gst/returns/preview` parses
  tables for one stored return. `GET /api/gst/file` serves only a file inside
  the selected client's folder after rejecting `..`, absolute/drive paths, NUL
  bytes, symlinks and Windows junctions/reparse points.
  `GET /api/gst/reconciliation/download` builds a report workbook from stored
  returns and returns `GST-Reconciliation-{code}-{fy}.xlsx`; because
  `core.gst_reports.workbook.save_report_workbook` writes under a client
  directory, the web route saves into a temporary folder and removes it with a
  background cleanup task after the response. Reports need the required
  returns downloaded first. The page links to the GST Downloads tab preset
  (`gst_proceedings`) and the GST Documents tab. `GET /api/gst/returns/preview-year` combines saved
  periods for a full-year preview, and `proceedings.py` exposes
  `/api/gst/proceedings` with whitelisted document downloads and
  close/reopen/replied actions.
- **Litigation (`litigation.py`)** — `GET /api/litigation` returns the vault
  store data plus unified `cases`/`events` from the Qt-free
  `core.litigation.adapters.collect_all`, KPI and breakdown values and per-case
  fee totals. Matter/fee CRUD, case state (close/reopen/ignore), mark replied,
  event ignore/restore, case-to-matter linking, hearings, notes and an
  all-day `.ics` export are session-gated with CSRF on mutations. The ICS
  export omits client names unless `include_client=1`. The UI implements the
  research-derived hub (see D9).
- **Mail Docs (`mail.py`)** — `GET /api/mail/options` returns enabled years,
  template names/subjects, active template, firm name and a boolean
  `smtp_configured`; it never returns SMTP host, username, password or other
  email settings. `POST /api/mail/scan` uses the server download root and vault
  clients to find attachments for a year and returns client ids, PAN, name,
  email, cc, `has_email` and attachment names/sizes (no paths).
  `POST /api/mail/send` re-scans attachments server-side, requires SMTP to be
  configured under Settings > Email (web page or desktop app), uses the active
  template and calls `automation.emailer.send_batch`; it returns per-client
  sent/failed results and records the send in the email log. The UI warns when
  SMTP is missing, links to Settings > Email and still allows scanning. SMTP
  settings, passwords, templates and the active template are editable from the
  web Settings page through `/api/settings/email`, with write-only secrets.
- **Activity Log (`activity.py`)** — `GET /api/activity?limit=200` returns the
  tail of the email log and recent job summaries. Email log lines are masked
  (PAN first three characters plus `XXXXXXX`) and `password`/`token` values are
  replaced with `[hidden]` before returning.
- **Help** — static web help sections plus an About card using `/api/health`
  for version, sign-in mode and LAN state.
- **Default page** — `server/prefs.py` accepts every built-in page path,
  including the new workspaces, as a profile default page.
- **Desktop-only limits** — live portal fetches (including return-status
  checks and GST/e-Proceedings downloads beyond the existing download handlers),
  TDS/TCS challan generation, Google OAuth sign-in and backup restore stay in
  the desktop app; the web starts download jobs through Downloads presets,
  displays saved/vault data and manages the remaining shared settings (see D10).

### D9 — Web UX refresh: litigation hub and drafting workspace not tied to Qt

The web view is a distinct browser experience and is not constrained by the
PyQt6 desktop layouts. Online research into tax practice management and
litigation drafting tools, plus GitHub issues #129 (reviewed mockup) and #131
(F-131 drafting phases), drove these choices (details in
`Documentation/WEB_UX_RESEARCH.md`):

- **Litigation hub** — eight clickable KPI cards, a master-detail sortable
  table, a side panel with timeline/history/actions, a Monday-first month
  calendar with ignore/restore and ICS export, matter fee cards and ledger,
  and a tribunal tab. Data comes from the existing Qt-free litigation adapters
  and store; no desktop widgets are imported.
- **Drafting workspace** — a three-pane workspace with a compact drafts
  library, focused Markdown editor with live React-rendered preview (no raw
  HTML injection), autosave/snapshots/restore, local pre-filing checks,
  linked-case context/documents and Markdown/HTML/print export. Templates are
  used only when creating a draft (New draft dialog), not shown while writing;
  the old Standards tab was removed. Drafts live in vault setting
  `web_drafting` plain Markdown/JSON and never include passwords or DOB. The
  optional AI helper (configured in Settings) is described in D16; advanced
  precedent search, redlining and citation verification from later F-131
  phases stay out of scope and the UI does not claim legal advice.
- **Proceedings and Computation** — e-Proceedings and GST proceedings reuse
  the Qt-free model builders and strict file whitelists; Computation builds on
  the existing computation core. Case links from the hub pass `?case=` to the
  proceedings pages for preselection.
- **Security** — all new endpoints require a session, all mutations require
  the CSRF header, file endpoints reject traversal/absolute/drive/NUL/link-like
  paths against a case whitelist, and no server paths, secrets or DOB appear in
  responses.

### D10 — Settings parity on the web Settings page

The web Settings page exposes the shared vault and desktop Settings sections
through a session-gated `/api/settings` router (`server/routers/settings.py`):

- **Sections** — Profile & appearance (per-profile display name, theme, default
  page), General (desktop toggles + server output folder), Years & groups
  (`assessment_years.json` and client groups), Web & plugins (enabled, port,
  bind mode, sign-in mode, plugin list, current addresses, loaded plugins),
  AI helper (optional provider, model, base URL, write-only API key, standing
  instructions and connection test), Email (SMTP fields, write-only password,
  templates and active template), Auto-fetch (schedule, scope, pacing, backoff
  and module toggles, clear password warnings), Calendar (CalDAV, ntfy and
  Google Calendar fields), Backup (destination, schedule, limits, inclusions
  and encryption flag) and About (version, sign-in mode, shortcuts). The layout
  uses section navigation with `?section=` deep links so the page stays
  scannable on desktop and mobile.
- **Secrets and privacy** — responses are whitelisted; SMTP/CalDAV/ntfy/Google
  secrets, the AI API key and encrypted fields are never returned (only
  `has_*` booleans). Blank/omitted secrets keep the stored value; explicit
  clear flags remove it. Client passwords/DOB remain excluded. Absolute server
  paths (output folder, backup destination) and backup error messages are never
  returned; the output folder must be an existing absolute directory and backup
  extra include/exclude paths must be safe relative paths.
- **Server controls** — port, bind mode, access mode, enabled state and plugin
  list are saved to the shared vault, but the running Uvicorn server only reads
  them at start, so the page tells the user to restart the desktop app. Enabling
  token mode prepares the encrypted access token, but the token itself remains
  visible only in the desktop app (the settings API never returns it).
- **Desktop-only remainder** — the desktop keyboard shortcut editor, output
  folder chooser dialog, Google OAuth browser flow and backup restore wizard
  remain desktop UI; the corresponding values are editable on the web where
  practical (the output folder accepts a server-local absolute path).

### D11 - Tax workspace tabs for downloads and documents, clickable dashboard KPIs

Downloads and Documents are no longer top-level sidebar destinations. The
sidebar now lists Dashboard, Clients, Income Tax, GST, TDS, Litigation, Mail
Docs, Activity Log, Help and Settings, with the Clients group renamed Clients &
mail. Each tax workspace owns its relevant document workflow:

- **Income Tax** has Overview, Downloads and Documents tabs. Its Downloads tab
  lists `26as`, `request_ais`, `ais_tis`, `filed_returns`, `filed_forms`,
  `challans` and `e_proceedings`; recent jobs are filtered to those document
  types. Quick links use `/income-tax?tab=downloads&docType=...` and
  `/income-tax?tab=documents`.
- **GST** has Returns, Ledgers, Reconciliation, Downloads and Documents tabs.
  Its Downloads tab lists `gst_proceedings`; quick links use `/gst?tab=downloads`
  and `/gst?tab=documents`.
- **TDS** has Overview, Downloads and Documents tabs. Its Downloads tab lists
  `tds_challans`; quick links use `/tds?tab=downloads` and
  `/tds?tab=documents`.

The reusable `DownloadsWorkspace` and `DocumentsWorkspace` components keep the
existing APIs and safety checks. `useWorkspaceTab` stores the active tab in
`?tab=` and clears one-off `docType` presets when the user switches tabs. The
old `/downloads` and `/documents` routes remain for bookmarks and saved default
pages, but are not shown in navigation; `/api/nav` no longer returns those
items. Dashboard KPI cards are links: Clients to `/clients`, Active/Queued jobs
to `/activity`, and Open cases, Due in 7 days, Overdue cases, Linked matters and
Fee outstanding to `/litigation?kpi=...`; Litigation reads `?kpi=` to apply the
same filter or open the Matters tab.

### D12 - Standalone server entry point, GST job login and live return-status checks

The web backend can run without PyQt6 through `python -m server` (or the
convenience launcher `python run_web.py`). `server/__main__.py` reuses
`WebServerController` and `BackendRuntime`, applies optional per-run CLI
overrides (`--port`, `--bind`, `--access`, `--force`) through
`settings_override` without rewriting the vault, and exposes `--show-token`
and `--rotate-token`. Only Qt-free modules are imported, so the same server
can be hosted on a machine where the desktop app is not running; the vault,
download output and settings remain shared.

Shared batch jobs now distinguish GST-only runs: `core/batch_runner.py` accepts
optional `login_gst`/`logout_gst` hooks, skips the Income Tax warmup path for
GST jobs, passes the client output folder to the GST handler, and uses PAN or
GST username for folder identity. `server/job_runner.py` wires the headless GST
login/logout, and `/api/jobs` rejects mixing `gst_proceedings` with other
document types and checks GST/TDS credentials before starting those jobs.

The Income Tax workspace can start live ITR processing-status checks through
`POST /api/income-tax/return-status/check`. The job runs in the shared queue as
kind `return_status`, uses headless ITD login/logout, calls
`automation.return_status.check_return_status`, stores the result with the
existing vault history fields, and streams masked progress through the normal
job events. `GET /api/income-tax/return-status` now also returns
`year_options` and the stored status flags.

### D13 - Settings side-effect actions on the web (email, calendar, backup, restart)

The web Settings page performs the desktop Settings actions through
session-gated, CSRF-protected endpoints in `server/routers/settings.py`:

- **Email** can send a test message with current form values, export settings
  and templates as JSON (saved SMTP password portable-encrypted, never
  plaintext) and import a selective/complete JSON body, merging templates by
  name.
- **Calendar** can test/create a CalDAV calendar, send an ntfy test, run Sync
  now across CalDAV/Google/ntfy (saving event maps and statuses), and connect
  Google Calendar from the browser. Google connect starts the existing
  loopback OAuth helper; same-machine browsers complete via status polling,
  while remote browsers can paste the failed localhost callback URL and the
  server exchanges the code with the stored PKCE verifier. Tokens remain
  server-side and are never returned.
- **Backup** can run incremental/full snapshots, list the repository, verify
  the newest archive, preview/apply retention purges, and preview/restore a
  snapshot with a mandatory pre-restore safety backup. Backup and restore wait
  for active jobs and refuse encrypted repositories (no stored password).
  Responses omit absolute server paths and sanitize error text.
- **Web and plugins** can restart the in-process server through a callback set
  by `WebServerController` (`restart()` stops and starts the server under the
  controller lock). The endpoint schedules the restart after the response so
  the browser receives the message first; sessions are cleared on restart. The
  access token is still never returned by the API; desktop Settings or
  `python -m server --show-token/--rotate-token` reads or rotates it.

### D14 - Help manual and update check without Qt

`server/routers/system_help.py` exposes the self-contained user manual HTML
generated by the Qt-free `ui.user_manual` module at `/api/help/manual` and an
authenticated `/api/system/updates` endpoint that wraps `updater.check_for_update`
with a bounded wait. The web Help page links the manual, the GitHub issue
templates and the update check. The SMTP help page still imports desktop-only
Qt modules, so it remains a desktop page for now.

### D15 - Triage-first proceedings and pre-filing drafting pass

A focused UX pass applies generic notice-management, hearing-tracking and
drafting patterns without tying the UI to any third-party product:

- **Notice triage** — `web/src/lib/notice-triage.ts` holds pure date parsing,
  KPI predicates matching the backend definitions and deadline-sorted action
  queue builders for Income Tax e-Proceedings and GST notices. Both pages make
  their KPI cards clickable (URL-backed `?kpi=`), show an **Action queue** of
  unreplied notices (shared `NoticeActionQueue` component, five visible rows
  with show-all), add due/overdue badges to case rows and open a queued case
  directly in its detail workspace. `?case=` deep links are applied once so
  the user can still select other cases after arriving from the hub.
- **Hearing focus** — the Litigation dashboard adds a **Next hearing** card
  with relative countdown and an Open case shortcut, and Next 7 days rows show
  Today/Tomorrow/In Nd cues.
- **Pre-filing checks** — the Drafting Checklist shows a local readiness
  summary with warning count, unresolved `{{merge}}` and `[bracket]` fields
  with jump-to-field buttons (focus + select in the editor), verification and
  filing-date checks with one-click verification clause insert, linked-case
  deadline warning and save-state check. Placeholders/brackets remain
  deterministic local checks, not legal advice or AI.
- **Privacy of research notes** — `Documentation/WEB_UX_RESEARCH.md` keeps only
  generic patterns and deliberately omits third-party product names and links.

### D16 - Focused drafting workspace and configurable AI helper

The Litigation Drafting page was simplified around writing instead of showing
every tool at once:

- **Editor-first layout** — left drafts library, centre document editor and a
  single collapsible right panel with **AI helper** and **Case** tabs.
  Formatting is a compact toolbar; find/replace sits behind a toggle; snapshots,
  duplicate, print and delete sit in a Draft actions menu with a versions
  dialog. Templates are only in the **New draft** dialog, and the Standards tab
  and clause picker were removed from the page. Local pre-filing checks moved
  behind the header **Before you file** checks button.
- **One case link** — the drafting page uses one link only: **Linked case**.
  The separate matter selector, matter card and duplicate matter badge were
  removed, and changing the case link clears the legacy `matter_id` field.
  `GET /api/drafting/context` returns the linked case metadata, visible events,
  history, hearings and the client's saved documents grouped by folder with
  relative paths (`matter_id` remains a backend fallback for old drafts). The
  Case tab shows the client's documents with safe download links, keeps long
  lists in collapsed sections, and offers Insert case summary / Insert list of
  dates.
- **AI helper** — `server/ai_assistant.py` stores settings under vault key
  `ai_helper` (API key encrypted as `api_key_enc`, never returned) and supports
  OpenAI-compatible chat completion endpoints and the Anthropic Messages API
  without vendor SDKs. Settings exposes `PUT /api/settings/ai` and
  `POST /api/settings/ai/test`. `POST /api/drafting/assist` is session + CSRF
  gated, requires a ready helper, caps the prompt, sends the current editor
  draft, selection, linked case and linked document listing plus short
  plain-text excerpts (never vault credentials or DOB), and returns a reply
  with `used_context` counts. Provider errors are mapped to plain messages and
  never include the key or raw response body. The drafting page shows quick
  prompts, a conversation and Insert at cursor / Copy actions; when the helper
  is off it links to Settings -> AI helper. The helper is off by default and
  the UI warns that prompts leave the server for the configured endpoint.

### Backend and runtime model

- **FastAPI + Uvicorn + Pydantic**, run in-process on a dedicated background
  thread with one asyncio event loop (`server/runtime.py`). Uvicorn never binds
  a port when the web interface is disabled.
- The server binds the specific primary LAN IPv4 address (falling back to
  `127.0.0.1`) or `127.0.0.1` when loopback mode is chosen — not `0.0.0.0`.
- A pre-bound socket is passed to Uvicorn so port conflicts surface as a plain
  error in Settings and the log without affecting the desktop app.
- The desktop app keeps its existing PyQt UI and automation threads. Its batch
  path now calls the shared Qt-free runner (`core/batch_runner.run_batch`)
  through an adapter in `app.py`, and it acquires/releases `AUTOMATION_GATE`
  around desktop batches. Shared vault writes use the per-vault-path lock in
  `core/vault_lock.py`. Web jobs run through `core/jobs.JobQueue` on the server
  thread, so a desktop batch and a web job can never overlap.
- Settings live in the encrypted vault: `web_enabled` (default true),
  `web_port` (default 8765), `web_bind_mode` (`lan` default, `localhost`
  option), `web_access_mode` (`open` default, `token` option) and
  `web_access_token_enc`; AI helper settings use the vault key `ai_helper`
  (with `api_key_enc` encrypted by the vault key); email, calendar, ntfy,
  Google, e-proc auto-fetch and backup settings use their existing vault keys. Web server settings are read
  at server start (save and restart/apply in the desktop app or restart from
  web Settings); other settings are read by the relevant desktop/web features
  from the shared vault.
- Web preferences (display name, theme, default page and dashboard layout;
  filters and column visibility in later phases) live in
  `web_preferences.json` in the app data directory and are keyed by a random
  profile id stored in an HttpOnly cookie. The profile is a preference
  partition, not an authorisation boundary.

### Security posture

- Public routes: `/api/health`, `/api/auth/session`, `/api/auth/login` and the
  static frontend shell. All other `/api/*` routes require a valid session in
  token mode; open mode creates an implicit session.
- Mutating `/api/*` requests require `X-Requested-With: AayDocCapioWeb`; an
  `Origin` header, when present, must match an allowed host. The `Host` header
  is restricted to the bound address, loopback names and the machine hostname
  (DNS-rebinding guard). No permissive CORS headers are sent.
- Security headers include CSP, `X-Content-Type-Options`, `X-Frame-Options`
  and `Referrer-Policy`. Interactive API docs and OpenAPI endpoints are
  disabled.
- API response models whitelist fields; client passwords, GST/TDS passwords,
  DOB, encrypted fields and the access token are never sent to the browser.
  Client responses include only public fields plus `has_it_credential`,
  `has_birth_date`, `has_gst_credential` and `has_tds_credential` booleans.
  Write bodies accept secrets but never echo them, and blank/omitted secrets on
  update keep the stored value (settings clear flags remove them explicitly).
  The access token can be copied or regenerated only in desktop Settings; the
  settings API reports only whether a token exists.
- Job params reference client ids only; the web job runner resolves credentials
  from the vault inside the running job. Job records, logs and SSE events
  contain only client ids/names, masked PANs (`first 3 + XXXXXXX`) and safe
  status text; `server/job_runner.py` redacts secret-like `password`/`dob`/
  `token`/`secret` values and masks PANs in every logged line. The job output
  directory is fixed server-side (configured download root or default) and job
  requests are validated against existing clients, enabled years and
  registered document types. A missing job queue returns `503`.
- `GET /api/clients/export` intentionally returns `AayDocCapio-clients.xlsx`
  with decrypted passwords, matching the desktop export; `GET
  /api/clients/template` returns the blank import template and `POST
  /api/clients/import` accepts `.xlsx` or `.csv` with the template columns.
- Static files are resolved inside `web/dist`; path traversal is rejected.
- File API requests are confined to the configured server download root and
  the client's own folders; traversal, absolute/drive paths, symlinks and
  Windows junctions/reparse points are rejected. Downloads use attachment
  responses, zips are cleaned up after sending, and secrets/DOB are never
  returned by the files API. `POST /api/files/convert` requires the CSRF
  header.
- Phase 3 workspace routers require a session and their mutating endpoints
  (`POST /api/litigation/matters`, `/hearings`, `/notes`, `/api/mail/scan`,
  `/api/mail/send`) require the CSRF header. No email settings or SMTP secrets
  are returned by `/api/mail/options`; scan responses expose attachment names
  and sizes only, not server paths. The `/api/settings` router follows the same
  session + CSRF rules; responses expose only whitelisted settings and `has_*`
  secret flags, never secret values, absolute server paths or the access token,
  and validation rejects invalid ports/times/days/paths and unsafe backup
  include/exclude entries. Challan and GST file downloads validate
  relative paths, reject link-like components, stay inside the download
  root/client folder, and challan downloads are further limited to files in the
  challan index for that type. `GET /api/activity` masks PANs and redacts
  `password`/`token` before returning email log lines. Default page values are
  validated against the built-in page allowlist in `server/prefs.py`.
- Plugin routers are included with the session auth dependency; only plugins
  listed in the vault setting `web_plugins` are loaded, and load failures are
  logged and skipped. Plugin manifests expose no secrets. Dashboard layouts
  are validated and clamped before being saved in `web_preferences.json`.
- Sessions are in memory; restarting the server (including changing web
  settings) signs browser sessions out and requires the token again in token
  mode. Regenerating the token invalidates existing sessions.

### Residual risks

- LAN traffic uses plain HTTP. A token sent over an untrusted network can be
  observed; use loopback mode or a trusted network.
- The vault's field-encryption key remains fixed in code (`vault.py`), as in
  the desktop app. Web access does not weaken that storage, but anyone with
  file-system access to the vault can still decrypt fields.
- Any open browser tab with a valid session can use the interface, including
  downloading the client export with plain-text passwords. Per-action audit
  logging and named staff accounts are not part of Phase 1.
- Web-launched automation runs headless with a fresh `BrowserManager` per job;
  portal flows that require interactive CAPTCHA handling can fail or report a
  clear "needs manual login" state, and the desktop app remains the fallback.
  Jobs run one at a time, and a desktop batch and web job cannot overlap
  because they share the process-wide automation gate.
- Web job history (`web_jobs.json`) and job logs retain client names and
  masked PANs, so protect those files and endpoints like other client data.
- Local plugins are trusted Python code running inside the server process
  with the same vault access as core routes. Only enable plugins from trusted
  sources; the default is no plugins. A plugin endpoint mounted with session
  auth can still return whatever its code chooses, so review plugin code.
- The Documents page can download any file saved in a client's folder,
  including converted workbooks, to any signed-in browser session (open by
  default on the LAN). This mirrors access to the desktop download folder.
- The Phase 3 workspaces expose saved client data and, through Mail Docs, can
  send real emails to clients from any signed-in browser session when SMTP is
  configured. Open access on the LAN therefore also allows sending mail and
  adding litigation matters/hearings/notes; use token mode or loopback mode on
  untrusted networks. Email log lines and job summaries are masked/redacted but
  still contain client names and other operational context.

### Packaging and licensing

- Build scripts bundle `web/dist` with the app (Nuitka on Windows, PyInstaller
  on macOS, Briefcase metadata updated). No Node runtime is required at
  runtime.
- `scripts/check_licenses.py` checks Python runtime dependencies and all npm
  packages (including dev dependencies) against an allowlist of
  AGPL-3.0-or-later-compatible licences and writes
  `Documentation/THIRD_PARTY_LICENSES.{json,md}`. CI fails on disallowed or
  stale entries. Weak-copyleft MPL-2.0 and LGPL-3.0 entries come from existing
  desktop dependencies (for example `pikepdf`, `certifi`, PyQt6-Qt6) and remain
  compatible with AGPLv3 when their notice obligations are kept.
