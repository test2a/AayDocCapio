# Web Interface (Local LAN)

AayDocCapio can serve a browser interface from the running desktop app so staff
can use it from another computer, tablet or phone on the same local network.
The PyQt6 desktop app stays installed and keeps working normally. The same
server can also be started without the desktop app using `python -m server` or
`python run_web.py`; it uses the same vault, downloads and settings.

Phase 1 provides the server, access gate, dashboard shell, theme/profile
settings, client management (list/add/edit/delete, import/export, template) and
download jobs with live progress and logs (queue, stop, SSE events). Phase 2
adds the Documents page for browsing, downloading and converting saved files.
Phase 3 adds the Income Tax, GST, TDS, Litigation & Drafting, Mail Docs,
Activity Log and Help workspaces. Phase 4 adds editable dashboard layouts and
the local plugin SDK with a sample plugin. The UX refresh adds the Income Tax
e-Proceedings and Computation of Income pages, GST Notices & Orders, full-year
GST preview, the cross-module litigation workbench (clickable KPIs, calendar,
matters/fees, tribunals, ICS export) and the split-pane litigation drafting
workspace. Downloads and saved Documents now live as tabs inside the Income Tax,
GST and TDS workspaces instead of separate sidebar pages, and the Dashboard has
clickable KPI cards for clients, jobs, litigation cases, deadlines and fees.
See the ADR for the decisions and
[WEB_UX_RESEARCH.md](WEB_UX_RESEARCH.md) for the research behind the litigation
and drafting layouts.

## Starting and stopping

`python app.py` starts the web interface automatically. On startup the Activity
Log shows one of:

- `[Web] Web interface running at http://192.168.1.20:8765`
- `[Web] Reachable on your local network at ...`
- `[Web] Warning: access is open on the local network...`
- `[Web] Web interface is disabled in Settings.`
- `[Web] Could not start ...` (the desktop app keeps running)

Open **Settings → Web Interface (LAN)** in the desktop app (or Settings → Web &
plugins in the web interface) to:

- turn the web interface on or off;
- change the port (1024–65535, default 8765);
- choose **Local network (LAN)** or **This device only (127.0.0.1)**;
- choose **Open on LAN (no sign-in)** or **Access token required**;
- copy the address, copy the access token, or regenerate the token;
- see the current status and any startup error.

Changes apply immediately without restarting the desktop app. Turn the
interface off to close the network port completely; nothing listens while it is
disabled.

If the computer has no usable LAN IPv4 address, LAN mode falls back to
`127.0.0.1` and says so in Settings. If the LAN address changes, apply the
settings again (or reopen Settings) to refresh the address.

### Running without the desktop app

Start the browser interface on its own with:

```
python -m server
```

`python run_web.py` does the same thing. Both read the saved web settings from
the vault and share the desktop app's vault, output folders and job queue.
Useful options:

- `--port 8765`, `--bind lan|localhost`, `--access open|token` - override the
  saved values for this run without changing the vault;
- `--force` - start even when the saved web interface setting is disabled;
- `--vault`, `--static-dir`, `--prefs`, `--log-file` - override data paths;
- `--show-token` / `--rotate-token` - print the saved access token or replace
  it, then exit;
- `--no-browser-check` - skip the background Chromium readiness check.

Press Ctrl+C to stop the server cleanly. The desktop app does not need to be
running, and the desktop app can still be started later against the same data.

### Synthetic sample data

To try every workspace without real client data, run:

```
python scripts/seed_sample_vault.py
```

It creates or updates the gitignored `tax_vault.json`, `Downloads-demo/`,
`app.log` and `email_log.txt` in the repository root (or use `--vault`,
`--download-root` and `--app-dir` for another folder). The script is
idempotent and seeds synthetic clients, Income Tax/GST/TDS documents, Form
26AS/AIS/TIS, Form 168, ITR-V and acknowledgements, challans, e-Proceedings
and GST notices/orders, GST returns and ledgers, proceedings sync history,
litigation matters/fees/hearings/history, ITAT/GSTAT/CESTAT tracker rows,
drafting drafts/snapshots and activity log examples. Re-running replaces only
its own sample records and marked log lines. Use `--vault` with a temporary
path if you do not want to change your working vault.

## What you can do in the browser

After opening the address (and signing in with the access token when token mode
is enabled), the left menu has, in order: Dashboard, Clients, Income Tax, GST,
TDS, Litigation, Mail Docs, Activity Log, Help, Settings. The sidebar groups
these into Overview, Clients & mail, Tax & compliance, Litigation and
Workspace, and shows nested links for Income Tax (Return status, e-Proceedings,
Computation), GST (Returns & ledgers, Notices & orders) and Litigation
(Workbench, Drafting). Downloads and Documents are not separate sidebar items:
each tax workspace has its own **Downloads** and **Documents** tabs.

The header shows the current page and a **Search** button (or press Ctrl+K /
Cmd+K) that opens a command palette. Search jumps to pages and tax downloads or
documents, opens the litigation calendar or drafting workspace, runs actions
such as switching the theme, refreshing server data or signing out, and finds
clients by name, PAN, email or group. Selecting a client opens Clients with the
search already applied.

- **Dashboard** - a welcome header with quick actions, clickable KPI cards
  (clients, active and queued jobs, open cases, due in 7 days, overdue cases,
  linked matters and fees outstanding), a grouped workspace launcher, recent
  jobs with progress, the next 7 days of litigation deadlines, server addresses
  and widgets. Each KPI card opens the matching workspace or filtered
  Litigation view. **Edit dashboard** lets you move cards (drag or Move up/down),
  resize them (width 1-3, height 1-4), remove them (hidden, not deleted, and
  addable again from "Add a widget") and **Reset layout**. The layout is saved
  for the current browser profile.
- **Clients** — search, filter and sort clients; add, edit or delete a client.
  Passwords and dates of birth can be entered when adding or editing, but are
  never shown again by the browser API. **Import** accepts `.xlsx` or `.csv`
  files using the same columns as the desktop import. **Template** downloads a
  blank `.xlsx`; **Export** downloads `AayDocCapio-clients.xlsx` containing the
  current clients, including passwords in plain text — handle that file like
  the desktop export.
- **Tax Downloads tabs** - each of Income Tax, GST and TDS has a **Downloads**
  tab. Pick clients, years (one multi-select dropdown with year checkboxes and
  **All** / **None** options) and the document types for that tax type, start a
  job and watch each client/year row update live with the log pane. Jobs run one
  at a time in order; extra jobs queue with their position shown. **Stop**
  cancels a queued job immediately or asks a running job to stop. Recent jobs
  for that tax type remain listed after completion. Quick links open the
  matching tax tab with the document type already selected. The older
  `/downloads` route still works for old bookmarks and default-page settings.
- **Tax Documents tabs** - each of Income Tax, GST and TDS has a **Documents**
  tab. Choose a client and one of that client's saved folders, then browse the
  files with size and modified time. Download one file or the whole folder as a
  zip. 26AS TXT files can be converted to Excel + HTML and AIS JSON files to
  Excel, using the vault PAN/DOB on the server; the new files appear in the
  same folder. Files stay in the configured server download folder; downloading
  sends a copy to the browser device. Only configured client folders are
  listed. The older `/documents` route still works for old bookmarks.
- **Income Tax** - tabs are **Overview**, **Downloads** and **Documents**.
  Overview shows saved return status for a selected year (PAN, client, year,
  status, status/filing date, acknowledgment number, section, revised section,
  refund status) and saved Income Tax challans with a download link for each
  file. **Live portal check** runs an ITR processing-status check for selected
  clients through the job queue, updates each client row live and saves the
  result to the table. Quick links
  open the Downloads tab preset for 26AS/Form 168 (`26as`), filed returns
  (`filed_returns`), AIS/TIS (`ais_tis`), e-Proceedings (`e_proceedings`), tax
  challans (`challans`) and filed IT forms (`filed_forms`). **Workspaces** links
  to **e-Proceedings** (`/income-tax/proceedings`) and **Computation of
  Income** (`/income-tax/computation`). The e-Proceedings page has clickable
  KPI cards (also deep-linkable with `?kpi=`), a deadline-sorted **Action
  queue** of unreplied notices, case due badges, search and filters,
  overview/documents/appeals/limitations tabs, safe document downloads and
  close/reopen; it accepts `?case=` preselection. Computation
  builds Parts A, B and C from saved ITR JSON, 26AS/Form 168 and AIS files,
  lists coverage gaps and downloads an Excel workbook.
