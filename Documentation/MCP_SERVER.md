# Local MCP Server (F-75)

AayDocCapio includes a local Model Context Protocol (MCP) server so AI
assistants and MCP clients (Claude Desktop, Cursor, VS Code extensions, custom
scripts) can read saved tax data and start approved AayDocCapio jobs without
driving the desktop window. The server is local-only, off by default, read-first
and audited.

The same server can run:

- **inside the desktop app** - Streamable HTTP on `127.0.0.1:8766/mcp` when
  enabled in Settings (desktop or web Settings), sharing the vault and running
  jobs with the desktop and web app; or
- **from the command line** - `python -m server.mcp` (stdio by default, or
  `--transport http`), sharing the same vault and audit log.

Nothing is exposed on the local network. The MCP server binds only to
`127.0.0.1` and never imports Qt.

---

## Setup

### Requirements

- Python 3.11+ with the packages in `requirements.txt` (includes `mcp==1.30.0`).
- A local vault (`tax_vault.json`). The desktop app normally creates it in its
  app-data folder; pass `--vault <path>` to the CLI to use a different vault.

### Desktop Settings

Open **Settings -> MCP Server (Local AI Tools)**:

- **Enable MCP server** - starts the Streamable HTTP listener on
  `127.0.0.1:<port>`. Off by default.
- **Allow write actions** - enables the `write` and `destructive` tools. Every
  call still needs `confirm: true`. Off by default; turning it off takes effect
  immediately without restarting.
- **Trusted agent full data access** - optional, off by default. When enabled,
  trusted local agents receive raw tool results, including unmasked PAN, email,
  DOB, vault credentials and portal credential fields, absolute local paths and
  full progress/details. Use only with agents you fully trust. The change takes
  effect live without restarting, and turning it off restores sanitized output
  immediately. The audit log and `audit_list` stay redacted even in full mode.
- **Allow credential tools** - optional, off by default, and separate from both
  write actions and full data access. When enabled, connected local agents may
  call the dedicated `credentials_get`, `credentials_wrong_list` and
  `credentials_upsert` tools to read stored portal credentials, list only
  rejected logins, and update credentials (for example to fix wrong passwords or
  onboard clients). This is the explicit opt-in exception to password
  redaction: no other tool returns passwords because of this switch. Updates
  still require write actions and `confirm: true`. Every credential call is
  audited with the tool, client id(s) and timestamp, never passwords; errors
  and `audit_list` stay redacted. The toggle takes effect live without
  restarting — turn it off as soon as the task is done.
- **Port** - 1024 to 65535, default `8766`. It must be different from the web
  interface port. The address is always `127.0.0.1` only.
- **Status** - shows Running or Stopped, the URL, the number of connected
  clients, the data mode (sanitized or full raw data) and any startup error. It
  refreshes automatically.
- **Connection details** - a copyable client snippet (token shown as a
  placeholder) and the URL. The access token has **Copy** and **Regenerate**
  buttons; the real token is never shown in the web API, logs or audit log.
- **Apply / restart** - saves the settings and starts, stops or restarts the
  server. Start/stop writes a clear line to the Activity Log, for example:

```
[MCP] Server running at http://127.0.0.1:8766/mcp
[MCP] Bound to this device only (127.0.0.1); other devices cannot connect.
[MCP] Read-only mode. Turn on write actions in Settings > MCP Server to allow changes.
[MCP] Access token is required. Copy the connection details from Settings > MCP Server, or run python -m server.mcp --show-token.
```

Turning the server off closes the port. If the desktop app is disabled or an
MCP client disconnects in the middle of a job, the desktop app and web
interface keep working normally.

### Web Settings

The browser Settings page has an **MCP server** section with the same status
card, enable/write/full-data/credential-tools/port controls, token rotate button
and connection snippet. The web API endpoints are:

