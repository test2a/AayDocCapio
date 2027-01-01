# Web Interface (Local LAN)

AayDocCapio can serve a browser interface from the running desktop app so staff
can use it from another computer, tablet or phone on the same local network.
The PyQt6 desktop app stays installed and keeps working normally.

Phase 1 provides the server, access gate, dashboard shell, theme/profile
settings, client management (list/add/edit/delete, import/export, template) and
download jobs with live progress and logs (queue, stop, SSE events). Phase 2
adds the Documents page for browsing, downloading and converting saved files,
and Phase 4 adds editable dashboard layouts and the local plugin SDK with a
sample plugin. Workspace screens remain in Phase 3 (see the plan referenced in
the ADR).

## Starting and stopping

`python app.py` starts the web interface automatically. On startup the Activity
Log shows one of:

- `[Web] Web interface running at http://192.168.1.20:8765`
- `[Web] Reachable on your local network at ...`
- `[Web] Warning: access is open on the local network...`
- `[Web] Web interface is disabled in Settings.`
- `[Web] Could not start ...` (the desktop app keeps running)

Open **Settings → Web Interface (LAN)** in the desktop app to:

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

## What you can do in the browser

After opening the address (and signing in with the access token when token mode
is enabled), the left menu has, in order: Dashboard, Clients, Downloads,
Documents, Settings.

- **Dashboard** — client count, active and queued job counts, recent jobs and
  the server URLs. **Edit dashboard** lets you move cards (drag or Move
  up/down), resize them (width 1–3, height 1–4), remove them (hidden, not
  deleted, and addable again from "Add a widget") and **Reset layout**. The
  layout is saved for the current browser profile.
- **Clients** — search, filter and sort clients; add, edit or delete a client.
  Passwords and dates of birth can be entered when adding or editing, but are
  never shown again by the browser API. **Import** accepts `.xlsx` or `.csv`
  files using the same columns as the desktop import. **Template** downloads a
  blank `.xlsx`; **Export** downloads `AayDocCapio-clients.xlsx` containing the
  current clients, including passwords in plain text — handle that file like
  the desktop export.
- **Downloads** — pick clients, years and document types, start a job and watch
  each client/year row update live with the log pane. Jobs run one at a time in
  order; extra jobs queue with their position shown. **Stop** cancels a queued
  job immediately or asks a running job to stop. Recent jobs remain listed
  after completion.
- **Documents** — choose a client and one of that client's saved folders, then
  browse the files with size and modified time. Download one file or the whole
  folder as a zip. 26AS TXT files can be converted to Excel + HTML and AIS JSON
  files to Excel, using the vault PAN/DOB on the server; the new files appear in
  the same folder. Files stay in the configured server download folder;
  downloading sends a copy to the browser device. Only configured client
  folders are listed.
- **Settings** — choose the theme and default page for the current browser
  profile; preferences (including the dashboard layout) are saved in
  `web_preferences.json` on the server. The default page options include
  `/documents`.

Local plugins can add extra menu entries such as **Sample Notice** when enabled
in desktop Settings; see [Plugins and dashboard layout](#plugins-and-dashboard-layout).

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
- Plugins are local Python code in the `plugins/` folder and are disabled by
  default; enable only plugins you trust. Enabled plugin routers are mounted
  with the same session authentication dependency as the rest of the API, and
  a broken or missing plugin is logged and skipped.
- Changing any web setting restarts the server; browser sessions are in memory
  and must sign in again in token mode.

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

All responses are JSON except the static frontend and the client
export/template/import files. Data endpoints require a session (implicit in
open mode, after login in token mode). Mutating requests must send
`X-Requested-With: AayDocCapioWeb`.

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

## Plugins and dashboard layout

### Dashboard layout

`GET /api/preferences` returns `{"profile", "theme", "default_page",
"dashboard"}`. `PUT /api/preferences` accepts `{theme?, default_page?,
dashboard?}`; `dashboard` is `{"widgets": [{"id", "w", "h", "order",
"hidden"}]}`. The server validates the layout (list of at most 60 unique
widget ids, integer sizes and order) and clamps width to 1–3, height to 1–4
and order to 0–9999. Layouts are stored per profile in `web_preferences.json`.
The dashboard grid merges saved entries with `/api/registry` widgets, applies
defaults for new widgets, hides unknown ids, and lets staff move, resize,
hide, re-add and reset cards in edit mode.

### Registry and plugin SDK

`server/registry.py` builds the navigation and widget registry at server
startup. Built-in nav items are Dashboard, Clients, Downloads, Documents and
Settings; built-in widgets cover client count, queue status, recent jobs,
server status and a welcome note.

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
(LAN)** with the checkbox **"Enable sample plugin (Sample Notice widget and
page)"** (which stores `sample_notice` in the `web_plugins` vault setting), or
set `web_plugins` to `sample_notice` or `["sample_notice"]`, then apply and
restart the web server. The new menu entry and widget appear without rebuilding
the frontend.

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
interface enabled, open the browser UI and confirm Clients and Downloads load;
start a short web job with a safe/synthetic client and confirm a desktop batch
start is refused until it finishes. Open Documents for a synthetic client with
saved files and confirm folders list, single download, zip download and
conversion work; check traversal paths are refused. Edit the dashboard layout,
reload and confirm it persists per profile. Enable the sample plugin in desktop
Settings and confirm the Sample Notice page and widget appear. With the web
interface disabled in Settings, confirm `python app.py` opens no port and
desktop downloads still work.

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
| Desktop says a download is already running | A web job is running; wait for it to finish or stop it from Downloads in the browser. |
| "Could not import that file" | Use `.xlsx` or `.csv` with the template columns and check the returned `errors` list. |
| Documents shows "No downloaded files were found" | Check the download folder is set to the same folder where downloads were saved and that the client's PAN/GST/TDS username matches the folder name. |
| A file or folder is refused in Documents | Paths outside the client's own folders, and symlinks or Windows junctions/reparse points, are rejected on purpose. |
| A plugin menu item or widget does not appear | Check the folder is under `plugins/`, the plugin id is in the `web_plugins` setting, desktop Settings has the plugin enabled, and apply/restart the web server. Check the Activity Log for `[Web] Plugin ...` messages. |
| AIS JSON conversion says PAN and date of birth are needed | Save the client's PAN and date of birth in Clients first; conversion uses the vault values on the server. |
| Dashboard changes did not save | Set a profile display name first; layouts are saved per profile in `web_preferences.json`. |
| LAN URL missing or wrong after switching networks | Reopen Settings and click Apply & Restart; if no LAN address exists the app falls back to 127.0.0.1. |
| Want no network listener at all | Turn off Enable web interface or choose This device only. |
