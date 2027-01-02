# AayDocCapio

**v2.4.6** — A secure, standalone desktop utility for **bulk downloading Form 26AS, Form 168, AIS, TIS, and Filed Returns & Intimation Orders**, and **generating tax payment challans**, from the [Income Tax Department e-Filing portal](https://eportal.incometax.gov.in) for multiple clients — across multiple Assessment/Tax Years — in one click, and **emailing those documents directly to clients**.

Built with **PyQt6** + **Playwright**. Runs on Windows, macOS, and Linux/WSL.

---

## What's New in 2.4.6

- **Form 168 gets its own folder** instead of sharing "26AS" with real Form 26AS downloads, with automatic migration for existing installs.
- **Tax Challans reorganized into "Paid" and "Payable" folders**, with separate email checkboxes and a save-path preview before generating.
- **Mail Docs to Clients improvements** — a new "Documents" column shows exactly what will be attached, file counts respect the selected email template, and more columns are resizable.
- **The Live Logs panel can now be collapsed** to reclaim screen space.
- Fixed several download reliability issues: Form 26AS header parsing, AIS false "still generating" status, Tax Challan year matching, and Form 168 files saving under the wrong file type.

See the full [CHANGELOG](CHANGELOG.md) for details.

---

## Quick Links

- [Full Documentation](Documentation/README.md)
- [Windows Build Guide](Documentation/windows_build.md) — Nuitka, Inno Setup, WiX MSI
- [macOS Support](Documentation/macos_support.md) — setup, what changed, app-bundle build
- [Web Interface (LAN)](Documentation/WEB_FRONTEND.md) — browser UI, settings, firewall, security
- [Web UX Research](Documentation/WEB_UX_RESEARCH.md) — litigation, notice management and drafting UX research
- [ADR: Local Web Frontend](Documentation/ADR-web-frontend.md) — web frontend decisions
- [Development Log](Documentation/DEVELOPMENT_LOG.md) — design decisions & debugging history
- [Fork catch-up verification](fork-catchup-verification.md) — tests, fixes, PII clean-up and known gaps
- [Changelog](CHANGELOG.md)

---

## Quick Start

```bash
git clone https://github.com/dkbholusaria/AayDocCapio.git
cd AayDocCapio
pip install -r requirements.txt
playwright install chromium
python app.py
```

> **Requires Google Chrome** for AIS/TIS downloads (the app launches real Chrome
> via `channel="chrome"`). 26AS works without it.

On macOS you can also run `bash scripts/setup.sh` once and then double-click
`scripts/AayDocCapio.command` in Finder — see the [macOS guide](Documentation/macos_support.md).

---

## Features

| Feature | Details |
|---|---|
| Form 26AS | PDF + TXT download for all selected clients |
| AIS / TIS | Request generation + download once ready |
| Managing Clients | Encrypted credentials (AES-256 via Fernet) |
| Bulk import | Excel / CSV template with PAN, GST/TDS logins and per-portal enable flags |
| Assessment Year management | Toggle years on/off, add custom AY/TY entries |
| Download history | Last status and folder per client per AY, shown in table |
| Themes | Light and Dark Navy; extensible via `themes.py` |
| Resume after Stop | Retry only the clients that were not completed |
| Excel report | Per-client status, folder hyperlink, per-row timestamp |
| Headless mode | Run browser hidden or visible (for CAPTCHA handling) |

---

## Architecture

```
app.py                   — Main window and all application logic
config.py                — Path helpers (_app_dir, _bundled_dir, etc.)
utils.py                 — Shared utilities (timestamps, etc.)
themes.py                — ThemeColors dataclass, THEMES registry, build_stylesheet()
vault.py                 — Encrypted client vault, settings, download history
ui/
  _theme.py              — Shared active-theme state (avoids circular imports)
  helpers.py             — Widget factory helpers (_btn, _lbl, _shadow, _status_style)
  widgets.py             — StyledComboBox and delegates
  table_sort.py          — Shared data-level column sorter for tables
  dialogs.py             — ManageYearsDialog, BatchProgressDialog
automation/
  browser.py             — Playwright browser launch / auth helpers
  downloader.py          — Form 26AS download
  downloader_26as.py     — 26AS TXT → Excel/HTML converter
  downloader_ais_tis.py  — AIS/TIS download
  as26_converter.py      — 26AS TXT parser
  errors.py              — Human-readable error messages
core/
  automation_gate.py     — Process-wide gate: one browser batch at a time
  batch_runner.py        — Qt-free shared download batch runner (desktop + web)
  client_delete.py       — Quarantined client-deletion helpers
  client_presence.py     — Vault-backed identity lookup for document lists
  files.py               — Safe server-side file listing, download, zip and conversion
  jobs.py                — FIFO download job queue, history and SSE events
  log_history.py         — Shared download log-history store
  vault_lock.py          — Per-vault-path re-entrant lock
  years.py               — Assessment-year resolution helpers
server/
  app.py                 — FastAPI app, auth, security headers, shell and API routes
  auth.py                — Access-token gate and in-memory sessions
  job_runner.py          — Headless web job runner over core/batch_runner.py
  net.py                 — LAN/loopback bind planning
  prefs.py               — Per-profile web preferences (web_preferences.json)
  registry.py            — Built-in nav/widgets plus local plugin discovery
  runtime.py             — Background Uvicorn thread and JobQueue wiring
  routers/
    _deps.py             — Shared router dependencies and safe download helpers
    activity.py          — Activity Log API: email log tail and recent jobs
    clients.py           — Clients CRUD, meta, export, template, import API
    files.py             — Documents API: folders, list, download, zip, convert
    gst.py               — GST API: overview, return preview, files, reconciliation
    jobs.py              — Download jobs API and SSE events
    litigation.py        — Litigation API: overview, matters, hearings, notes
    mail.py              — Mail Docs API: options, scan and send documents
    tax.py               — Income Tax and TDS APIs: return status and saved challans
plugins/
  sample_notice/         — Example local plugin (Sample Notice nav page and widget)
web/                     - React + TypeScript + Vite frontend (built into web/dist)
server/mcp/              - Local MCP server (tools, resources, stdio/HTTP, CLI)
tests/web/               - Web backend/API tests (synthetic data only)
tests/mcp/               - MCP server tests using a real MCP client (synthetic data)
scripts/
  release.sh             — GitHub release automation (--dry-run, --rerun)
  bump.sh                — Version bump utility
  AayDocCapio.command    — macOS double-click launcher
resources/               — Icons, checkmark image
assessment_years.json    — AY/TY list (editable via Settings → Manage Years)
```

The local web interface (F-74 Phases 1–4) runs inside the desktop app:
`server/` serves the API and built `web/dist` on a background thread, and web
download jobs run through `core/jobs.py` and `server/job_runner.py` using the
same `core/batch_runner.py` as desktop batches. The browser menu has Dashboard,
Clients, Downloads, Documents, Income Tax, GST, TDS, Litigation, Mail Docs,
Activity Log, Help and Settings pages (plus enabled plugin pages). Phase 2 adds
Documents (`server/routers/files.py` and `core/files.py`): files stay in the
configured server download folder, only the client's own folders are listed or
served, and traversal, absolute/drive paths, symlinks and Windows
junctions/reparse points are rejected before download, zip or 26AS/AIS
conversion. Downloaded e-Proceedings files are browsed in Documents. Phase 3
adds the workspace APIs in `server/routers/tax.py` (Income Tax and TDS saved
status/challans), `gst.py` (GST overview, preview, files and reconciliation
workbook), `litigation.py` (matters, hearings, notes), `mail.py` (Mail Docs
scan and send) and `activity.py` (Activity Log), with shared helpers in
`_deps.py`. These pages show saved or vault data and start new downloads
through the Downloads presets; live portal fetches and TDS/TCS challan
generation remain desktop-only actions. Web Mail Docs requires SMTP to be
configured under Settings → Email in the web interface or desktop app (scanning
works without it), and SMTP passwords are never returned by the web API. The
web Settings page covers all shared settings through `server/routers/settings.py`
(`/api/settings`): profile/appearance, general toggles and output folder, years
and groups, web interface and plugins, MCP server, email templates/SMTP, e-Proceedings
auto-fetch, calendar sync (CalDAV, ntfy, Google), backup and about/shortcuts.
Secrets are write-only and server-local paths are never returned. Phase 4 adds
editable per-profile dashboard layouts, the plugin registry in
`server/registry.py`, and the example plugin in `plugins/sample_notice/`.
Plugins are enabled through the `web_plugins` vault setting (default off):
each plugin folder exposes `register(api)` and calls `add_nav`, `add_widget`
and/or `add_router`; broken plugins are logged and skipped. Desktop and web
share the process-wide `core/automation_gate.py` gate and the per-vault-path
lock in `core/vault_lock.py`; download log history lives in
`core/log_history.py`. See [WEB_FRONTEND.md](WEB_FRONTEND.md) for setup,
security, the browser API and the plugin SDK.

The local MCP server (F-75) runs in `server/mcp/`: an off-by-default,
loopback-only Model Context Protocol endpoint for local AI clients. It can run
inside the desktop app as Streamable HTTP on `127.0.0.1:8766/mcp` (Settings ->
MCP Server, desktop or web) or standalone with `python -m server.mcp` (stdio by
default, `--transport http` optional). Tools are tiered read/write/destructive,
write mode is off by default, every write needs `confirm: true`, HTTP requires
a bearer token stored encrypted in the vault, results are redacted and every
call is audited in `mcp_audit.jsonl` beside the vault. See
[MCP_SERVER.md](MCP_SERVER.md) for setup, the tool catalogue, permissions,
security and client configuration (Claude Desktop, Cursor, VS Code).

New tables must sort with `ui/table_sort.py`. Do not call
`QTableWidget.setSortingEnabled` when cells contain widgets (checkboxes,
buttons, inline editors): Qt moves the cell items but leaves the widgets
behind, detaching a tick box from its row. Sort the source records and rebuild
the rows instead.

---

## Requirements

- Python 3.11+
- Google Chrome (for AIS/TIS; Chromium suffices for 26AS)
- See `requirements.txt` for Python packages

---

## Support

Use **Help -> Report Bug / Request Feature...** inside the app to open a
structured GitHub form for bug reports or feature requests.

---

## License

AayDocCapio is licensed under the GNU Affero General Public License v3.0 or
later (`AGPL-3.0-or-later`) for changes and distributions after the
`old-license-mit` tag. See [../LICENSE](../LICENSE).

Releases and commits up to and including `old-license-mit` remain available
under the MIT License. See [legacy MIT notice](legacy-mit-notice.md).

New source files should include `Copyright (C) 2026 Deepak Bholusaria` and
`SPDX-License-Identifier: AGPL-3.0-or-later` near the top of the file.