- **GST** - tabs are **Returns**, **Ledgers**, **Reconciliation**, **Downloads**
  and **Documents**. Choose a client and financial year on the data tabs to see
  stored GST returns, ledger windows, available reconciliation reports and
  GSTINs. **Returns** shows each stored return with its files (download a copy
  through the server), **Preview** loads parsed tables for one return when
  preview data is available, and **Preview full year** combines the saved
  periods for one return type. **Ledgers** lists saved ledger windows and their
  files. **Reconciliation** builds a report workbook from the stored returns and
  downloads it as `GST-Reconciliation-{code}-{fy}.xlsx`. Reports require the
  needed returns to be downloaded on the server first. The Downloads tab lists
  GST document types (`gst_proceedings`); GST jobs sign in to the GST portal
  with the client's GST credentials and save under the client's PAN or GST
  username folder. The Documents tab browses saved files. **GST Notices &
  Orders** (`/gst/proceedings`) lists saved notices and
  orders with clickable KPI cards (`?kpi=`), a deadline-sorted **Action queue**
  of unreplied notices, notice-type/status/search filters, linked chains,
  documents, timeline, limitations and mark replied / close / reopen actions;
  it accepts `?case=` preselection.
- **TDS** - tabs are **Overview**, **Downloads** and **Documents**. Overview
  shows saved TDS/TCS challans found on the server, filtered by year or client,
  with a download link for each file. The Downloads tab lists TDS/TCS challans
  (`tds_challans`) and the Documents tab browses saved files. Generating new
  TDS/TCS challans remains a desktop-only action.
- **Litigation** — a cross-module workbench for income tax, GST, TDS and
  tribunal cases. Eight clickable summary cards (total, open, overdue, due in 7
  days, upcoming hearings, closed, linked matters and fee outstanding) filter
  the list, with a per-module breakdown line below. Tabs are **Dashboard**,
  **Calendar**, **Matters** and **Tribunals**. Dashboard is a sortable
  master-detail table with a side panel for case detail, timeline, history and
  actions (open case, close/reopen, ignore, mark replied, link to matter, add
  hearing, add note), plus a **Next hearing** card with relative countdown,
  Next 7 days with Today/Tomorrow/In Nd cues, Portfolio mix and Matters with
  fee exposure. Calendar is a Monday-first month grid with reply/hearing/limitation
  colours, selected-day details, ignore/restore deadline and `.ics` export
  (client names masked by default). `/litigation?tab=calendar` opens the
  calendar directly and `/litigation?new=matter` opens the new matter form.
  Matters tracks agreed, billed, received and
  outstanding fees with linked cases and a fee ledger. Tribunals lists ITAT,
  GSTAT and CESTAT cases. **Open drafting** goes to
  `/litigation/drafting`.
- **Litigation drafting** (`/litigation/drafting`) — a focused three-pane
  workspace: a compact saved-drafts library on the left; a document editor in
  the centre with a minimal formatting bar (find/replace is behind a toggle),
  Editor / Split / Preview modes, autosave, word count and header actions
  (Save, Export and a Draft actions menu for versions/snapshots, duplicate,
  print and two-step delete); Print uses a print-only stylesheet so only the
  draft document is printed, not the application shell; and one collapsible
  right panel with **AI helper** and **Case** tabs. Templates are no longer shown while drafting;
  they appear only in the **New draft** dialog as optional starting formats
  alongside **Blank draft**. The old Standards tab and clause picker were
  removed from the page; local pre-filing checks (unresolved `{{merge}}` and
  `[bracket]` fields with jump-to-field selection, verification/filing-date
  checks, linked-case deadline warning, save state and one-click verification
  clause insert) live behind the header **Before you file** checks button.
  Drafting uses one link only: each draft links to a **case** (the legacy
  `matter_id` field is cleared when the case link changes). The **Case** tab
  shows a single Linked case selector, a compact case summary with Open case,
  Insert case summary and Insert list of dates, the linked client's saved
  documents grouped by folder with safe download links, and collapsed Events,
  History, Hearings and Add note sections. The **AI helper** tab shows the
  connected agent, quick prompts, a conversation and one-click insert/copy for
  replies when an agent is configured under **Settings → AI helper**; otherwise
  it links to that settings section. Requests send the current editor draft,
  linked case context and linked client documents to the configured endpoint. Drafts and snapshots are stored in the vault
  setting `web_drafting` and never include passwords or dates of birth.
- **Mail Docs** — pick a year and **Scan clients** to find saved documents and
  client email addresses, select clients that have an email address, and send
  the documents using the active email template. The page shows the active
  template name and subject, the sender firm name, attachment names and sizes,
  and per-client sent/failed results. Email sending requires SMTP to be
  configured under **Settings → Email** (or in the desktop app); the page warns
  when it is not configured and links to the Email settings section, but
  scanning still works. The server checks SMTP settings and re-scans attachments
  when sending; each send is recorded in the email log. SMTP settings, templates
  and the active template can be edited from the web Settings page.
- **Activity Log** — shows recent download jobs (status, created time, clients,
  progress, years and latest message) and the tail of the email log. **Refresh**
  reloads both. PANs are masked and `password`/`token` values are hidden before
  the log text is returned.
- **Sign-in and onboarding** — token sign-in and first-run profile setup use a
  split layout: a brand/context panel on wide screens and the focused form on
  the right, with the theme switch kept in the corner.
- **Help** — static help sections for the web interface, the server
  about card from `/api/health`, a **Help and support** card with the
  full user manual (`/api/help/manual`), **Check for updates**
  (`/api/system/updates`) and GitHub bug/feature report links.
- **Settings** — a section-navigated page (deep links like
  `/settings?section=email` or `/settings?section=calendar`) covering:
  - **Profile & appearance** — display name, theme and default page for the
    current browser profile; preferences (including the dashboard layout) are
    saved in `web_preferences.json` on the server. Any built-in page can be
    chosen as the default page: `/`, `/clients`, `/downloads`, `/documents`,
    `/income-tax`, `/income-tax/proceedings`, `/income-tax/computation`, `/gst`,
    `/gst/proceedings`, `/tds`, `/litigation`, `/litigation/drafting`, `/mail`,
    `/activity`, `/help` and `/settings`.
  - **General** — desktop behaviour toggles (`headless`, `auto_minimise`,
    `show_splash`) and the server output folder (`download_root_dir`). The
    output folder must be an existing absolute folder on the server computer;
    only an `output_folder_configured` boolean and the reset action are returned
    to the browser.
  - **Years & groups** — manage assessment/tax years (`assessment_years.json`,
    toggle enabled, add AY/TY entries with FY) and client groups (add, rename,
    delete-only-unlabels-clients). Saving years updates the pickers used by
    Clients, Downloads, Mail Docs and Computation.
  - **Web & plugins** — enable/disable the browser interface, port (1024–65535),
    LAN or localhost binding, open or token sign-in mode and the local plugin
    list (including the sample plugin toggle). Current addresses and loaded
    plugins are shown read-only. The access token is never sent to the browser;
    read or rotate it with desktop Settings, `python -m server --show-token`
    or `--rotate-token`. **Apply and restart server** restarts the in-process
    web server so port, binding, enabled state and plugin changes take effect
    without opening the desktop app.
  - **AI helper** — optional drafting agent connection: enable toggle, provider
    (OpenAI-compatible API or Anthropic API), model, base URL, write-only API
    key (encrypted in the vault), standing instructions and **Test connection**.
    The helper is off until configured. The page explains that prompts include
    the draft, linked case details and linked client documents; secrets
    are never returned to the browser.
  - **Email** — SMTP host, port, username, Send As address, encryption,
    password (write-only), firm name and BCC addresses plus template list,
    active template and per-template document attachments. Blank password fields
    keep the saved password; an explicit remove checkbox clears it. Secrets are
    never returned. **Send test email** uses the current form values, **Export
    email settings** downloads JSON (the saved password is portable-encrypted,
    never plain text), and **Import email settings** merges SMTP settings and
    templates from a JSON file.
  - **Auto-fetch** — scheduled e-Proceedings and tribunal collection:
    enabled/time/active days, client scope (all, selected groups or selected
    clients), distribution and split boundary, clients per day, pacing and
    backoff values, module toggles, last/next run status, remaining queue count
    and the clear password warnings action.
  - **Calendar** — CalDAV provider/server/username/calendar URL/app password
    and privacy/auto-sync options, ntfy reminders (URL, topic, auth mode/secret,
    priority, reminder days and morning reminder), and Google Calendar
    client/calendar fields with privacy/auto-sync options. CalDAV has **Test
    connection** (choose a discovered calendar URL) and **Create app calendar**;
    ntfy has **Send test notification**; **Sync now** pushes deadlines to
    CalDAV, Google and ntfy and records per-channel status. Google Calendar can
    import the OAuth client JSON, connect in the browser (pasting the localhost
    callback address when the browser is on another computer), prepare the app
    calendar and disconnect. Tokens are stored on the server and never returned
    by the API.
  - **Backup** — backup folder (server-local absolute path; never returned),
    schedule frequency/time/weekdays, every-N intervals, full backup cadence,
    size/retention limits, documents/logs/deleted-client inclusions, encryption
    flag, notifications and catch-up behaviour. Repository storage shows used
    space and snapshot counts. **Run backup now** and **Run full backup** create
    snapshots (blocked for encrypted repositories and while jobs are active),
    **Verify latest backup** checks the newest archive, and **Preview old
    backups to purge** shows the retention plan before **Remove old backups**.
    A restore section lists snapshots in the configured or another server-side
    backup folder, previews the restore plan (files, conflicts, deletions) and
    restores settings, documents or both after taking a safety backup. A
    restore reports that the server should be restarted afterwards.
  - **About** — app version, sign-in mode, shared-vault explanation and the
    web keyboard shortcuts (Ctrl/Cmd+K command palette, arrow keys, Esc, skip
    link).