| Method and path | Purpose |
|---|---|
| `GET /api/settings/mcp` | Read the MCP settings and live status. The access token is never returned. |
| `PUT /api/settings/mcp` | Save `enabled`, `port`, `write_enabled`, `full_data_enabled` and/or `allow_credentials`, then start/stop/restart the server if it is running in the desktop app. |
| `POST /api/settings/mcp/rotate-token` | Replace the access token. Returns only a status message; copy the new token from desktop Settings. |
| `POST /api/settings/mcp/restart` | Restart the in-process MCP server with the saved settings. |

Mutating `/api/*` calls require the `X-Requested-With: AayDocCapioWeb` header,
like the rest of the web API. The response `mcp` block includes `enabled`,
`port`, `write_enabled`, `full_data_enabled`, `allow_credentials`, `running`,
`host`, `url`, `connected_clients`, `effective_write_enabled`,
`effective_full_data_enabled`, `effective_credentials_enabled`,
`token_configured`, `managed`, `error`, `client_config`, `snippet` and
`restart_required`, but never the real token.

### Command line

Run the standalone server from the project folder with the same Python
environment:

```powershell
# stdio transport (default) - for clients that launch the server themselves
python -m server.mcp

# Streamable HTTP on 127.0.0.1
python -m server.mcp --transport http

# Use a specific vault and port
python -m server.mcp --vault "<path to tax_vault.json>" --port 8766

# Print copyable client configuration (real token is never printed here)
python -m server.mcp --print-config
python -m server.mcp --transport http --vault "<path to tax_vault.json>" --print-config

# Access token helpers
python -m server.mcp --show-token
python -m server.mcp --rotate-token
```

Options:

- `--transport stdio|http` - `stdio` is the default; `http` logs the URL and
  security lines above.
- `--vault <path>` - vault file to use. Defaults to the app-data
  `tax_vault.json`.
- `--port <n>` - HTTP port for this run only (not saved to the vault).
- `--write` - allow write and destructive tools for this run. Without it, the
  saved `Allow write actions` setting applies.
- `--full-data` - return raw unsanitized tool results for this run without
  changing the saved setting. Without it, the saved **Trusted agent full data
  access** setting applies (off by default).
- `--allow-credentials` - allow the dedicated `credentials_*` tools for this
  run without changing the saved **Allow credential tools** setting. Off by
  default and independent of `--full-data`; `credentials_upsert` still needs
  write mode and `confirm: true`, and the audit log stays redacted.
- `--log-file <path>` - also write status lines to a file. Stdout is never used
  for logs, because stdio carries JSON-RPC on stdout.
- `--print-config`, `--show-token`, `--rotate-token` - print and exit.

`python -m server.mcp --help` lists all options. On Ctrl+C the HTTP server logs
`[MCP] Stopping MCP server...` and `[MCP] Stopped.`

---

## Client configuration

The snippets below use placeholders only. Replace `<your MCP access token>`
with the token copied from **Settings -> MCP Server** (or printed by
`--show-token`), and replace `<path to tax_vault.json>` with the vault path only
if you use a non-default vault. In the desktop app the HTTP server must already
be enabled and running; for stdio the client launches the server itself.

### Claude Desktop (stdio)

Edit `claude_desktop_config.json` and add the server under `mcpServers`.
Use the full path to the Python interpreter that has `requirements.txt`
installed if `python` is not on the client's PATH.

```json
{
  "mcpServers": {
    "aaydoc-capio": {
      "command": "python",
      "args": [
        "-m",
        "server.mcp",
        "--transport",
        "stdio",
        "--vault",
        "<path to tax_vault.json>"
      ]
    }
  }
}
```

Restart Claude Desktop after saving. Stdio trusts the local parent process and
uses the saved `Allow write actions`, `Trusted agent full data access` and
`Allow credential tools` settings; pass `--write`, `--full-data` or
`--allow-credentials` in `args` to override them for that run. The server must
be started from the project folder (or with the project installed so
`server.mcp` is importable).

### Cursor (Streamable HTTP)

Add this to `.cursor/mcp.json` (project or user config). The bearer token is
sent with each request; the server rejects missing or wrong tokens with `401`.

