# ADR: Local Web Frontend on the LAN (F-74)

- **Date:** 2027-01-01
- **Status:** Accepted — Phase 0 implemented; Phases 1–4 are tracked in the
  issue and the untracked plan `PlansofThisProject/F-74_extensible_web_frontend.md`.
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
The stack has a large component ecosystem for the workspace screens in later
phases, and every direct dependency uses an accepted permissive licence.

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
the network can view the client vault (without stored passwords, since APIs
never return them) and use the web interface. Staff should use the access token
or loopback mode on untrusted networks. This decision can be reversed in
desktop Settings without a data migration.

### D3 — Build order: Phase 0 first, then Phase 1

Phase 0 delivers the walking skeleton: in-process server, bind/port settings,
login gate, static SPA, dashboard shell, registry stub and tests. After it is
verified, Phase 1 adds Clients and live Downloads on the shared job runner.

### D4 — Commit the built frontend (`web/dist`)

`web/dist` is committed so `python app.py` from a source checkout and packaged
builds need no Node runtime. CI rebuilds the frontend, runs tests and fails if
the committed build is stale. `node_modules` is ignored.

### Backend and runtime model

- **FastAPI + Uvicorn + Pydantic**, run in-process on a dedicated background
  thread with one asyncio event loop (`server/runtime.py`). Uvicorn never binds
  a port when the web interface is disabled.
- The server binds the specific primary LAN IPv4 address (falling back to
  `127.0.0.1`) or `127.0.0.1` when loopback mode is chosen — not `0.0.0.0`.
- A pre-bound socket is passed to Uvicorn so port conflicts surface as a plain
  error in Settings and the log without affecting the desktop app.
- The desktop app keeps its existing PyQt UI and automation threads. Later
  phases extract the batch loop into a Qt-free runner shared by desktop and web
  jobs, with one process-wide automation gate and one shared browser-job queue.
- Settings live in the encrypted vault: `web_enabled` (default true),
  `web_port` (default 8765), `web_bind_mode` (`lan` default, `localhost`
  option), `web_access_mode` (`open` default, `token` option) and
  `web_access_token_enc`. Changes apply without restarting the desktop app.
- Web preferences (display name, theme, default page, later dashboards and
  filters) live in `web_preferences.json` in the app data directory and are
  keyed by a random profile id stored in an HttpOnly cookie. The profile is a
  preference partition, not an authorisation boundary.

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
  The access token can be copied or regenerated only in desktop Settings.
- Static files are resolved inside `web/dist`; path traversal is rejected.
- Sessions are in memory; restarting the server (including changing web
  settings) signs browser sessions out and requires the token again in token
  mode. Regenerating the token invalidates existing sessions.

### Residual risks

- LAN traffic uses plain HTTP. A token sent over an untrusted network can be
  observed; use loopback mode or a trusted network.
- The vault's field-encryption key remains fixed in code (`vault.py`), as in
  the desktop app. Web access does not weaken that storage, but anyone with
  file-system access to the vault can still decrypt fields.
- Any open browser tab with a valid session can use the interface. Per-action
  audit logging and named staff accounts are not part of Phase 0.
- Web-launched automation in later phases runs headless; portal flows that
  require CAPTCHA interaction will report a clear "needs manual login" state
  and the desktop app remains the fallback.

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