Local plugins can add extra menu entries such as **Sample Notice** when enabled
in desktop Settings or under Settings → Web & plugins; see
[Plugins and dashboard layout](#plugins-and-dashboard-layout).

## Security

- **Default access is open on the LAN** (chosen during planning). Anyone who
  can reach the address can open the app and see client details. Use **Access
  token required** or **This device only** if the network is not trusted.
- With **Access token required**, share the token shown in desktop Settings.
  The browser exchanges it for an HttpOnly session cookie. The token is stored
  encrypted in the vault (`web_access_token_enc`), is never sent to the
  browser after login, and is never written to logs. Regenerating the token
  signs everyone out.
- Repeated wrong tokens are rate-limited.
- Every mutating `/api/*` request must carry `X-Requested-With:
  AayDocCapioWeb`. Requests with a cross-site `Origin`, an unknown `Host` or a
  missing header are rejected; the API sends no permissive CORS headers and
  disables OpenAPI docs.
- Passwords, GST/TDS passwords, dates of birth and encrypted fields are never
  returned by the web API. Client responses include only public fields plus
  boolean flags (`has_it_credential`, `has_birth_date`, `has_gst_credential`,
  `has_tds_credential`) so the UI can show whether a secret is stored without
  receiving it. The access token, passwords, GST/TDS passwords, DOB and
  encrypted fields are never written to job records or SSE events.
- **Client export contains passwords in plain text.** `GET
  /api/clients/export` writes `AayDocCapio-clients.xlsx` with the same columns
  as the desktop export, including decrypted passwords; store and share it
  carefully. Prefer the import template when only the column layout is needed.
- Web job logs and SSE events mask PANs (first three characters plus
  `XXXXXXX`) and redact secret-like `password`/`dob`/`token`/`secret` values
  before they are stored or streamed. Server logs and job records still contain
  client names and masked PANs, so treat them as client data.
- The interface uses plain HTTP on the local network. Do not expose the port to
  the public internet; a token can be observed on an untrusted network.
- Web preference profiles (display name, theme, default page, dashboard
  layout) are saved in `web_preferences.json` in the app data folder. A display
  name is a preference label, not a security account; a saved layout is
  validated and clamped but is not an authorisation boundary.
- **Documents file access is server-side only.** Files stay in the configured
  server download folder (vault setting `download_root_dir`, or the default
  download folder). Every request is checked against the client record:
  only files inside that client's own folders are listed or downloaded.
  Traversal (`..`), absolute paths, drive paths, NUL bytes, symlinks and
  Windows junctions/reparse points are rejected, and folder/file resolution
  must stay inside the resolved client folder. Secrets and dates of birth are
  never returned by the files API. `POST /api/files/convert` requires the
  `X-Requested-With: AayDocCapioWeb` header like every other mutating API call.
- All Phase 3 workspace endpoints require a session like the rest of the API;
  mutating workspace calls (`POST /api/litigation/matters`,
  `/api/litigation/hearings`, `/api/litigation/notes`, `/api/mail/scan` and
  `/api/mail/send`) also require the `X-Requested-With: AayDocCapioWeb` header.
  The Mail Docs options endpoint returns only template names/subjects, the
  active template, firm name and whether SMTP is configured; SMTP host,
  username, password and other email settings are never returned. Scan results
  include attachment names and sizes but not server file paths.
- Challan and GST file downloads validate the client-supplied relative path
  (rejecting `..`, absolute/drive paths, NUL bytes and link-like components)
  and resolve inside the configured download root or the client's folder.
  Challan downloads are additionally limited to files currently recognised by
  the challan index for that document type, and `GET /api/gst/file` only serves
  files inside the selected client's own folder after checking symlinks and
  Windows junctions/reparse points. Both reject traversal and return `400`/`404`.
- `GET /api/activity` returns the tail of the email log (last `limit` lines,
  default 200, clamped 1–1000) and recent jobs. PANs are masked to the first
  three characters plus `XXXXXXX` and `password`/`token` values are replaced
  with `[hidden]` before lines are returned. Job summaries contain only safe
  fields.
- Plugins are local Python code in the `plugins/` folder and are disabled by
  default; enable only plugins you trust. Enabled plugin routers are mounted
  with the same session authentication dependency as the rest of the API, and
  a broken or missing plugin is logged and skipped.
- **Settings API (`/api/settings`)** requires a session for every endpoint and
  the `X-Requested-With: AayDocCapioWeb` header on every mutation. Password and
  secret fields are write-only: responses expose only booleans such as
  `has_password`, `has_secret`, `has_client_secret` and `has_refresh_token`;
  blank/omitted secrets keep the stored encrypted value, and explicit clear
  flags (`clear_password`, `clear_secret`, `clear_secrets`) remove it. Absolute
  server paths (`download_root_dir`, backup destination) and backup error text
  containing paths are never returned; output folder paths must be existing
  absolute folders and backup extra include/exclude entries must be safe
  relative paths. The access token is never returned by settings endpoints even
  when token mode is enabled from the page (the desktop app shows it). Changing
  web interface enabled/port/bind/access/plugin settings requires a desktop app
  restart; other settings save immediately to the shared vault. Browser
  sessions are in memory and must sign in again in token mode after a restart.

## Firewall

The server binds one specific address and port (default TCP 8765). If another
device cannot connect, allow the port on the computer running AayDocCapio.

**Windows (PowerShell as Administrator):**

```powershell
New-NetFirewallRule -DisplayName "AayDocCapio Web" -Direction Inbound `
  -Protocol TCP -LocalPort 8765 -Action Allow -Profile Private
```

Only allow the **Private** network profile, and only on networks you trust.
Remove the rule with `Remove-NetFirewallRule -DisplayName "AayDocCapio Web"`.

**Linux:**

```bash
# ufw
sudo ufw allow from 192.168.0.0/16 to any port 8765 proto tcp
# firewalld
sudo firewall-cmd --permanent --add-port=8765/tcp
sudo firewall-cmd --reload
```

**macOS:** System Settings → Network → Firewall → Options, add or allow
AayDocCapio (or the Python interpreter running it) for incoming connections.

## Browser API

All responses are JSON except the static frontend, the client
export/template/import files, and file downloads from Documents, challans and
GST. Data endpoints require a session (implicit in open mode, after login in
token mode). Mutating requests must send `X-Requested-With: AayDocCapioWeb`.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/health` | public | Status, version, build state, access mode |
| GET | `/api/auth/session` | public | Current session and profile |
| POST | `/api/auth/login` | public | Exchange access token for session cookie |
| POST | `/api/auth/logout` | any | End the current session |
| GET | `/api/me` | session | Current mode and profile |
| POST | `/api/profile` | session | Create/rename the display-name profile |
| GET | `/api/nav` | session | Navigation items for the shell (built-ins plus enabled plugins) |
| GET | `/api/registry` | session | Dashboard widget manifests and loaded plugins |
| GET | `/api/overview` | session | Client/job counts, recent jobs, version, reachable URLs |
| GET/PUT | `/api/preferences` | session | Theme, default page, profile, dashboard layout |
| GET | `/api/branding` | session | App/firm display names |

The server never exposes OpenAPI docs. Host and Origin checks reject requests
for unknown host names and cross-site origins. Unknown `/api/*` paths return a
JSON 404 rather than the single-page app.

### Clients (`/api/clients`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/clients` | session | List clients (`{"clients":[...]}`) with public fields only |
| GET | `/api/clients/meta` | session | Groups, enabled years and document-type options |
| POST | `/api/clients` | session | Create a client; returns `201` and `{"client":...}` |
| PUT | `/api/clients/{client_id}` | session | Update a client; returns `{"client":...}` |
| DELETE | `/api/clients/{client_id}` | session | Delete/quarantine a client; returns `{"ok":true,"deleted":1,"message":"..."}` |
| GET | `/api/clients/export` | session | Download `AayDocCapio-clients.xlsx` (includes plain-text passwords) |
| GET | `/api/clients/template` | session | Download `AayDocCapio-client-template.xlsx` |
| POST | `/api/clients/import` | session | Upload multipart field `file` (`.xlsx` or `.csv`); returns `{"added":n,"updated":n,"errors":[...]}` |

Client response fields: `id`, `name`, `pan`, `id_type`, `email`, `cc`, `group`,
`gst_username`, `tds_username`, `enable_income_tax`, `enable_gst`,
`enable_tds`, `credential_invalid`, and the booleans `has_it_credential`,
`has_birth_date`, `has_gst_credential`, `has_tds_credential`. The write body
accepts the same visible fields plus optional `dob`, `password`,
`gst_password`, `tds_password`; omitting or sending an empty secret on update
keeps the stored value. Responses never include password, DOB or encrypted
fields. Unknown client ids return `404`; validation failures return `400`.

`/api/clients/meta` returns `{"groups":[...], "doc_types":[{"id","label"}],
"years":[...]}`.

### Download jobs (`/api/jobs`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/jobs/options` | session | Enabled years, document types, output directory, gate state |
| POST | `/api/jobs` | session | Queue a download job; body `{client_ids, years, doc_types}`; returns `201` `{"job":...}` |
| GET | `/api/jobs` | session | Recent jobs newest first (`limit`, default 20; no logs) |
| GET | `/api/jobs/{job_id}` | session | Job snapshot including `logs` |
| POST | `/api/jobs/{job_id}/stop` | session | Stop a queued or running job; returns `{"job":...}` |
| GET | `/api/jobs/{job_id}/events` | session | Server-Sent Events stream for live job updates |

`/api/jobs/options` returns `{"years":[...], "doc_types":[{"id","label"}],
"output_dir":"...", "gate_busy":bool, "gate_message":"..."}`.

A job object includes `id`, `kind`, `status`, `created_at`, `started_at`,
`finished_at`, `queue_position`, `client_count`, `year_labels`, `doc_types`,
`progress` (`{"done","total","percent"}`), `message`, `error`, `rows`, `logs`,
`output_dir`, `can_stop` and `seq`. `status` is `queued`, `running`,
`completed`, `stopped` or `failed`; the last three are terminal. Each row has
`id` (`{client_id}::{year_label}`), `client_id`, `name`, `pan_masked`,
`year_label`, `status` and `terminal`. Log entries are `{"seq","ts","line"}`.

The server validates every job request: client ids must exist in the vault,
years must be enabled in `assessment_years.json`, document types must exist in
the handler registry, and the output directory is fixed server-side (the vault
download root or default). Invalid selections return `400`; unknown jobs return
`404`; a missing job queue returns `503`. The JSON job snapshot only contains
safe public fields — credentials are resolved from the vault inside the job
runner and never placed in job records or events.

### Job events (SSE)

`GET /api/jobs/{job_id}/events` streams `text/event-stream` with
`Cache-Control: no-cache` and `X-Accel-Buffering: no`.

- With no cursor, the first event is a `snapshot`:
  `{"type":"snapshot","seq":N,"job":{...}}`, sent with SSE `id: N`.
- To resume after a reconnect, send `Last-Event-ID: <last seq>` or
  `?since=<seq>`. The server replays retained events with a greater `seq`; if
  the cursor is older than the retained event buffer it sends a fresh snapshot
  instead.
- Live events are `job` (`{"type":"job","seq":N,"job":{...}}`) and `log`
  (`{"type":"log","seq":N,"job_id":"...","ts":"...","line":"..."}`). Every
  event has a monotonically increasing `seq`, which is also the SSE event id.
  The job snapshot's `seq` can be used as the cursor after a reconnect.
- Idle connections receive `: keep-alive` comments; the stream ends after the
  job reaches a terminal status (or the client disconnects).

The browser uses the snapshot plus event replay to show live row status,
progress and logs without polling, and reconnects automatically after a drop.

### Documents (`/api/files`)

All endpoints require a session and take a `client_id` that must exist in the
vault. Paths are relative to the configured server download folder; only
folders and files that belong to that client are accessible.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/files/folders?client_id=` | List the client's year/other folders with file count and total size |
| GET | `/api/files/list?client_id=&folder=` | List files in one folder (`folder`, `files`) |
| GET | `/api/files/download?client_id=&folder=&path=` | Download one file (`Content-Disposition: attachment`) |
| GET | `/api/files/zip?client_id=&folder=` | Download the folder as a zip |
| POST | `/api/files/convert` | Convert a 26AS TXT or AIS JSON file in place |

Folder entries include `id`, `label`, `folder_name`, `client_folder`,
`file_count`, `total_size` and `total_size_label`. File entries include
`name`, `relative_path`, `size`, `size_label`, `modified`, `ext` and
`can_convert` (`txt` and `json` files).

`POST /api/files/convert` takes `{client_id, folder, path}` and requires the
`X-Requested-With: AayDocCapioWeb` header. A `.txt` file is converted with the
26AS converter to Excel and HTML; a `.json` file is converted with the AIS
converter to Excel using the client's vault PAN and date of birth on the
server. Missing PAN/DOB returns `400` with a clear message. The response is
`{"ok":true,"message":"...","created":[...],"files":[...]}`. Conversion writes
the new files next to the source in the same client folder.

Safe file access lives in `core/files.py`:

- The download root is fixed server-side (vault setting `download_root_dir` or
  the default download folder).
- A folder or file request is rejected when it contains `..`, is absolute or
  has a drive, contains a NUL byte, or resolves outside the client's own
  folders. Path components are checked for symlinks and Windows
  junctions/reparse points (`_is_link_like`) and rejected.
- Folder walking does not follow links and skips link-like entries.
- Zip files are built in a temporary file and deleted after the response
  finishes (background cleanup on errors too).
- Responses never include client secrets, passwords or dates of birth; the
  files API only returns file metadata and file content.
- Invalid or outside paths return `400`/`404`; unknown client ids return `404`.

### Income Tax and TDS (`/api/income-tax`, `/api/tds`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/income-tax/return-status?year=` | session | Saved return status rows, available years and year choices (`{"years":[...],"year_options":[...],"rows":[...]}`) |
| POST | `/api/income-tax/return-status/check` | session | Start a live return status check job; body `{client_ids, year}` |
| GET | `/api/income-tax/challans?year=&client_id=` | session | Saved Income Tax challans (`{"challans":[...]}`) |
| GET | `/api/income-tax/challans/download?path=` | session | Download one saved Income Tax challan file |
| GET | `/api/tds/challans?year=&client_id=` | session | Saved TDS/TCS challans (`{"challans":[...]}`) |
| GET | `/api/tds/challans/download?path=` | session | Download one saved TDS/TCS challan file |

Return status rows contain `pan`, `client_id`, `name`, `year`, `status`,
`status_date`, `filing_date`, `ack_no`, `section`, `revised_section`,
`refund_status` and the optional flags `filed`, `revised`, `rectified`,
`e_verified`, `processed` and `everify_pending`. The stored history is keyed by
PAN; rows are matched to vault clients by PAN when possible. Both filters are
optional and empty means all. The live check requires the job service, an
enabled assessment year from `year_options`, and clients with saved Income Tax
credentials; it queues a `return_status` job whose rows update through SSE and
whose results are saved to the return-status history.

Challan entries come from `automation.challan_index.scan_saved_challans` over
the configured download root and contain `id` (relative path), `filename`,
`client_id`, `client_label`, `client_name`, `year`, `status`, `doc_type`,
`payment_type`, `size_label`, `modified` and `download_url`. Download requests
accept only a forward-slash relative path with no `..`, absolute/drive parts,
NUL bytes or `:`; each component is checked for links, the resolved file must
stay inside the download root, and the file must currently be recognised by
the challan index for the matching document type (`Income Tax` or `TDS/TCS`).
Invalid paths return `400`; missing or not-whitelisted files return `404`.

### GST (`/api/gst`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/gst/overview?client_id=&fy=` | session | Returns, ledgers, reports, FY choices and GSTINs for one client |
| GET | `/api/gst/returns/preview?client_id=&report_code=&period=&gstin=&fy=` | session | Preview parsed tables for one stored return |
| GET | `/api/gst/file?client_id=&rel_path=` | session | Download one stored GST file |
| GET | `/api/gst/reconciliation/download?client_id=&fy=&report_code=&gstin=` | session | Build and download a reconciliation workbook |

Overview returns `{"client_id","fy","fy_choices","gstins","returns","ledgers",
"reports"}`. Each return entry includes `report_code`, `report_title`, `gstin`,
`fy_key`, `period_key`, `period_label`, `status`, `arn`, `filed_on`,
`fetched_at` and `files` (`name`, `rel_path`, `format`). Each ledger entry
includes `ledger_code`, `ledger_title`, `gstin`, `start`, `end`, `status`,
`fetched_at` and `files`. Each report entry includes `code`, `title`,
`description`, `needs` and `grain`. All reads stay inside the selected client's
folder under the configured download root. Preview returns `{"tables":[...]}`
for the first matching return and `404` when no return matches or `400` when
the stored return cannot be parsed.

`GET /api/gst/file` rejects empty, NUL-containing, absolute, drive or `..`
paths, link-like components (symlinks and Windows junctions/reparse points)
and targets that resolve outside the client folder; missing files return `404`.
`GET /api/gst/reconciliation/download` validates the financial year and report
code, requires at least one stored return for that client/year (and a matching
GSTIN when supplied), builds the workbook with the GST report registry and
returns it as `GST-Reconciliation-{code}-{fy}.xlsx`. The report spec needs the
required returns downloaded first; missing data returns `400` with a message.
`core.gst_reports.workbook.save_report_workbook` writes under a client
directory (`<client>/GST-Reports/<FY>/`), so the web route builds the workbook
in a temporary folder and deletes the folder after the response with a
background cleanup task.

### e-Proceedings and GST proceedings

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/income-tax/proceedings` | session | Saved Income Tax e-Proceedings cases, KPIs, radar, sections and limitations |
| GET | `/api/income-tax/proceedings/file?case_id=&path=` | session | Download one e-Proceedings document after path validation and whitelist check |
| POST | `/api/income-tax/proceedings/case` | session | Close/reopen a case; body `{case_id, closed}` |
| GET | `/api/gst/proceedings` | session | Saved GST notices and orders, chains, KPIs and notice types |
| GET | `/api/gst/proceedings/file?case_id=&path=` | session | Download one GST proceeding document after validation |
| POST | `/api/gst/proceedings/action` | session | Apply close/reopen/replied action; body `{action, case_ids}` |

File downloads reject empty/NUL/absolute/drive/`.`/`..`/`:` path parts,
symlinks and Windows junctions/reparse points, check containment and serve only
files already whitelisted by the case document/list. Case actions require a
session and the CSRF header.

### Computation of Income

`GET /api/income-tax/computation/options` lists enabled AY/TY labels from
`assessment_years.json`. `GET /api/income-tax/computation?client_id=&year_type=&value=`
validates the client and year, discovers ITR JSON, 26AS and AIS sources, and
returns Part A, Part B, Part C, coverage, gaps and `available` (never absolute
paths, filenames, DOB or passwords). `GET /api/income-tax/computation/download`
rebuilds the workbook in a temporary folder and returns the `.xlsx` file with
cleanup after the response. Malformed ITR JSON returns `400`; unreadable 26AS
or AIS files become coverage gaps.

`GET /api/gst/returns/preview-year` combines the saved periods for one return
type for a client/FY, with the same validation and ledger rejection as the
monthly preview.

### Litigation (`/api/litigation`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/litigation` | session | Full litigation overview: matters, fees, cases, events, KPIs and breakdown |
| GET | `/api/litigation/calendar.ics?include_client=0` | session | All-day ICS export; masks client names unless `include_client=1` |
| POST | `/api/litigation/matters` | session | Add a matter; body `{client_pan, client_name, title, description}`; returns `201` `{"matter":...}` |
| PUT | `/api/litigation/matters/{id}` | session | Update matter fields |
| DELETE | `/api/litigation/matters/{id}` | session | Delete a matter |
| POST | `/api/litigation/fees` | session | Add a fee/billing/reimbursement entry |
| PUT | `/api/litigation/fees/{id}` | session | Update a fee entry |
| DELETE | `/api/litigation/fees/{id}` | session | Delete a fee entry |
| POST | `/api/litigation/cases/state` | session | Close/reopen or ignore/unignore a case; body `{case_uid, closed?, ignored?}` |
| POST | `/api/litigation/cases/replied` | session | Mark open reply deadlines on a case replied |
| POST | `/api/litigation/cases/link` | session | Link/unlink a case to a matter; body `{case_uid, matter_id}` |
| POST | `/api/litigation/events/ignore` | session | Hide/restore a deadline; body `{event_uid, ignored}` |
| POST | `/api/litigation/hearings` | session | Add a hearing date; body `{case_uid, date_label}` |
| POST | `/api/litigation/notes` | session | Add a case note; body `{case_uid, note}` |

The overview runs `core.litigation.adapters.collect_all` (Qt-free income tax,
GST, ITAT, GSTAT and CESTAT adapters) and returns `matters`, `fees`,
`fee_totals`, `all_fee_totals`, `hearings`, `history`, `itat_cases`,
`gstat_cases`, `cestat_cases`, `case_matter_map`, `case_overrides`,
`doc_overrides`, `cases`, `events`, `kpis`, `breakdown`, `module_labels` and
`event_kind_labels`. Notes are stored as history entries (`kind: "note"`).
Adding a matter requires a title and either a client name or PAN; fee entries
validate kind, status, label and non-negative amount. ICS events use stable UIDs
from event ids with all-day dates and omit client identity by default.

### Litigation drafting (`/api/drafting`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/drafting/overview` | session | Built-in templates, standard clauses, draft summaries and AI helper readiness (`ai: {enabled, ready, model}`) |
| GET | `/api/drafting/context?case_uid=&matter_id=` | session | Linked case summary, events, history, hearings and the client's saved documents grouped by folder (relative paths only); `matter_id` remains as a legacy fallback |
| POST | `/api/drafting/assist` | session + CSRF | Ask the configured AI helper about the draft; body `{draft_id, title, content, case_uid, question, selection}` (`matter_id` remains an optional legacy field) |
| GET | `/api/drafting/drafts/{id}` | session | Full draft with snapshots summary |
| POST | `/api/drafting/drafts` | session | Create a draft (optionally from a template, used only by the New draft dialog); returns `201` |
| PUT | `/api/drafting/drafts/{id}` | session | Update title/content/case/matter/template |
| DELETE | `/api/drafting/drafts/{id}` | session | Delete a draft |
| POST | `/api/drafting/drafts/{id}/duplicate` | session | Duplicate a draft; returns `201` |
| POST | `/api/drafting/drafts/{id}/snapshots` | session | Save a snapshot with optional label |
| POST | `/api/drafting/drafts/{id}/restore` | session | Restore content from a snapshot |

Drafts and up to 20 snapshots per draft are stored in the vault setting
`web_drafting` (plain Markdown/JSON, no secrets). Content is limited to 500,000
characters, titles to 200, and 200 drafts. Creating from a template fills merge
fields from the linked case server-side (`client_name`, `pan`, `ay`,
`case_title`, `case_ref`, `authority`, `firm_name`, `date`). The built-in
templates and standard clauses remain available through the API for
compatibility and verification-clause insert, but the drafting page no longer
shows a template gallery or Standards tab. Validation failures return `400`;
unknown drafts or snapshots return `404`.

`POST /api/drafting/assist` returns `{reply, model, used_context: {draft, case,
matter, documents}}` (the `matter` flag remains for response compatibility).
It requires the AI helper to be enabled with a model and base URL in
**Settings → AI helper**; otherwise it returns `400` with guidance.
The server caps the prompt context, includes only case metadata and linked
client documents (never vault credentials or DOB), extracts short
excerpts from plain-text documents, and calls the configured OpenAI-compatible
or Anthropic endpoint over HTTP/HTTPS. Provider error messages are mapped to
plain messages and never include the API key or raw response body. Draft text
and document excerpts are sent only to the endpoint the user configures.

### Mail Docs (`/api/mail`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/mail/options` | session | Enabled years, template names/subjects, active template, SMTP state and firm name |
| POST | `/api/mail/scan` | session | Scan saved documents for a year; body `{year_label}` |
| POST | `/api/mail/send` | session | Send documents to selected clients; body `{year_label, client_ids}` |

`GET /api/mail/options` returns `{"years","templates":[{"name","subject"}],
"active_template","smtp_configured","firm_name"}`. It never returns SMTP host,
username, password or other email settings; `smtp_configured` is true only
when both SMTP host and SMTP user are set in the vault.

`POST /api/mail/scan` requires an enabled year label and uses the server
download root and vault clients through `automation.emailer.scan_for_clients`.
It returns `{"year_label","clients":[...]}`; each client has `client_id`,
`pan`, `name`, `email`, `cc`, `has_email` and `attachments` (`name` and
`size_label` only — no local paths).

`POST /api/mail/send` requires `year_label` and at least one existing
`client_id`. It requires SMTP to be configured under **Settings → Email** (or
in the desktop app) and returns `400` with that guidance otherwise. The server
re-scans attachments for the year, requires an email address for each selected
client, uses the active template (with the stored email subject/body as
fallback) and calls `automation.emailer.send_batch`. The response is
`{"results":[{"client_id","name","status","message"}],"sent":n,"failed":m}`
where `status` is `sent` or `failed`. The send is recorded in the email log
like desktop sends.

### Activity log (`/api/activity`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/activity?limit=200` | session | Email log tail and recent download jobs |

`limit` defaults to 200 and is clamped to 1–1000. The response is
`{"email_log":[...],"jobs":[...]}`. Email log lines are masked (`PAN` first
three characters plus `XXXXXXX`) and `password`/`token` assignments are
replaced with `[hidden]` before returning. Jobs are the recent job summaries
from the server queue (at most 50, safe public fields only). When no job queue
is running, `jobs` is empty.

### Settings (`/api/settings`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/settings` | session | Full settings payload: general, assessment years, groups, web interface, AI helper, email, auto-fetch, calendar, backup |
| PUT | `/api/settings/general` | session + CSRF | Update desktop toggles and/or server output folder (`output_folder` or `reset_output_folder`) |
| PUT | `/api/settings/assessment-years` | session + CSRF | Replace the year list (`entries: [{label, enabled, year}]`); validates unique labels and AY/TY values |
| POST | `/api/settings/groups` | session + CSRF | Add a group (`{name}`); returns `201` |
| POST | `/api/settings/groups/rename` | session + CSRF | Rename a group across clients and roster (`{old_name, new_name}`) |
| POST | `/api/settings/groups/delete` | session + CSRF | Remove a group label from clients and roster (`{name}`); never deletes clients |
| PUT | `/api/settings/web` | session + CSRF | Update `enabled`, `port`, `bind_mode`, `access_mode` and/or `plugins` |
| PUT | `/api/settings/ai` | session + CSRF | Update `enabled`, `provider`, `base_url`, `model`, `instructions`, write-only `api_key` and `clear_api_key` |
| POST | `/api/settings/ai/test` | session + CSRF | Test the saved AI helper connection with a short prompt; returns `{ok, message, model}` or a friendly provider error |
| PUT | `/api/settings/email` | session + CSRF | Update SMTP fields, write-only `smtp_password`, `clear_password`, template list and `active_template` |
| PUT | `/api/settings/eproc-autofetch` | session + CSRF | Update auto-fetch schedule, scope, pacing, backoff and module toggles; recomputes next run |
| POST | `/api/settings/eproc-autofetch/clear-warnings` | session + CSRF | Clear `credential_invalid` password warnings from clients |
| PUT | `/api/settings/calendar` | session + CSRF | Update `caldav`, `ntfy` and/or `google` settings with write-only secrets and clear flags |
| PUT | `/api/settings/backup` | session + CSRF | Update backup destination, schedule, limits, inclusions, encryption and notification flags |
| POST | `/api/settings/email/test` | session + CSRF | Send a test email using saved settings plus optional form overrides; returns `{ok, message}` or a friendly SMTP error |
| GET | `/api/settings/email/export` | session | Download `AayDocCapio_EmailSettings.json` (`include_smtp`, `include_templates`, optional `templates` query filters); saved password is portable-encrypted only |
| POST | `/api/settings/email/import` | session + CSRF | Merge SMTP settings/templates from an exported JSON body (`data`, `import_smtp`, `import_templates`, optional `templates`); returns the settings payload plus `email_import` counts |
| POST | `/api/settings/calendar/caldav/test` | session + CSRF | Test CalDAV connection with saved settings plus optional form overrides; returns `calendars` |
| POST | `/api/settings/calendar/caldav/create` | session + CSRF | Create the app calendar; returns `201` with `{calendar: {name, url}}` |
| POST | `/api/settings/calendar/ntfy/test` | session + CSRF | Send a test notification to the saved or supplied ntfy settings |
| POST | `/api/settings/calendar/sync` | session + CSRF | Push open litigation deadlines to CalDAV, Google and ntfy, save result maps/status and return `calendar_sync` |
| POST | `/api/settings/calendar/google/connect/start` | session + CSRF | Start Google OAuth loopback sign-in; returns `auth_url`, `redirect_uri` and expiry |
| GET | `/api/settings/calendar/google/connect/status` | session | Poll the pending Google sign-in; saves tokens once the callback arrives |
| POST | `/api/settings/calendar/google/connect/complete` | session + CSRF | Complete Google sign-in from a pasted `redirect_url` (remote-browser fallback) |
| POST | `/api/settings/calendar/google/connect/cancel` | session + CSRF | Cancel a pending Google sign-in and close its local listener |
| POST | `/api/settings/calendar/google/disconnect` | session + CSRF | Revoke and clear Google tokens while leaving the calendar in place |
| POST | `/api/settings/calendar/google/ensure-calendar` | session + CSRF | Check or create the app Google calendar; returns `google_connect` status |
| POST | `/api/settings/web/restart` | session + CSRF | Restart the in-process web server after a short delay so saved web settings/plugins apply; returns `503` when no restart callback exists |
| POST | `/api/settings/backup/run` | session + CSRF | Run an incremental or forced full backup (`forced_full`), record `last_result` and return `backup_result`; blocked for encrypted repositories or active jobs |
| GET | `/api/settings/backup/repository?destination=` | session | Repository summary and snapshot list (no server paths) |
| POST | `/api/settings/backup/verify` | session + CSRF | Verify the newest archive against the catalog |
| GET | `/api/settings/backup/purge-preview` | session | Preview retention/size purge (`summary`, snapshot/chain ids, freed bytes, warnings) |
| POST | `/api/settings/backup/purge` | session + CSRF | Apply the retention/size purge and return deleted count/freed bytes |
| POST | `/api/settings/backup/restore-plan` | session + CSRF | Build a restore plan for `{snapshot_id, scope, destination}` (counts/conflicts/deletions, no paths) |
| POST | `/api/settings/backup/restore` | session + CSRF | Restore `{snapshot_id, scope, destination, remove_extra_files}` with a safety full backup first; returns `restart_required` |

Every mutation returns the full settings payload so the page can refresh all
sections from one response. Responses are whitelisted: SMTP/CalDAV/ntfy/Google
secrets, the AI API key and encrypted fields are absent, only `has_password`/
`has_secret`/`has_client_secret`/`has_refresh_token`/`has_api_key` booleans are
returned, the output folder and backup destination paths are reported only as
configured booleans/labels, and the access token is never echoed. Validation
errors return `400` with plain messages (for example invalid port, time format,
SMTP host/user missing, duplicate group/year/template names, unknown active
template, backup folder missing when enabling, invalid weekdays or unsafe
backup include/exclude paths, an unsupported AI provider, a non-http(s) AI base
URL or enabling the AI helper without a model). The AI helper settings live
under vault setting `ai_helper` with `api_key_enc` encrypted by the vault key;
blank keys keep the saved key and `clear_api_key` removes it. The year list is
written atomically to `assessment_years.json` beside the vault; all other
settings use the existing vault settings methods.

### Help and updates (`/api/help`, `/api/system`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/help/manual` | session | Full self-contained user manual HTML generated from `ui.user_manual` (cached in memory) |
| GET | `/api/system/updates` | session | Check GitHub releases for a newer version and report `update_available`, `latest_version` and `release_url` |

## Plugins and dashboard layout

### Dashboard layout

`GET /api/preferences` returns `{"profile", "theme", "default_page",
"dashboard"}`. `PUT /api/preferences` accepts `{theme?, default_page?,
dashboard?}`; `dashboard` is `{"widgets": [{"id", "w", "h", "order",
"hidden"}]}`. The server validates the layout (list of at most 60 unique
widget ids, integer sizes and order) and clamps width to 1–3, height to 1–4
and order to 0–9999. `default_page` must be one of the built-in page paths in
`server/prefs.py` (`/`, `/clients`, `/downloads`, `/documents`,
`/income-tax`, `/income-tax/proceedings`, `/income-tax/computation`, `/gst`,
`/gst/proceedings`, `/tds`, `/litigation`, `/litigation/drafting`, `/mail`,
`/activity`, `/help`, `/settings`); any other value returns `400`. Layouts are
stored per profile in
`web_preferences.json`.
The dashboard grid merges saved entries with `/api/registry` widgets, applies
defaults for new widgets, hides unknown ids, and lets staff move, resize,
hide, re-add and reset cards in edit mode.

### Registry and plugin SDK

`server/registry.py` builds the navigation and widget registry at server
startup. Built-in nav items are Dashboard, Clients, Income Tax, GST, TDS,
Litigation, Mail Docs, Activity Log, Help and Settings; Downloads and
Documents are tabs inside the Income Tax, GST and TDS workspaces. Built-in
widgets cover client count, queue status, recent jobs, server status and a
welcome note.

Local plugins are discovered under `plugins/` (a folder whose name does not
start with `_` or `.` and that contains `__init__.py` or `plugin.py`). Enabled
plugins are read from the vault setting `web_plugins` — a list or a
comma-separated string of plugin folder names; the default is empty (all
plugins off). Each plugin module exposes `register(api)` and can call:

- `api.add_nav(item)` — add a navigation entry;
- `api.add_widget(manifest)` — add a dashboard widget;
- `api.add_router(router)` — add a FastAPI router (mounted with the session
  authentication dependency, like the other `/api/*` routes).

Aliases `api.nav`, `api.widget` and `api.router` are available. A plugin that
is missing, fails to import, raises in `register`, or does not define
`register(api)` is logged and skipped without stopping the server. A module
with a `router` and optional `NAV`/`WIDGETS` attributes is also accepted.

Widget manifest fields: `id`, `title`, `description`, `kind`,
`defaultSize` (`{w, h}`), `minSize` (`{w, h}`), `order`, and optional
`dataEndpoint`, `configSchema`, `permissions`, `plugin`. Nav items accept
`id`, `label`, `path`, `icon`, `available`, and optional `dataEndpoint`,
`plugin`.

The frontend renders any widget with a `dataEndpoint` through a generic
renderer (`PluginDataWidget` in `web/src/widgets/builtins.tsx`) that fetches
JSON from that endpoint: `{markdown, items}` renders a markdown/list card,
`{value, hint}` renders a stat card, and `{items}` renders a list. Plugin nav
entries with a `dataEndpoint` use a generic plugin page that accepts
`{title, markdown, items, value, hint}`. A plugin can therefore add a new page
and widget without changing any core frontend file or rebuilding the app.

### Sample plugin

`plugins/sample_notice/` is the example plugin. It registers:

- nav entry `/sample-notice` ("Sample Notice");
- page endpoint `/api/plugins/sample_notice/notice`;
- dashboard widget `sample-plugin-notice` ("Sample plugin notice").

It is disabled by default. Enable it in desktop **Settings → Web Interface
(LAN)** or in the web Settings page under **Web & plugins** with the checkbox
**"Enable sample plugin (Sample Notice widget and page)"** (both store
`sample_notice` in the `web_plugins` vault setting), or set `web_plugins` to
`sample_notice` or `["sample_notice"]`, then apply and restart the web server.
The new menu entry and widget appear without rebuilding the frontend.

### Write your own plugin

Create `plugins/my_notice/__init__.py` (synthetic content only — never real
client data):

```python
from fastapi import APIRouter

PLUGIN = {"name": "My Notice", "description": "Example local plugin."}

router = APIRouter(prefix="/api/plugins/my_notice", tags=["plugins"])


@router.get("/summary")
def summary():
    return {
        "value": 3,
        "hint": "Example items shown by a plugin widget.",
        "markdown": "This card comes from plugins/my_notice.",
        "items": ["First example item", "Second example item"],
    }


def register(api) -> None:
    api.add_router(router)
    api.add_nav({
        "id": "my-notice",
        "label": "My Notice",
        "path": "/my-notice",
        "icon": "file-text",
        "dataEndpoint": "/api/plugins/my_notice/summary",
    })
    api.add_widget({
        "id": "my-notice-widget",
        "title": "My notice",
        "description": "Example plugin widget.",
        "kind": "stat",
        "dataEndpoint": "/api/plugins/my_notice/summary",
        "defaultSize": {"w": 2, "h": 2},
        "minSize": {"w": 1, "h": 1},
        "order": 60,
    })
```

Then add `my_notice` to the `web_plugins` vault setting (or an equivalent
desktop checkbox) and restart the web server.

## How jobs run (desktop coexistence)

The desktop app and the web interface share one automation layer:

- **Shared batch runner** — `core/batch_runner.py` (`run_batch` with
  `BatchHooks`) contains the batch loop extracted from the desktop app: login,
  document handlers in the same order, one transient-error retry, terminal
  status persistence (`vault.record_download`) and log-history recording. The
  desktop adapter in `app.py` and the web job runner in `server/job_runner.py`
  both call it. Behaviour and status strings stay identical between both UIs.
- **One automation gate** — `core/automation_gate.py` exposes the process-wide
  `AUTOMATION_GATE`. Only one browser batch runs at a time across desktop and
  web. If a web job is running, starting a desktop batch shows a clear "already
  running" message. If a desktop batch is running, a queued web job waits and
  reports that it will start when the gate is free. The gate is released even
  when a job fails or is stopped.
- **Web job queue** — `core/jobs.py` (`JobQueue`) runs one FIFO worker thread on
  the web server's asyncio runtime loop (`server/runtime.py` on the background
  server thread). One job runs at a time; other jobs wait in order with
  `queue_position`. `stop` sets a cancellation event and cancels the running
  asyncio task. Recent job history (up to 50 jobs, without credentials) is
  saved to `web_jobs.json` next to the vault; jobs interrupted by a server
  restart are marked stopped on reload. Stopping the server stops queued jobs
  and cancels a running job.