```json
{
  "mcpServers": {
    "aaydoc-capio": {
      "url": "http://127.0.0.1:8766/mcp",
      "headers": {
        "Authorization": "Bearer <your MCP access token>"
      }
    }
  }
}
```

Use the port shown in Settings if it is not `8766`. Restart Cursor or reconnect
the server after changing the token.

### VS Code (Streamable HTTP)

Create `.vscode/mcp.json` (or use the MCP: Add Server command):

```json
{
  "servers": {
    "aaydoc-capio": {
      "type": "http",
      "url": "http://127.0.0.1:8766/mcp",
      "headers": {
        "Authorization": "Bearer <your MCP access token>"
      }
    }
  }
}
```

Start the server from the MCP view or by enabling it in desktop Settings.

### Copyable snippet

Desktop and web Settings can copy the same JSON snippet (`client_config.http`
or `client_config.stdio`) with a placeholder token. When **Allow credential
tools** is on, the stdio snippet includes `--allow-credentials`; the HTTP snippet
uses the saved setting and does not change. `python -m server.mcp
--print-config` prints the stdio snippet; add `--transport http` for the HTTP
snippet, `--full-data` to include the raw-data flag, or `--allow-credentials`
to include the credential-tools flag. The real token is never embedded in a
snippet automatically.

---

## Tool catalogue

All tool results are JSON text plus `structuredContent`. Successful calls
return `{ "ok": true, "tool": "<name>", "result": ... }`. Failed calls set
`isError: true` and return `{ "ok": false, "tool": "<name>", "error": { "code": "...", "message": "...", "details"?: ... } }`.

By default every result is sanitized as described under **Security model**.
When **Trusted agent full data access** is enabled (or `--full-data` is
passed), tools and resources return raw fields such as `pan`, `email`, `dob`,
vault credentials (`password`, `gst_username`, `gst_password`,
`tds_username`, `tds_password`, `cc`), raw portal responses, absolute paths and
full logs. The audit log remains redacted in both modes.

The `credentials_*` tools below are a separate, narrower opt-in: **Allow
credential tools** (`mcp_allow_credentials`, off by default) or the CLI flag
`--allow-credentials`. They are the only tools that may return stored password
fields because of that setting, and they never expose passwords in errors or
the audit log. This is the explicit exception to the default password-redaction
rule; ordinary tools are unchanged.

### Read tools (always available)

| Tool | Required arguments | Purpose |
|---|---|---|
| `system_info` | - | Server name, version, transport, write-mode and full-data state, vault counts and job queue state. |
| `server_status` | - | Live MCP status, job counts, full-data state and available tool names. |
| `clients_list` | - | Search/filter clients by name, PAN, group or id. Sanitized projection by default; raw fields in full-data mode. |
| `clients_get` | `client_id` | One client by id; sanitized by default, raw in full-data mode. |
| `documents_folders` | `client_id` | Year and extra document folders for a client (safe folder ids by default; disk folder ids, names and paths in full-data mode). |
| `documents_list` | `client_id` (optional `folder`) | Files in one client folder: relative paths, names, sizes, types and modified times; absolute folder in full-data mode. |
| `drafting_overview` | - | Built-in draft templates, standard clauses/prayers and saved draft summaries. |
| `draft_get` | `draft_id` | One saved draft with content and snapshot metadata. |
| `activity_get` | - | Recent email log lines and download jobs; sanitized by default, raw lines in full-data mode. |
| `jobs_list` | - | Recent download and return-status jobs with progress and status. |
| `jobs_get` | `job_id` | One job with progress, per-row status and logs (sanitized by default, full output/logs in full-data mode). |
| `audit_list` | - | Recent MCP audit entries, newest first, arguments always redacted. |
| `gst_overview` | `client_id` | Stored GST returns, ledger windows, GSTINs and report codes (GSTINs masked by default, raw in full-data mode). |
| `gst_return_preview` | `client_id` | Parsed tables of one stored GST return (choose by `fy`, `period`, `report_code` and/or `gstin`). |
| `gst_report` | `client_id`, `fy`, `report_code` | Reconciliation report tables, KPIs and coverage built from stored returns. No workbook is written. |
| `litigation_overview` | - | Litigation KPIs, cases, events and matters from downloaded documents and the litigation store. |
| `litigation_matters` | - | Litigation matters with fee totals, optionally filtered. |
| `computation_get` | `client_id`, `year_type`, `value` | Computation of Income rows, reconciliation and coverage from downloaded ITR JSON, 26AS and AIS. |
| `income_tax_return_status` | - | Saved return filing status rows, optionally filtered by assessment year or client. |
| `challans_list` | `kind` | Saved Income Tax or TDS/TCS challan files (relative ids by default, absolute paths in full-data mode). |
| `proceedings_list` | - | Income Tax e-Proceedings and GST proceedings cases; sanitized by default, raw/complete in full-data mode. |