- **Per-job browser** — the web runner creates a fresh `BrowserManager` for
  each job and runs it headless (`interactive=False`), with no shared browser
  singleton. The desktop keeps its own PyQt window/thread and browser manager.
  Web 26AS downloads convert TXT files to Excel/HTML after the batch, like the
  desktop.
- **Shared vault lock** — every `VaultManager` for the same vault path uses the
  same re-entrant lock from `core/vault_lock.py`, so a web edit, a job status
  write and a desktop change cannot overwrite each other's read-modify-write
  updates.

## Frontend development

End users do not need Node; built assets live in `web/dist` and are committed.
Contributors need Node 20+ (CI uses Node 22) and npm.

```bash
# 1. Run the desktop app (starts the API on 127.0.0.1:8765 or the LAN IP)
# Windows (from the repo root, using the project virtualenv):
.venv\Scripts\python app.py
# macOS/Linux/WSL:
.venv/bin/python app.py

# 2. In another terminal, start the Vite dev server (proxies /api to 127.0.0.1:8765)
cd web
npm install
npm run dev

# Checks and production build
cd web
npm run typecheck && npm run test && npm run build
```

Commit the updated `web/dist` with frontend changes. CI rebuilds it and fails
if the committed output is stale.

## Testing

Run the backend tests and checks from the repository root:

```powershell
# Windows (PowerShell), using the project virtualenv
.venv\Scripts\python -m pytest tests/web -q
.venv\Scripts\python -m pytest test_no_real_identifiers.py test_theme_contrast.py -q
.venv\Scripts\python scripts/check_licenses.py
```

On macOS/Linux/WSL use `.venv/bin/python` in place of
`.venv\Scripts\python`. The frontend checks and production build are:

```bash
cd web
npm run typecheck && npm run test && npm run build
```

Desktop smoke check: start `.venv\Scripts\python app.py`, confirm the desktop
app opens normally and the log shows the web interface state. With the web
interface enabled, open the browser UI and confirm Clients loads and the
sidebar has no Downloads or Documents item; open the tax Downloads and
Documents tabs inside Income Tax/GST/TDS instead. Start a short web job with a
safe/synthetic client and confirm a desktop batch start is refused until it
finishes. In a tax Documents tab choose a synthetic client with saved files and
confirm folders list, single download, zip download and conversion work; check
traversal paths are refused. Check the workspace tabs: Income Tax quick links
open the Downloads tab with the matching document type selected and saved
return status/challans load; TDS shows saved challans and downloads a copy; GST
overview/preview/reconciliation work for a synthetic client with stored returns
and traversal paths are refused; the Dashboard KPI cards open Clients, Activity
Log and filtered Litigation views; e-Proceedings and GST Notices & Orders show
the deadline-sorted action queue, KPI filters and case due badges; Litigation
shows the next hearing focus card and opens its case; Drafting has no template
gallery or Standards tab while writing, opens templates only from New draft,
shows linked documents in Case, flags pre-filing checks and jumps to a field;
set up an AI helper in Settings and confirm the helper tab shows the model,
sends a prompt and inserts a reply (or confirm the off state links to Settings);
Litigation adds a matter, hearing and note; Mail Docs warns when SMTP is not configured, scans
clients, and sends a test email only when SMTP is configured; Activity Log
shows jobs and masked email log lines; Help shows version and sign-in mode.
Edit the dashboard layout, reload and confirm it persists per profile. Set a
workspace page such as Income Tax as the default page and confirm it opens
after reload. Enable the sample plugin in desktop Settings and confirm the
Sample Notice page and widget appear. With the web interface disabled in
Settings, confirm `python app.py` opens no port and desktop downloads still
work.