### Write tools (`Allow write actions` + `confirm: true`)

| Tool | Purpose |
|---|---|
| `jobs_start` | Queue a download batch or return-status job for selected clients, years and document types. Returns a job id; monitor with `jobs_get`. |
| `jobs_stop` | Cancel a queued or running job. Safe to repeat on a finished job. |
| `drafts_create` | Save a new drafting document from a template or supplied content. |
| `clients_upsert` | Add a client, or update an existing client by id. Credentials are stored only in the encrypted vault and are never returned. |

### Destructive tools (`Allow write actions` + `confirm: true`)

| Tool | Purpose |
|---|---|
| `clients_delete` | Quarantine-delete a client and move its downloaded files to `_Deleted Clients`. |
| `drafts_delete` | Permanently delete a saved draft. |

### Credential tools (`Allow credential tools`, off by default)

These tools exist for explicit AI-agent fixes to rejected portal logins and for
client onboarding. They require **Allow credential tools**
(`--allow-credentials` for a CLI run). They are independent of full data access; `credentials_upsert`
additionally requires **Allow write actions** and `confirm: true`.

| Tool | Required arguments | Purpose |
|---|---|---|
| `credentials_get` | - (optional `client_id`) | Return full credential records for one client or all clients: identity fields, portal usernames/passwords, enable flags, `credential_invalid` and any `wrong_credentials` failure details. |
| `credentials_wrong_list` | - | List only clients/portals whose saved login was rejected: client identity, portal, username, reason, first flagged time and last failed attempt. Never includes passwords. |
| `credentials_upsert` | credential fields + `confirm: true` (and `id` to update) | Create a client (omit `id`) or update stored credentials on an existing client. Omitted fields keep their values. Supplying `password`, `gst_password`/`gst_username` or `tds_password`/`tds_username` clears that portal's wrong-password flag so automatic sync can resume; response reports `cleared_portals`. Passwords are never logged. |

While enabled, each credential call is audited with the tool name, touched
client id(s), outcome and timestamp; passwords never enter the audit entry,
`audit_list` or error details.

### Resources

| URI | Contents |
|---|---|
| `aaydoc://capabilities` | Server version, write mode, full-data state and the tool catalogue with tiers. |
| `aaydoc://clients` | Client list (sanitized by default, raw in full-data mode). |
| `aaydoc://jobs` | Recent job summaries. |
| `aaydoc://status` | Server status. |

Resource reads are audited like tool calls.

---

## Permissions and confirmation

Tools have one of three tiers: `read`, `write`, `destructive`.

- **Read** tools work whenever the server is reachable.
- **Write** and **destructive** tools require **both**:
  1. write mode on - the vault setting `mcp_write_enabled` (Settings ->
     MCP Server -> Allow write actions), or `--write` for a standalone run; and
  2. `"confirm": true` in the tool arguments on every call.

Checks run in this order: credential-tools toggle (for `credentials_*` tools),
write-mode toggle, argument validation, then the `confirm` flag. A client cannot
turn write mode or credential access on through MCP. Structured error codes:

| Code | Meaning |
|---|---|
| `credentials_disabled` | A `credentials_*` tool was called while **Allow credential tools** is off (and `--allow-credentials` was not passed). |
| `write_mode_disabled` | Write actions are off in Settings (or `--write` was not passed). |
| `invalid_arguments` | Argument type, required field, enum or unexpected field failed validation; `details` lists the reasons. |
| `confirmation_required` | A write tool was called without `"confirm": true`. |
| `not_found` | Unknown tool, client, draft, job or folder. |
| `permission_denied` | The action is not permitted for this server. |
| `unavailable` | The service needed for the tool is not available. |
| `internal_error` | Unexpected failure; no stack trace or secret is returned. |

Turn write mode off in Settings to block write and destructive tools
immediately without stopping the server; turning off **Allow credential tools**
blocks the credential tools immediately the same way. Destructive tools use the
same quarantine path as the desktop and web apps; raw browser control, SQL,
shell and arbitrary file reads/writes are not exposed. Stored portal credentials
are exposed only through the opt-in `credentials_*` tools and setting described
above.

---

## Security model

- **Local only.** The HTTP transport binds `127.0.0.1` only. There is no LAN
  bind mode and no hosted/public mode.
- **Bearer token.** Every HTTP request to `/mcp` must send
  `Authorization: Bearer <token>`. The token is generated on first use, stored
  encrypted in the vault as `mcp_access_token_enc`, compared in constant time
  and never returned by the web API, written to logs or recorded in the audit
  log. Rotate it from Settings or `python -m server.mcp --rotate-token`; the
  running HTTP server picks up the new token immediately.
- **Request checks.** DNS-rebinding protection restricts `Host` to `localhost`
  / `127.0.0.1` (plus port) and rejects unexpected `Origin` headers. Bad Host
  returns `421`, bad Origin returns `403`, missing/wrong token returns `401`,
  and unknown paths return `404` JSON. Failed authentication attempts are
  audited. Stdio transport trusts the local parent process.
- **Redaction by default.** Tool results are redacted recursively before they
  leave the server and before they are audited. Passwords, DOB, tokens, captcha
  answers, session cookies, SMTP/calendar/notification secrets, portal raw
  payloads, PAN/TAN/GSTIN, email addresses, e-Proceedings join links, VC
  passwords, recordings and download URLs are masked or removed. Local absolute
  paths (such as download folders and output files) become `[local path]`; files
  are described by relative path and metadata only.
- **Opt-in full data access.** The vault setting `mcp_allow_full_data`
  (**Trusted agent full data access**, off by default, same toggle in desktop and
  web Settings) or the CLI flag `--full-data` disables result redaction for that
  server process. It is intended only for locally running, trusted agents that
  need raw client data. It is checked live on each call, does not change write
  permissions, and takes effect again immediately when turned off. Tool errors'
  `details` also bypass redaction in this mode, but the audit log, `audit_list`
  and all logged arguments remain redacted.
- **Opt-in credential tools (explicit exception).** The default-off
  `mcp_allow_credentials` setting (**Allow credential tools**, same toggle in
  desktop and web Settings) or CLI flag `--allow-credentials` enables only
  `credentials_get`, `credentials_wrong_list` and `credentials_upsert`. This is
  the explicit exception to the rule that MCP results never contain passwords:
  while enabled, those tools may return stored credentials, and
  `credentials_upsert` may change them (only with write mode and
  `confirm: true`). It is independent of full data access, evaluated live per
  call, and turning it off restores `credentials_disabled` refusals immediately
  without restarting. Credential-tool errors and error `details` stay redacted
  even when full data access is on. Local-only binding, bearer token, Host/Origin
  checks and audit redaction are unchanged.
- **Audit log.** Every tool call, resource read and failed HTTP authentication
  appends one JSON line to `mcp_audit.jsonl` beside the vault: timestamp,
  action, transport, client label, tool, tier, redacted arguments, outcome,
  structured error code, duration and result summary. Credential-tool entries
  additionally record `client_ids` (never passwords). Audit entries stay
  redacted even when full data access or credential tools are enabled. The file
  rotates to `mcp_audit.jsonl.1` once it passes 2 MiB. Audit failures never
  break a tool call; `audit_list` shows recent entries.