All tests use synthetic placeholders such as `Sample Client`, `AABCP1234F` and
`testpass`. Never add real client data to fixtures, docs or screenshots.

## Packaging

Windows Nuitka builds include `web/dist` and the `server` package plus the
Uvicorn/FastAPI/Starlette modules; macOS PyInstaller builds add `web/dist` and
collect the server/Uvicorn submodules. Briefcase metadata lists `server` and
`web/dist`. Local plugins live under `plugins/`; include that folder in packaged
builds if plugins are distributed, and update the build scripts if a new
runtime data folder is added.

Packaging smoke: after building the Windows installer (when the Nuitka
toolchain is available), install/run it and open the web interface from another
device to confirm the bundled `web/dist` and server modules work without Node
or a Python environment.

## Troubleshooting

| Symptom | What to check |
|---|---|
| "Port 8765 is already in use" | Choose another port in Settings and apply. |
| Page shows "web interface files are not built yet" | Run `cd web && npm install && npm run build`, then restart AayDocCapio (not needed in packaged builds). |
| Other devices cannot connect | Confirm bind mode is Local network (LAN), use the LAN URL (not 127.0.0.1), and allow the port through the firewall. |
| Login says "Incorrect access token" | Copy the current token from desktop Settings; regenerate it if it was replaced. |
| "Too many tries" | Wait for the lockout to finish (it grows after repeated failures), then try again. |
| A web job waits before starting | A desktop or web download already holds the shared automation gate; wait for it to finish. |
| Desktop says a download is already running | A web job is running; wait for it to finish or stop it from the Downloads tab inside the matching tax workspace in the browser. |
| "Could not import that file" | Use `.xlsx` or `.csv` with the template columns and check the returned `errors` list. |
| A Documents tab shows "No downloaded files were found" | Check the download folder is set to the same folder where downloads were saved and that the client's PAN/GST/TDS username matches the folder name. |
| A file or folder is refused in a Documents tab | Paths outside the client's own folders, and symlinks or Windows junctions/reparse points, are rejected on purpose. |
| A plugin menu item or widget does not appear | Check the folder is under `plugins/`, the plugin id is in the `web_plugins` setting (Settings → Web & plugins or desktop Settings), and apply/restart the web server. Check the Activity Log for `[Web] Plugin ...` messages. |
| AIS JSON conversion says PAN and date of birth are needed | Save the client's PAN and date of birth in Clients first; conversion uses the vault values on the server. |
| Dashboard changes did not save | Set a profile display name first; layouts are saved per profile in `web_preferences.json`. |
| Mail Docs says email is not set up yet | Configure SMTP under Settings → Email (or in the desktop app); the web page can still scan clients without SMTP. |
| Drafting AI helper is off or says it needs a model | Open Settings → AI helper, choose a provider, enter the model and base URL, save, then test the connection. Check the API key if the provider rejects the request. |
| AI helper cannot reach the provider | Check the base URL and network from the server computer. Local model servers must be running and allow requests from the server. |
| Mail Docs send fails for a client | Check the client has an email address and saved documents for the selected year, then scan again; per-client results show the failure reason. |
| Income Tax return status is empty | Use **Live portal check** on the Income Tax Overview tab (or run a filed-returns download) to populate it. |
| TDS page cannot generate a new challan | Generating TDS/TCS challans remains a desktop action; the web page lists and downloads saved challans, and its Downloads tab starts the TDS challan download preset. |
| GST reconciliation cannot be generated | Download the required GST returns for that client, year and GSTIN first; the workbook is built from stored returns only. |
| GST or challan file download is refused | Paths with `..`, absolute/drive parts, links/junctions or files outside the client's own folder (or not in the challan index) are rejected on purpose. |
| e-Proceedings files cannot be found in Income Tax | Download e-Proceedings using the Income Tax quick link, then browse the saved files in the Income Tax Documents tab. |
| Activity Log shows no email lines | No emails have been logged yet, or the email log file does not exist; send a test mail or check desktop email activity. |
| LAN URL missing or wrong after switching networks | Save the choice and use Apply and restart server in Settings -> Web & plugins (or reopen desktop Settings); if no LAN address exists the app falls back to 127.0.0.1. |
| Want no network listener at all | Turn off Enable web interface or choose This device only. |