- **Jobs.** Long actions (`jobs_start`, `jobs_stop`) use the shared job queue
  and automation gate, so a single browser batch runs at a time. `jobs_get`
  returns progress, row status and redacted logs.
- **Desktop isolation.** The MCP server is a separate optional listener. When
  disabled, nothing listens. When a client disconnects, its session is removed
  and the desktop/web app are unaffected.

---

## Testing and packaging

Automated tests live in `tests/mcp/` and use real MCP client sessions against a
synthetic vault and fixture documents:

```powershell
.venv\Scripts\python -m pytest tests/mcp -q
.venv\Scripts\python -m pytest test_no_real_identifiers.py -q
```

Coverage includes stdio and Streamable HTTP reads, resources, document and GST /
litigation lookups, job start/monitor/stop, write and destructive gating,
audit/redaction, HTTP 401/403/421/404 checks, token rotation, CLI commands and a
real HTTP CLI process, web Settings API and token non-disclosure, and the React
MCP Settings section.

Build scripts include the `server` package (including `server.mcp`), the `mcp`
package and its Starlette/SSE/Uvicorn/FastAPI dependencies:

- Windows Nuitka: `scripts/setup_and_build.ps1`, `scripts/build_win.bat`,
  `.github/workflows/build-windows.yml` (`--include-package=server`,
  `--include-package=mcp`, `--include-package=sse_starlette`, plus the existing
  FastAPI/Starlette/Uvicorn/Web includes; smoke tests import `server.mcp` and
  run `python -m server.mcp --help`).
- macOS PyInstaller: `.github/workflows/build-macos.yml`
  (`--collect-submodules server`, `--collect-submodules mcp`,
  `--collect-submodules sse_starlette`, plus the existing server deps).
- Briefcase: `pyproject.toml` lists `server` in `sources` and `mcp==1.30.0` in
  `requires`.

The installers (`scripts/installer.iss`, `scripts/installer.wxs`) copy the whole
built application folder, so the MCP modules are installed with the desktop app
without per-file entries. Licence: `mcp==1.30.0` is MIT; see
`Documentation/THIRD_PARTY_LICENSES.md`.

---

## Troubleshooting

| Symptom | What to check |
|---|---|
| Client says connection refused | Is the MCP server enabled and Running in Settings? Is the URL `http://127.0.0.1:<port>/mcp` with the port shown? |
| HTTP `401` | Copy the current token from desktop Settings (or `python -m server.mcp --show-token`). Rotating the token replaces the old one immediately. |
| HTTP `421` or `403` | The client is using a hostname or Origin other than `localhost` / `127.0.0.1`; use the loopback URL. |
| Write tool says `write_mode_disabled` | Turn on **Allow write actions** in Settings -> MCP Server (or start the CLI with `--write`). |
| Write tool says `confirmation_required` | The client must call again with `"confirm": true` after the user approves. |
| Results still show masked PAN/email or omit credentials | Sanitized mode is on by default. Enable **Trusted agent full data access** in Settings -> MCP Server (or start the CLI with `--full-data`) only for a trusted local agent. Audit entries stay redacted. |
| Credential tool says `credentials_disabled` | Turn on **Allow credential tools** in Settings -> MCP Server (or start the CLI with `--allow-credentials`). This setting is separate from full data access; turn it off when done. |
| Port already in use or port conflict | Choose a different MCP port (not the web interface port) and apply. |
| `Unknown folder. Use a folder id from documents_folders.` | Call `documents_folders` first and pass one of the returned folder `id` values. |
| Token lost | Regenerate it in Settings (or `python -m server.mcp --rotate-token`) and update the client config. |
| Standalone CLI fails to import `mcp` | Run `pip install -r requirements.txt` in the same Python environment. |
