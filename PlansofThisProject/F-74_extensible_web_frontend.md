# F-74 — Extensible Web Frontend Served from the Python App (LAN)

- **Issue:** [#74](https://github.com/test2a/AayDocCapio/issues/74) — *Alternate extensible web frontend served from the Python app on the local LAN*
- **Related:** [#16](https://github.com/test2a/AayDocCapio/issues/16) (browser-frontend investigation, closed), [#75](https://github.com/test2a/AayDocCapio/issues/75) (MCP server — will share the Qt-free service layer)
- **Date:** 2027-01-01
- **Branch:** `feature/74_extensible_web_frontend`
- **Status:** Draft for approval — no code will be written until the plan and the decisions in §5 are approved.

---

## 1. Goal and outcome

When `python app.py` starts, the desktop app also starts a small local web server and serves a modern, extensible browser UI. Anyone on the same local network can open the printed URL, log in, and use AayDocCapio from a laptop, tablet or phone browser — while the PyQt desktop app stays intact and remains the fallback.

The browser UI reuses the existing automation (batch handlers, downloaders, Playwright browser manager, vault, converters) through a thin API + job-runner layer. There is no separate server deployment and no Node runtime needed by end users — the built frontend is bundled with the app and served by the Python process.

---

## 2. What the codebase already gives us (verified)

| Fact | Where |
|---|---|
| Handlers take plain data + callbacks; no Qt imports | `automation/batch_handlers.py` — `HANDLERS`, `HANDLER_ORDER`, `ordered_doc_types()` |
| The per-client batch loop to extract | `app.py:8240` `_execute_batch()` (warm-up, per-client login, handler dispatch, result persistence, retry queue, logout, batch end) |
| Desktop batch entry / thread glue | `app.py:6066` `start_automation()`, `app.py:7874` `_run_wrapper()`, `app.py:7919` `_on_batch_done()` |
| Desktop progress + status persistence | `set_status()` inside `_execute_batch` writes the Qt `BatchProgressDialog` and `vault.record_download()`; `app.py:5837` `log()` |
| Browser manager is a module-level singleton | `automation/browser.py:292` `browser_manager = BrowserManager()` (only `app.py` uses it; handlers receive a `page`) |
| Vault CRUD / imports / settings | `vault.py` `get_all_assessees()`, `add_update_assessee()`, `delete_assessee()`, `import_bulk()`, `export_data()`, `get_setting()`/`update_setting()`, `record_download()`, `record_return_status()` |
| Vault writes are atomic but **not locked** | `vault.py:259` `_save_raw()` (temp file + `os.replace`), no inter-thread lock |
| Year list / resolution lives only in `app.py` | `app.py:5702-5808` `_ay_json_path`, `_load_ay_list`, `_resolve_ay_fy` |
| Existing tests + CI | `tests/` (46 files), `.github/workflows/ci.yml` only runs 2 guard tests + an import check today |
| Build inputs | `scripts/setup_and_build.ps1`, `.github/workflows/build-windows.yml`, `build-macos.yml` (PyInstaller), `pyproject.toml` (briefcase) |
| Identifier guard | `test_no_real_identifiers.py` scans tracked text files (currently no `.ts`/`.tsx` suffix, skips `node_modules` not listed) |

`web/` frontend, any Python web framework and any browser-serving code do not exist yet.

---

## 3. Scope

### In scope (this issue)

- Web server auto-starts with `python app.py` (can be disabled in Settings), binds the current LAN IP (fallback `127.0.0.1`), configurable port, reachable URLs shown in app + log with copy button.
- LAN access gate by default; secrets/credentials never sent to the browser.
- Phased feature delivery:
  - **Phase 0 — walking skeleton:** server starts with app, login gate, health endpoint, static build served, basic app shell + dashboard, Settings controls, URL in log/app.
  - **Phase 1 — Clients + Downloads:** client grid (search/filter/sort), add/edit/delete, bulk import/export; start/stop download jobs with live per-client status, logs and progress streamed to the browser; desktop batch loop extracted to a Qt-free runner and shared by both.
  - **Phase 2 — Documents/files:** browse downloaded files per client/year, download/zip from browser, conversions (26AS TXT → Excel/HTML, AIS JSON → Excel).
  - **Phase 3 — Workspaces:** e-Proceedings (Income Tax + GST), Litigation Hub, Drafting, Challans, Return Status, GST Returns & Ledgers, Computation of Income, Settings, Help — parity with desktop screens (detailed sub-plans written when Phase 3 starts).
  - **Phase 4 — Extensibility:** widget/card registry + plugin SDK, draggable/resizable cards, saved layouts/custom dashboards, per-user preferences, theming/branding overrides, sample third-party widget.
- Backend seam: Qt-free `core/batch_runner.py` extracted from `_execute_batch`; REST + SSE job API; serialized job queue + per-job cancellation; shared vault/browser locks.
- Licence inventory for all shipped JS/Python dependencies, checked in CI.
- Tests (Python + TypeScript component/API), docs (ADR, setup, firewall notes), packaging updates.

### Out of scope (per issue + this plan)

- Removing or replacing the PyQt6 desktop app.
- Rewriting Playwright automation, dropping the browser automation layer, or streaming the server's Chrome for CAPTCHA (headless policy and manual-login handling are separate; web-launched jobs run headless and report "needs manual login" if blocked).
- Hosted/SaaS multi-tenant deployment, public internet exposure, billing.
- Unifying every desktop browser flow (challan generation, GST fetch, e-Proceedings auto-fetch, return-status checks) onto the job queue in Phase 1 — only the download batch loop is cut first; the rest stay desktop-only until their web screen is built in Phase 3.
- Real-time collaboration, notifications beyond the in-app event stream (ntfy/email remain as today).
- HTTPS/TLS termination on the LAN (plain HTTP with a clear warning; reverse proxy is a deployment detail).

### Explicit scope boundaries

- Desktop app behaviour must be identical when the web server is disabled — covered by existing tests plus new ones.
- Default web server state follows the issue acceptance criterion: **enabled** on startup, bound to LAN, but **always behind the token login** (never open). Everything is configurable in Settings.
- Web jobs always write downloaded files to the server's configured output folder (same layout as desktop). Browser-side file download is Phase 2.

---

## 4. Requirements

### 4.1 Startup, networking and discovery (NET)

- **NET-1** Starting `python app.py` automatically starts the web server. A Settings toggle `Enable web interface` (default ON) disables it; when disabled no socket is opened and behaviour is unchanged.
- **NET-2** Default bind is the machine's current primary LAN IPv4 address; default port `8765` (configurable 1024–65535, validated). An override `This device only (127.0.0.1)` is available.
- **NET-3** If no LAN IP is available, bind `127.0.0.1`. If the LAN IP changes, the server detects/validates it on restart and on opening Settings; a stale bind never silently listens on the wrong address.
- **NET-4** The reachable URL(s) — LAN and local — are logged at startup and shown in Settings with a copy button; optional QR code (can land after Phase 0).
- **NET-5** A clear log/UI warning is shown whenever binding to LAN. Binding failure (e.g. port in use) is reported in plain language without crashing the desktop app.
- **NET-6** Changing Settings (enable, port, bind mode, token) applies without restarting the whole desktop app (server restarts in the background).
- **NET-7** Firewall instructions for Windows, Linux (ufw/firewalld) and macOS are documented.

### 4.2 Access gate and security (AUTH/SEC)

- **AUTH-1** By default every `/api/*` route except login/health requires an authenticated session. Credentials/secrets (client passwords, GST/TDS passwords, DOB, vault key, token) are never returned by any API response or event.
- **AUTH-2** Recommended default: one machine-generated **shared access token** (shown/copied/regenerated in desktop Settings only), exchanged at `POST /api/auth/login` for an HttpOnly `SameSite=Strict` session cookie. Constant-time compare, login rate limit/backoff, logout, session expiry, token rotation invalidates sessions. (Alternative named-accounts model is decision D2 in §5.)
- **AUTH-3** The token is stored in the vault using the same per-field encryption as other secrets (`web_access_token_enc`), never in a readable settings key; it is never logged.
- **AUTH-4** Mutating requests require same-origin + custom header check; Host header restricted to allowed hosts (DNS-rebinding guard); no permissive CORS.
- **AUTH-5** Per-profile display name may be chosen after login for saved preferences/layouts (it is not a security boundary in shared-token mode).
- **AUTH-6** Documented residual risks: LAN traffic is plain HTTP (token can be sniffed on an untrusted network), and the vault's field-encryption key is currently fixed in code (`vault.py:160`). Recommend trusted LAN only / `127.0.0.1` override otherwise.

### 4.3 Backend seam / architecture (ARCH)

- **ARCH-1** Cut the per-client batch loop out of `app.py` into a Qt-free module (`core/batch_runner.py`) with plain inputs + callbacks/events. Desktop uses it too (thin adapter into the existing progress dialog/log/vault persistence) so behaviour cannot drift.
- **ARCH-2** REST endpoints + SSE stream for jobs, progress, logs, statuses; per-job cancellation (`POST /api/jobs/{id}/stop`).
- **ARCH-3** Job queue: one FIFO worker serializes browser jobs from all browser tabs/users; each client still gets its own `BrowserContext`. Desktop-started batches and web jobs never run at the same time (process-wide automation gate). `BrowserManager` must allow an independent instance per event loop (remove singleton `__new__`, keep module-level `browser_manager` for desktop).
- **ARCH-4** The vault stays encrypted on disk; browser receives only scoped client/job data. Add a process-wide per-path lock around `VaultManager` read-modify-write so desktop and web threads cannot lose each other's updates.
- **ARCH-5** Extract year-list loading/resolution (`_ay_json_path`, `_load_ay_list`, `_resolve_ay_fy`) into a Qt-free helper used by both desktop and web.
- **ARCH-6** Single backend runtime thread with one asyncio event loop hosts the job queue and (when enabled) the FastAPI/uvicorn server; desktop talks to it via thread-safe calls and Qt signals. Browser/web jobs run Playwright on that loop.
- **ARCH-7** New backend dependencies must be AGPL-3.0-or-later compatible (see §8).

### 4.4 Feature coverage (FUNC) — phased

- **FUNC-1 (Phase 0)** Login gate, app shell, dashboard route, health endpoint, static frontend from disk, theme toggle, settings/registry skeleton, sample KPI widget.
- **FUNC-2 (Phase 1)** Client list with search/filter/sort; add/edit/delete client; bulk import/export (same vault methods as desktop); secrets redacted from reads.
- **FUNC-3 (Phase 1)** Start a download job (clients + years + document types), see live per-client/per-year status, streamed log, queue position, progress; stop job; history of recent jobs; job outputs in server output folder.
- **FUNC-4 (Phase 2)** Per client/year file browser, single-file download, zip download, conversions (26AS TXT → Excel/HTML; AIS JSON → Excel using the vault client's PAN/DOB server-side).
- **FUNC-5 (Phase 3)** Workspace parity screens (detailed per-screen sub-plans later): e-Proceedings, GST Proceedings, Litigation Hub, Drafting, Challans viewer, Return Status, GST Returns & Ledgers + reconciliation, Computation of Income, Settings, Help.
- **FUNC-6 (Phase 4)** Dashboard cards can be added, removed, resized, reordered and configured; layout persists across reloads per profile.
- **FUNC-7 (Phase 4)** Widget/nav/route registry + server-side plugin manifest; a new widget can be added via registry/plugin without editing core frontend files — demonstrated by at least one sample widget plugin.
- **FUNC-8 (Phase 4)** Per-user preferences (theme light/dark/system, layout, default page, column visibility, saved filters) stored server-side; theme/preference changes apply immediately.
- **FUNC-9 (Phase 4)** Design tokens (colours, spacing, typography, states), accessible (keyboard, focus, WCAG AA contrast), responsive for tablets/phones on the LAN; theme tokens and branding (firm name/logo) overridable without code changes.

### 4.5 Licensing and CI (LIC)

- **LIC-1** Every shipped Python and JS dependency is AGPL-3.0-or-later compatible (MIT, ISC, BSD-2/3, Apache-2.0, AGPL itself). No proprietary, SSPL, GPL-only or non-commercial-only components.
- **LIC-2** A dependency licence inventory is generated into the repo and a CI check fails on any disallowed/missing licence.
- **LIC-3** TypeScript strict mode, lint/format; Python tests, frontend component tests and API tests added to CI; existing guard tests keep passing.

### 4.6 Non-functional (NFR)

- **NFR-1 Desktop unchanged** when web interface is disabled (and desktop flows keep working when it is enabled).
- **NFR-2 Windows, macOS and Linux** (source + packaged builds) can start/stop the server; all assets bundled offline, no CDN.
- **NFR-3** Page loads and live progress feel immediate on a typical LAN; SSE reconnect replays or refreshes state without duplicate rows.
- **NFR-4** No real client data ever in code/tests/docs/fixtures — placeholder values only (`Sample Client`, `AABCP1234F`, `testpass`); `test_no_real_identifiers.py` extended to `.ts`/`.tsx` and to skip `node_modules`.
- **NFR-5** Thread-safe: no Qt/widget calls from non-Qt threads; vault and job state updates locked.
- **NFR-6** Clear, plain-language errors in the browser (e.g. wrong token, server offline, portal login failed, job stopped).

---

## 5. Decisions to confirm before coding

| # | Decision | Recommended default | Alternatives | Why it matters |
|---|---|---|---|---|
| **D1** | Frontend stack | **React + TypeScript + Vite + Tailwind CSS + shadcn/ui/Radix**; TanStack Query, Zustand, React Router, react-grid-layout, Recharts, Lucide icons | SvelteKit; Vue 3 + Vite; HTMX minimal-JS | Hardest to change later (all screens/components built on it) |
| **D2** | LAN access model | **Open on LAN by default** (chosen by the user during approval), with the shared access token + display-name profile still implemented as an option in desktop Settings and its risk warned in Settings/logs | Named user accounts (username + password per staff member, profiles tied to accounts); Shared access token default | Determines auth, session and preferences data model |
| **D3** | Delivery cadence | **Build Phase 0 (walking skeleton), verify it end to end, then continue into Phase 1 without waiting** | Stop after Phase 0 for review; or build Phase 0 + Phase 1 as one pass before showing anything | How early you see a working browser UI |
| **D4** | Built frontend assets | **Commit `web/dist`** so `python app.py` from source needs no Node; CI rebuilds and fails if `web/dist` is stale; release builds copy it | Build only in CI/release (source runs need Node) | Source clone ergonomics vs repo noise |

Supporting choices decided in this plan (recorded in the ADR, revisitable):

- Backend: **FastAPI + Uvicorn + Pydantic** (MIT/BSD; already transitively present locally; licence-compatible), **SSE** for live events (simpler than WebSocket, one-way progress/log, cookie auth works with `EventSource`), `sse-starlette` (BSD-3) for keep-alives.
- FastAPI runs in-process on the backend runtime loop in a background thread, not as a separate process.
- Desktop batch loop is extracted and shared; other desktop browser flows stay as-is until Phase 3 (guarded by the process-wide automation gate).
- Design system shares the brand colour tokens from `themes.py` but is implemented independently in the web app (issues #99/#102 were not found on GitHub; revisit if they materialise).
- Web-launched download jobs run headless (real Google Chrome still required for AIS/TIS); CAPTCHA-blocked runs report a clear "needs manual login on the server" status rather than streaming Chrome.

---

## 6. Architecture

### 6.1 Process and runtime model

```
┌──────────────────────────── Python process (python app.py) ────────────────────────────┐
│                                                                                         │
│  Qt main thread                          Backend runtime thread (one asyncio loop)      │
│  ┌──────────────────────┐  thread-safe   ┌──────────────────────────────────────────┐  │
│  │ AayDocCapioApp (Qt)  │ ─────────────▶ │  FastAPI/Uvicorn (if web enabled)        │  │
│  │  • Settings web sec. │ ◀───────────── │   /api/auth /api/clients /api/jobs ...   │  │
│  │  • BatchProgressDialog│   Qt signals  │   SSE /api/jobs/{id}/events              │  │
│  │  • log / tray / etc. │                │   static web/dist (SPA)                  │  │
│  └──────────┬───────────┘                │                                          │  │
│             │ submit (desktop runs via   │  JobQueue (FIFO, 1 worker)               │  │
│             │ existing thread for now)   │   └─ core/batch_runner.run_batch()       │  │
│             ▼                            │        └─ HANDLERS / downloaders         │  │
│  core/batch_runner.py ◀─────────────────▶│        └─ BrowserManager instance        │  │
│  (Qt-free; callbacks/events)             │  VaultManager (locked) + LogStore        │  │
│                                          └──────────────────────────────────────────┘  │
│                                                                                         │
│  Shared: vault file, output folder, log_history.json, app.log, web_preferences.json     │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

- **One asyncio loop** owns Playwright async objects for web jobs; the module-level `browser_manager` remains the desktop's instance (used on the desktop's existing batch thread loop when a desktop batch runs). The two loops never run browser jobs concurrently because of the process-wide gate.
- Why not run desktop batches on the runtime loop immediately? Keeping desktop's existing thread glue minimises regression risk while still sharing the extracted runner logic. Unifying all automation onto the runtime loop is a possible follow-up once Phase 1 is stable.

### 6.2 Proposed new/changed layout

```
core/
  batch_runner.py        # Qt-free per-client batch loop (extracted from app.py:_execute_batch)
  jobs.py                # JobRecord, JobQueue (FIFO worker, events, cancellation, history)
  automation_gate.py     # process-wide "one browser batch at a time" lock
  years.py               # assessment-year load + resolve (extracted from app.py)
  vault_lock.py (or in vault.py)  # per-path RLock around read-modify-write
  web_prefs.py           # per-profile preferences store (atomic JSON)
server/
  __init__.py
  app.py                 # create_app(runtime): routers, static SPA, middleware, errors
  auth.py                # token verify, signed session cookie, rate limit, logout/rotate
  runtime.py             # BackendRuntime thread/loop + WebServerController start/stop
  net.py                 # LAN IP detection, bind host resolution, URL list
  registry.py            # nav/widget/route registry + plugin discovery hooks
  routers/
    system.py            # /api/health, /api/auth/*, /api/me, /api/nav, /api/registry, /api/preferences
    clients.py           # Phase 1 clients CRUD + import/export
    jobs.py              # Phase 1 jobs + SSE
    files.py             # Phase 2 files/zip/convert
  prefs.py               # server-side prefs persistence (web_preferences.json)
web/                     # Vite + React + TS project (source + committed dist/)
  package.json, package-lock.json, vite.config.ts, tsconfig.json, eslint config, vitest config
  src/{main.tsx,App.tsx,router.tsx}
  src/api/{client.ts,events.ts,types.ts}
  src/components/{ui/,layout/}
  src/features/{auth,dashboard,clients,jobs,settings,...}/
  src/widgets/{registry.ts,builtin/...}
  src/lib/{theme.ts,prefs.ts}
  src/styles/tokens.css
  dist/                  # built assets served by FastAPI (committed, CI-verified)
plugins/                 # Phase 4 sample plugin (server manifest + optional bundle); empty until then
tests/web/               # pytest web tests (auth, static, jobs, clients, files, licences)
Documentation/
  ADR-web-frontend.md    # decisions + rationale (D1–D4, residual risks)
  WEB_FRONTEND.md        # setup, dev, build, firewall, security, plugin docs
scripts/
  check_licenses.py      # Python + npm inventory vs allowlist (CI)
  web_licenses.mjs       # or part of the same script
```

### 6.3 Server startup & lifecycle

1. `AayDocCapioApp` constructs → creates/gets `BackendRuntime` (thread + loop starts lazily; cheap when web disabled).
2. If `web_enabled` (default True): resolve bind host/port from vault settings (`web_port`, `web_bind_mode`), generate access token if missing, start `uvicorn.Server` as a task on the runtime loop, log reachable URL(s) and the LAN warning.
3. Settings page gets a "WEB INTERFACE (LAN)" section: enable checkbox, port field, bind mode (`LAN` / `This device only`), status line, URL label + Copy button, token show/copy/regenerate, optional QR later. Applying restarts the server in place.
4. On app quit (`closeEvent`), stop the server task, close browser, stop runtime loop, join thread (with timeout).
5. Server config keys in vault settings: `web_enabled` (bool, default True), `web_port` (int, 8765), `web_bind_mode` (`"lan"` | `"localhost"`), `web_access_token_enc` (string, encrypted via vault helper). Never expose token through `/api/*`.
6. Static assets resolved from `_bundled_dir()/web/dist` (packaged) or repo `web/dist` (source). If missing: server still starts, `/api/health` reports `frontend_built: false`, `/` shows a clear "frontend not built" message.

### 6.4 Networking

- LAN IPv4 discovery: enumerate active non-loopback IPv4 interfaces; prefer RFC1918 addresses; ignore link-local; pick primary (UDP-connect trick without sending packets) and list alternates; fallback `127.0.0.1`.
- Bind to the specific IP (not `0.0.0.0`) so the server only listens on the chosen interface; `localhost` mode binds `127.0.0.1`.
- URL list includes every reachable address for the bound port. On port in use/OSError: log plain message and show error in Settings; server stops, desktop keeps working.
- Uvicorn in a background thread: signal handlers disabled (only main thread installs them); shutdown by setting `server.should_exit = True` and awaiting task end.

### 6.5 Auth & security design

- **Token:** `secrets.token_urlsafe(24)` generated on first enable; stored encrypted in vault setting `web_access_token_enc`; comparison uses `hmac.compare_digest`.
- **Login:** `POST /api/auth/login {token}` → on success create random session id, store `{sid: {profile_id?, created, expires}}` in memory (server-side), set cookie `adc_session=<signed sid>` (`HttpOnly; SameSite=Strict; Path=/; Max-Age=7d`). All `/api/*` (except `/api/health`, `/api/auth/login`, `/api/auth/session` status) require valid session via dependency. `POST /api/auth/logout` clears/invalidate. Token rotation clears all sessions.
- **Rate limit:** in-memory per-IP counter for failed logins (e.g. 5 failures → 30 s lockout, exponential cap), returns 429 with plain message.
- **CSRF/origin:** cookies `SameSite=Strict`; mutating endpoints also require `X-Requested-With: AayDocCapioWeb` and matching `Origin`/`Host`; `Host` header validated against allowed hosts (bound IP, localhost/127.0.0.1, machine hostname + port) → 400 otherwise.
- **Profile:** after first login the UI asks for a display name (stored client-side + server profile id in session); preferences/layout keyed by that profile id. In shared-token mode it is just a preference partition, not an authorisation boundary. (If D2 chooses named accounts, replace this with real user records; see §11.)
- **Redaction:** Pydantic response models explicitly whitelist fields — never `password*`, `*_enc`, `dob`, `gst_password`, `tds_password`, `smtp_password`, token, vault paths. Client DOB is only sent when the user edits? Better: DOB never returned; edit form leaves DOB blank ("leave blank to keep current") or requires re-entry. Simpler for Phase 1: PATCH-style update keeps existing secrets unless new values provided. Tests assert serialised JSON contains none of the secret keys/values.
- **Job API inputs:** output directory is server-configured (not accepted from browser); years resolved from server year list; doc types validated against `HANDLERS`; client IDs validated against vault. Events and logs mask PAN (`first3 + XXXXXXX`) exactly like desktop logs; logs never include passwords/DOB.
- **Files API (Phase 2):** every path resolved via `Path.resolve()` and required to stay inside the configured output root and a known client folder; reject `..`, absolute paths, symlink/reparse escapes, hidden/system paths; serve with `Content-Disposition` attachment + safe filename + correct MIME; zip built in temp/streaming with same rules. Document-list readers use `core.client_presence.identities_from_clients(...)` per AGENT.md B-145.
- **Vault locking:** module-level `RLock` keyed by vault path wraps every `_get_raw`/`_save_raw` read-modify-write sequence in mutating methods (or a transaction helper). Prevents the job thread's `record_download` racing a UI/web edit.
- **Residual risks documented in ADR:** plain HTTP on LAN, fixed vault encryption key (existing), open local browser tabs with valid session, no per-action audit beyond job history/logs in Phase 1.

### 6.6 Extracted batch runner (`core/batch_runner.py`)

- `BatchSpec` dataclass: `client_ids`, `year_specs`, `root_dir`, `selected_docs`, `filing_scope`, `interactive`, `skip_check?`.
- `async def run_batch(spec, *, vault, log_store, browser, callbacks, should_continue, should_skip_current=None)`.
- Callbacks/events: `on_log(msg)`, `on_client_started(index, total, target_public)`, `on_status(pan, ay_label, text, doc_type, terminal)`, `on_client_finished(pan, ay_label?)`, `on_result(kind, data)` (return_statuses, ais statuses, etc.), `on_finished(summary)`.
- The runner resolves full client credentials from the vault by id at job start (never puts credentials into job records/events), does warm-up, per-client login (`portal_login` / TDS-only rule), handler dispatch in `ordered_doc_types`, persists terminal statuses via `vault.record_download`, persists `return_statuses`, records log history, one retry for transient errors, logout, browser close, sleeps. Same behaviour/status strings as today.
- **Desktop adapter:** `app.py _run_wrapper/_execute_batch` becomes a thin wrapper calling `run_batch` in its existing thread/loop; `set_status` maps to `_progress_dialog.set_status` + vault (moved into shared helper/runner) and `self.log`; `_ais_results`, `_last_errors`, `_batch_26as_txts`, retry queue move into runner result/summary; `_batch_aborted`/`_skip_current` map to `should_continue`/`should_skip_current`; `_batch_done_signal` handling stays. Existing desktop tests + new runner tests must pass.
- **Web adapter:** job worker calls `run_batch` on runtime loop with a `BrowserManager()` instance; callbacks append to job record and fan out to SSE subscribers; stop sets the job's cancellation flag checked by `should_continue`.
- Desktop Stop/Skip-current/Pause/Resume and tray flows preserve current behaviour (verified by existing tests + manual smoke).

### 6.7 Job queue + SSE

- `JobQueue` (on runtime loop): FIFO with a single worker; one active job; queued jobs report position; recent history (last ~50 jobs in memory; running job marked interrupted after restart). Job fields: `id`, `status` (`queued|running|stopping|done|failed|cancelled`), `created_at`, `started_at`, `finished_at`, `requested_by` (profile), `params_public` (client display names masked PAN, years, docs — no secrets), `rows` (client × year → latest status text/doc), `counts` (clients done/failed/total), `logs` ring (bounded), `summary`, `error`.
- Event log per job with monotonically increasing `seq`; bounded history (~5000 events). SSE `GET /api/jobs/{id}/events` streams `{seq,type,data}`; supports `Last-Event-ID`/`?after=`; if the requested seq fell out of the window, send fresh `snapshot` first. Heartbeat comment every 15 s. `GET /api/jobs/{id}` returns snapshot for polling/fallback.
- `POST /api/jobs` validates payload → `202 {id, status, position}`; `POST /api/jobs/{id}/stop` → sets cancellation (desktop-equivalent stop semantics) → `202`; stopping already-finished job is harmless.
- Desktop vs web gate: `core/automation_gate.py` process-wide non-reentrant lock. Web worker acquires around a job; desktop `start_automation` tries to acquire when starting a batch (if web job active → plain message "A web download job is running — wait or stop it first", or queue option later). Desktop also releases lock on batch end/crash. Other desktop flows keep their existing guards; document that web jobs may overlap those (or include a coarse check in desktop before starting web-style browser flows later).

### 6.8 Clients API (Phase 1)

- `GET /api/clients?search=&group=&sort=&order=` → list of public client fields: `id, name, pan, id_type, email, cc, group, enable_income_tax, enable_gst, enable_tds, gst_username, tds_username, credential_invalid` + last-download summary/status (from vault definitions). Never DOB/passwords/encrypted blobs.
- `POST /api/clients` create (same validation as `vault.add_update_assessee`, maps `ValueError` to 400 with message); `PATCH /api/clients/{id}` update where blank password fields mean "keep existing" (wrapper around vault save); `DELETE /api/clients/{id}` delete with same confirmation/keep-folder behaviour as desktop's delete flow (or simpler: same vault delete call; folder handling decision documented). Check desktop delete flow details before implementing; keep parity where feasible.
- `GET /api/clients/groups`; groups summary; `GET /api/clients/export` → xlsx via `vault.export_data` in temp file; `POST /api/clients/import` upload xlsx → `vault.import_bulk` result summary (rows added/updated/skipped/errors; never echo passwords). `python-multipart` added for uploads (Apache-2.0, compatible).
- `GET /api/meta/years` → enabled years + resolve specs; `GET /api/meta/doc-types` → labels/order from `batch_handlers`.

### 6.9 Frontend (React) — Phase 0/1 details

- Vite + React 18/19 + TS strict; `base: "/"`; dev proxy `/api` → `http://127.0.0.1:8765`; build to `web/dist` with hashed assets; no external CDN/fonts (self-host bundled font files).
- Auth flow: `/login` token screen → sets cookie → `GET /api/auth/session` → ask/confirm display name profile → app shell. Axios/fetch wrapper adds `X-Requested-With`, handles 401 → redirect login, 429 message.
- App shell: left nav (collapsible, mobile drawer) from `/api/nav`; top bar with profile name, theme toggle, logout; routes: Dashboard, Clients, Downloads, Settings, placeholders for future workspaces (hidden until available); 404/error/loading states.
- Dashboard: card grid from `/api/preferences` layout + `/api/registry` widgets; Phase 0/1 built-in widgets: client count KPI, running/queued job card, recent downloads, activity log tail, sample widget (Phase 4 sample plugin). TanStack Query for data, SSE hook updates live job store.
- Clients page: table with search, group filter, sortable columns; row actions edit/delete; add/edit dialog (fields mirror desktop; password fields write-only); import/export buttons.
- Downloads page: picker (clients multi-select with search, years multi-select, doc types checkboxes in `HANDLER_ORDER`), Start → job card with per-client rows, live status/log panes, queue position, Stop button, recent jobs list.
- Settings page (web): section-navigated workspace covering profile/appearance (theme, default page, dashboard edit mode), general toggles and output folder, assessment years and groups, web interface and plugins, email/SMTP and templates, e-Proceedings auto-fetch, calendar sync (CalDAV/ntfy/Google), backup settings and about/shortcuts. Server-level settings (port/bind/access mode/plugins) are saved from the web page with a restart notice; the access token stays visible only in the desktop app. See D10 in the ADR.
- Styling: Tailwind + shadcn/ui components, CSS variable tokens for light/dark derived from desktop brand colours; keyboard focus visible; responsive breakpoints; loading skeletons; plain-language empty/error states.

### 6.10 Extensibility (Phase 4 design baseline)

- Server registry: `NavEntry`, `WidgetManifest` (`id, title, description, kind, defaultSize, minSize, configSchema, dataEndpoint, permissions, entryUrl?`), `register_router(prefix, router)`; core registers built-ins at startup; `plugins/` directory auto-discovery loads plugin modules that call `register(registry)`; a broken plugin is logged and skipped.
- `GET /api/registry` returns nav entries + widget manifests for the signed-in profile; `GET /api/nav` maybe merged into it.
- Built-in generic widget kinds: `stat`, `list`, `table`, `chart`, `markdown`, `job-status`, `activity` — data from their `dataEndpoint` JSON contract, rendered by core React components. A plugin can therefore add a widget + endpoint + nav entry **without editing core frontend files** (acceptance criterion). Optional `entryUrl` dynamic ES module for advanced trusted local plugins (documented as trusted local install).
- `plugins/sample_notice/` sample: registers a nav page and a `stat`/`markdown` dashboard widget fed by its own endpoint — proves the mechanism; loads only when enabled in Settings (default off) and documented in `Documentation/WEB_FRONTEND.md`.
- Dashboard grid: `react-grid-layout` drag/resize; add/remove/configure widgets; responsive layouts saved per profile; multiple saved dashboards/custom dashboards (if time allows in Phase 4, otherwise single dashboard with add/remove/resize; custom multi-dashboard is listed as explicit Phase 4 remainder).
- Preferences: `GET/PUT /api/preferences` (`web_preferences.json`: `{profiles: {<id>: {name, theme, default_page, dashboards, columns, filters, updated_at}}}`) atomic writes with lock; theme applied via `data-theme` CSS variables immediately.
- Branding: `/api/branding` returns firm name/logo settings (non-secret) to style login/shell; overridable in Settings without code changes.

---

## 7. Phased delivery plan (independently verifiable sub-plans)

### Phase 0 — Walking skeleton (SESSION 1)

**Goal:** `python app.py` starts server on LAN, prints URL, serves a React shell with token login and health check; desktop unaffected; Settings controls work.

**Deliverables**
1. `server/net.py` (LAN IP detection, bind host resolution, URL formatting) + tests.
2. `server/runtime.py` (`BackendRuntime` thread/loop, `WebServerController` start/stop/restart, uvicorn task) + tests.
3. `server/app.py`, `server/auth.py`, `server/routers/system.py`: `/api/health` (version, app, `frontend_built`), `/api/auth/login|logout|session|rotate-token`, `/api/me`, `/api/nav`, `/api/registry` (placeholder), `/api/preferences` (theme/profile minimal), static SPA mount + fallback; host/origin middleware; error format.
4. Token generation/storage (`web_access_token_enc`), rate limiter, cookie sessions; security tests.
5. Desktop integration: settings keys (`web_enabled`, `web_port`, `web_bind_mode`), start/stop on app start/close, URL + LAN warning logged; Settings page "WEB INTERFACE (LAN)" section (enable, port, LAN/localhost, URL copy, token show/copy/regenerate, status).
6. `web/` scaffold (Vite React TS Tailwind shadcn), login page, app shell, dashboard route with sample KPI + server status widget, settings/theme toggle, build to `web/dist` (committed).
7. `requirements.txt` (`fastapi`, `uvicorn`, `sse-starlette` if used in Phase 0), dev deps for tests (`httpx` in CI), `.gitignore` (`web/node_modules`, etc.), `web/package-lock.json`.
8. CI: `web-backend` pytest job, `web-frontend` job (`npm ci`, `tsc --noEmit`, `vitest run`, `npm run build`, dist staleness check), extend identifier guard to `.ts/.tsx` and skip `node_modules`.
9. Docs: `Documentation/ADR-web-frontend.md`, `Documentation/WEB_FRONTEND.md` (setup, firewall Windows/Linux/macOS, security notes), README dev note; extend `test_no_real_identifiers.py` suffix list.
10. Licence inventory script + allowlist + CI check (Python + npm) and generated `Documentation/THIRD_PARTY_LICENSES.md` (or `.json`) from Phase 0 dependencies.

**Verification**
- Automated: `pytest tests/web` green; `npm run typecheck`, `npm run test`, `npm run build`; guard tests (`test_no_real_identifiers.py`, `test_theme_contrast.py`) green; licence check green.
- Manual: fresh start shows LAN URL in log/Settings; open from a second device on LAN → login page → token login → shell/dashboard → theme toggle persists; `/api/health` works unauthenticated but leaks nothing; `/api/clients` (future route placeholder protected) or `/api/me` returns 401 without session; wrong token rate-limited; disable in Settings + restart → no server; `127.0.0.1` override works; port-in-use message; desktop clients/download flows still work unchanged.
- **Exit gate:** all above pass, no regressions in existing pytest suite (run full `tests/` + `test_*.py`), then proceed to Phase 1.

### Phase 1 — Clients + Downloads (SESSION 2; split into small commits if needed)

**Goal:** Real work from the browser: manage clients, start/stop a download job, watch live progress/logs.

**Deliverables**
1. Extract years helper (`core/years.py`) and browser manager de-singleton; wire desktop to helper (tests).
2. Extract `core/batch_runner.py` from `_execute_batch`; desktop adapter wired; behaviour-preserving tests with fake handler/vault/log/browser; existing GUI/batch tests pass.
3. Vault per-path lock + concurrency test.
4. `core/automation_gate.py`; desktop start check + release; web job worker acquires it.
5. `core/jobs.py` JobQueue + event history + cancellation; `server/routers/jobs.py` REST + SSE + `server/prefs.py` job/profile handling.
6. `server/routers/clients.py` CRUD/import/export/meta with redaction; `python-multipart` added; tests.
7. Frontend Clients page + forms/import/export; Downloads page with picker, live job cards/rows/log pane, stop, recent jobs; dashboard widgets wired to real summaries; preferences for theme/default page saved server-side.
8. Docs updates (`WEB_FRONTEND.md` API/UX notes, `ADR-web-frontend.md` runner decision), backlog/CHANGELOG notes as appropriate, full test suite + frontend tests; manual live test with a synthetic/fake handler plus a real developer-supplied local test run only if developer chooses (credentials never committed).

**Verification**
- Automated: batch_runner tests (order, status strings, retry, stop, skip, vault writes, log_history records, error paths), job queue tests (FIFO one-at-a-time, queue position, cancellation, SSE event replay/snapshot, stop), API tests (auth required, redaction, validation, 404s, import/export round trip on synthetic xlsx), desktop regression tests; frontend tests for clients table/filter/sort, downloads picker, job progress/log rendering, SSE reconnect.
- Manual: from browser on second device: add/edit/delete `Sample Client` (synthetic), import/export template, start a job with a safe/fake handler, see rows update live, stop mid-run, see status "Stopped", queue two jobs → second waits, desktop start blocked while web job runs with clear message, desktop batch still works when web idle; verify logs mask PAN and no secrets appear in network responses.
- **Exit gate:** all pass; desktop unaffected with web disabled.

### Phase 2 — Documents / files (later; own detailed sub-plan)

- File listing per client/year via `core/client_presence.py` identities; download single file; zip; 26AS TXT→Excel/HTML; AIS JSON→Excel using vault client's PAN/DOB server-side; path-traversal/security tests; UI file browser + download buttons; docs. Verification: automated traversal tests + manual download/zip/convert from browser.

### Phase 3 — Workspaces (later; one sub-plan per workspace)

Placeholders only for now (to be detailed when started): e-Proceedings (IT + GST), Litigation Hub, Drafting, Challans viewer, Return Status, GST Returns & Ledgers + reconciliation, Computation of Income, Settings parity, Help/User Manual. Each reuses existing `core/`/`automation/` logic — no Qt imports.

### Phase 4 — Extensibility & personalisation (later; own detailed sub-plan)

- Registry + plugin discovery + sample plugin (`plugins/sample_notice/`) + generic widget kinds + `GET /api/registry`.
- Dashboard grid drag/resize/add/remove/configure + saved layouts + custom dashboards.
- Per-profile preferences (theme/system, default page, column visibility, saved filters), branding overrides, responsive/accessibility polish, design-token docs.
- Verification: add sample plugin by dropping folder in `plugins/` + enabling → new nav page and dashboard widget appear without rebuilding frontend; layout survives reload; theme/prefs persist per profile; accessiblity/contrast + keyboard checks; sample plugin has no real data.

### Future / deferred (not planned in detail yet)

- Unifying remaining desktop browser flows onto the shared job queue; WebSocket upgrades if needed; Chrome/CAPTCHA streaming; HTTPS/TLS; multi-user named accounts beyond chosen D2; sharing backend services with MCP server #75; QR code for URL; tablet-optimised dedicated screens.

---

## 8. Licence inventory

**Proposed new runtime Python dependencies** (verify actual licences at install time): FastAPI (MIT), Uvicorn (BSD-3-Clause), Pydantic (MIT), `sse-starlette` (BSD-3-Clause, if used), `python-multipart` (Apache-2.0, Phase 1 uploads), `httpx` test-only (BSD-3-Clause). All AGPL-3.0-or-later compatible.

**Proposed new frontend dependencies** (verify from lockfile): react, react-dom, react-router-dom (MIT); vite, typescript (MIT/Apache-2.0); tailwindcss (MIT); shadcn/ui generated code + @radix-ui/* (MIT); @tanstack/react-query (MIT); zustand (MIT); lucide-react (ISC); react-grid-layout (MIT — pin a MIT-licensed version); recharts (MIT); qrcode.react (ISC, optional); vitest / @testing-library/react (MIT); eslint (MIT). No external runtime CDN assets.

**Inventory mechanism:** `scripts/check_licenses.py` produces `Documentation/THIRD_PARTY_LICENSES.json`/`.md` (Python via `importlib.metadata`/`pip-licenses`; Node via reading `web/package-lock.json` + `node_modules/*/package.json` or `license-checker-rseidelsohn`). Allowlist: AGPL-3.0-or-later, MIT, ISC, BSD-2-Clause, BSD-3-Clause, Apache-2.0, 0BSD, Python-2.0, PSF-2.0, MPL-2.0 (only if file-level, needs review), CC0-1.0 for tiny data; anything else fails CI with the package name. Check dev deps too (flag disallowed).

---

## 9. Security & privacy checklist (to verify in tests/review)

- [ ] All data APIs require session; health/login only public; nothing sensitive in health/nav/registry.
- [ ] No client password/DOB/encrypted field/token in any API JSON, SSE event, log line, error response, or job record. Redaction tests enforce.
- [ ] Token stored encrypted via vault helper, never logged, never returned by API; rotation invalidates sessions; logout works.
- [ ] Login rate limit + constant-time compare; Host/Origin checks; no CORS wildcard.
- [ ] Job inputs validated server-side (client IDs in vault, years in year list, doc types in `HANDLERS`, output dir fixed server-side).
- [ ] File endpoints (Phase 2) block traversal/symlink/absolute paths; only inside configured output root; safe Content-Disposition.
- [ ] Vault read-modify-write locked per path; concurrent client edit + job status write test.
- [ ] Server binds only chosen address; LAN warning visible; `python app.py` with web disabled opens no port.
- [ ] Failure paths leave desktop app running; stop/shutdown closes browser and server thread cleanly.
- [ ] `test_no_real_identifiers.py` passes (and now scans `.ts/.tsx`); all fixtures synthetic.

---

## 10. Testing & CI

- Python tests under `tests/web/` (pytest): net, auth, static/health, runtime start/stop, jobs API/queue/SSE, clients API/redaction, vault lock, batch runner fakes, licence check. Use temp dirs/temp vault (`tmp_path`), synthetic clients (`Sample Client`, `AABCP1234F`, `testpass`), placeholder filenames. No real portal responses.
- Frontend tests (Vitest + Testing Library + jsdom): auth/login, app shell/nav, clients table/filter/sort, download picker/job progress rendering, SSE hook reconnect logic (mock EventSource), theme/prefs store.
- CI additions in `.github/workflows/ci.yml`: `web-backend` (pip install requirements + pytest tests/web + existing tests smoke), `web-frontend` (setup Node 22, `npm ci`, `npm run typecheck`, `npm run test`, `npm run build`, `git diff --exit-code web/dist` to ensure committed dist is current), `licenses` (script). Keep existing `build-check` and `guards` jobs green.
- Manual verification checklist per phase (above). Packaging smoke: build Windows Nuitka/installer (if toolchain available) launches and serves bundled frontend; document commands in `Documentation/WEB_FRONTEND.md`.
- Update `scripts/setup.sh` / README dev setup with Node steps for frontend development (end users don't need Node).

---

## 11. Risks and mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| Extracting `_execute_batch` changes desktop batch behaviour (status persistence, retry, skip/stop, tray completion) | Medium | Pure move first with tests mirroring current behaviour; desktop adapter thin; run existing tests + manual smoke; keep old code path until parity verified in same branch |
| Playwright/browser singleton shared across two loops (desktop vs web) breaks | Medium | Independent `BrowserManager` instances per owner loop + process-wide automation gate; test job start/stop sequences |
| Vault read-modify-write lost updates between UI and job thread | Medium | Per-path lock + test; atomic writes already exist |
| LAN security incident (token sniffing / open vault) | Medium | Token gate by default, LAN warning, `127.0.0.1` option, no secrets in API, rate limit, docs; never default-open |
| Frontend/Node build toolchain adds friction for contributors | Low | Commit `web/dist`, CI builds/checks; dev-only Node requirement documented |
| Licence violation from a transitive JS package | Low–Medium | Allowlist check in CI from lockfile; pin versions; no CDN |
| CAPTCHA blocks headless web-launched jobs | Medium | Out of scope per issue; show clear "needs manual login" status; desktop remains fallback; revisit streaming later |
| Scope creep across huge feature list | High | Phased sub-plans with exit gates; Phase 0 walking skeleton first; Phase 3 placeholders only until reached |
| Packaging misses web assets / uvicorn hidden imports | Medium | Include dist in Nuitka/PyInstaller/briefcase; packaged smoke; document in build checklist |
| Test suite time / GUI tests on Linux CI | Low | Web tests headless; GUI tests offscreen already; keep jobs separated |

---

## 12. Documentation deliverables

- `Documentation/ADR-web-frontend.md` — decisions D1–D4, runtime/threading model, desktop coexistence, assets-in-repo, security/residual risks, licence stance.
- `Documentation/WEB_FRONTEND.md` — how it works, how to run dev (`npm run dev` + app), build (`cd web && npm ci && npm run build`), settings (enable/port/bind/token), firewall rules (Windows Defender Firewall, ufw/firewalld, macOS), security notes, API overview (Phase 1), plugin SDK (Phase 4), troubleshooting (port in use, IP changed, login fails, frontend not built).
- Update `Documentation/README.md` (index) and `Documentation/PRD.md` (feature) as appropriate; `Documentation/CHANGELOG.md`/`CHANGELOG.md` at release time; `AGENT.md` project layout + conventions after implementation; `Documentation/ISSUES_BACKLOG.md` if present (currently gitignored/absent in checkout). Issue #74 closing comment with changes, verification, commit SHA/PR at the end.

---

## 13. Open questions / decisions tracker

| ID | Question | Status |
|---|---|---|
| D1 | Frontend stack choice (React+Vite+TS+Tailwind+shadcn recommended) | **Approved** |
| D2 | LAN auth model (shared token + profile recommended vs named accounts vs open) | **Approved: open on LAN default, token option kept** |
| D3 | Delivery cadence (Phase 0 then continue recommended) | **Approved** |
| D4 | Commit built `web/dist` (recommended) | **Approved** |
| — | Web UI for desktop-only legacy dialogs: keep desktop-only until Phase 3, then port | Decided in plan; record in ADR |
| — | Browser file downloads vs local folder: files stay in server output folder; browser fetches via Phase 2 endpoints | Decided in plan; record in ADR |
| — | Relation to #99/#102: issues not found on GitHub; independent web design system using shared brand colour tokens | Decided in plan; revisit if issues/designs appear |
| — | QR code for URL: optional, after Phase 0 if time | Deferred detail |



---

## 14. Progress log

- 2027-01-01: Phase 0 complete and committed on `feature/74_extensible_web_frontend` (`0b2fc15`). FastAPI skeleton, static serving, auth/prefs scaffolding, desktop Settings panel, React/Vite/Tailwind scaffold, dashboard/settings shell, ADR + WEB_FRONTEND docs, CI wiring, synthetic tests. Desktop offscreen smoke passed.
- 2027-01-01: Phase 1 complete. Shared core services added (`core/years.py`, `core/automation_gate.py`, `core/vault_lock.py`, `core/log_history.py`, `core/jobs.py`, `core/batch_runner.py`); vault per-path locking, de-singleton `BrowserManager`, desktop automation gate, and desktop batch adapter wired to the shared runner. Added clients CRUD/meta/import/export/template API with redaction, jobs API + SSE replay + stop + FIFO queue, and the shared web job runner. Frontend Clients/Downloads pages, API/SSE hooks, dashboard recent jobs and nav updates complete. Tests: `tests/web` (clients/jobs/core Phase 1/plugins/files) pass; frontend typecheck/tests/build pass; `test_no_real_identifiers.py`, `test_theme_contrast.py` pass; desktop offscreen smoke passed. Docs/ADR/CI updated for Phase 1.
- 2027-01-01: Phase 2 complete. Added `core/files.py` and `/api/files` (folders, list, download, zip, convert) with server-side download root, client-folder scoping, traversal/symlink/Windows junction rejection, zip temp cleanup, and server-side 26AS/AIS conversions using vault credentials. Added Documents page (`/documents`), nav/default page entries, API/hooks/types, frontend tests, and backend file/junction tests.
- 2027-01-01: Phase 4 complete (extensibility + personalisation). Registry now supports local plugin discovery under `plugins/`, enabled via `web_plugins` (desktop Settings checkbox for the sample plugin); plugin routers are session-protected and broken plugins are skipped. Added sample plugin `plugins/sample_notice/` (nav page + endpoint-driven widget), generic endpoint-driven widget/page rendering (no core frontend change needed), per-profile dashboard layout saved through `/api/preferences` (`dashboard.widgets`), and Dashboard edit mode (drag/move, resize, hide/add, reset). Docs/ADR updated for Phase 2/4; licence inventory regenerated with `python-multipart` and `sse-starlette`.
- Verification snapshot: `pytest tests/web` 108 passed / 2 skipped; frontend 56+ tests passed; `test_no_real_identifiers.py` and `test_theme_contrast.py` passed; desktop offscreen smoke passed. One unrelated pre-existing failure remains in `tests/test_gst_returns_ui.py` (message wording; no web files touched).
- 2027-01-01: Phase 3 web workspaces first pass complete. Added shared router dependencies (`server/routers/_deps.py`) and routers for Income Tax/TDS (`tax.py`: return status, saved Income Tax/TDS challans + safe downloads), GST (`gst.py`: returns/ledgers overview, return preview tables, safe file download, reconciliation workbook download), Litigation & Drafting (`litigation.py`: overview, add matter, hearing, note), Mail Docs (`mail.py`: options/scan/send using existing emailer + active template, SMTP configured in desktop Settings, no SMTP secrets returned), and Activity Log (`activity.py`: email log tail with PAN/password redaction + recent jobs). Added web pages Income Tax, TDS, GST, Litigation, Mail Docs, Activity Log and Help, hub-style nav entries/default pages, Dashboard workspace shortcuts and Downloads preset links (`?docType=`). Desktop app remains unchanged; live portal fetches and new TDS challan generation remain desktop actions while the web shows saved/vault data and starts download jobs via presets.
- Phase 3 verification snapshot: backend `tests/web` 149 passed / 3 skipped; frontend 14 files / 90 tests + typecheck + production build pass; guards and licence check pass; desktop offscreen smoke passed. Remaining Phase 3 gaps (explicit future work): full e-Proceedings case workspace (files browsable via Documents), GST proceedings case workspace (files via Documents), GST returns interactive full-year charts beyond preview tables, drafting templates, and Settings/Help parity for desktop-only administration.
- 2027-01-01: Gap-fix and UX refresh complete on the branch. Added `/api/income-tax/proceedings` and `/api/gst/proceedings` with whitelisted file downloads and case actions, Computation of Income API + Excel download, GST full-year returns preview, and pages for Income Tax e-Proceedings, Computation of Income and GST Notices & Orders (with `?case=` preselection). Reworked `/api/litigation` to expose unified cases/events/KPIs from the Qt-free litigation adapters, matter/fee CRUD, case state/replied/ignore/link actions, hearings/notes and masked-by-default `.ics` export. Added `/api/drafting` with `web_drafting` storage, built-in templates/standards, merge fields, drafts/duplicate/snapshots/restore. Rebuilt the Litigation page as a research-driven workbench (8 clickable KPIs, Dashboard/Calendar/Matters/Tribunals, sortable master-detail table, detail actions, next 7 days, portfolio mix, fee exposure, month calendar, fee ledger) and added the split-pane Drafting workspace (`/litigation/drafting`) with templates, editor/preview, resizable panes, Sources/Standards/Checklist, snapshots, local helpers and export. Updated Settings default pages, Help, mock fixtures, Workspaces tests, docs (`WEB_UX_RESEARCH.md`, `WEB_FRONTEND.md`, ADR D9, README, AGENT.md), and rebuilt `web/dist`. Verification: backend `tests/web` + identifiers + theme contrast 179 passed / 4 skipped; frontend 19 files / 131 tests + typecheck + production build passed.
- 2027-01-02: Frontend design refinement and feature pass (using the installed impeccable, frontend-design and ui-ux-pro-max skills). Refined the design tokens (success/warning/info/brand panel tokens, typography stack, selection/caret/scrollbars, reduced-motion handling, balanced headings, page-enter animation), base components (Button sizes/motion, Card elevation, Input/Select focus and hover, rounded pill Badges, ThemeToggle). Added grouped sidebar navigation with nested section links (Income Tax, GST, Litigation), current-page header breadcrumb, skip-to-content link, and a Ctrl/Cmd+K command palette with keyboard navigation, quick jump pages, page/action commands, theme/refresh/sign-out actions and client search by name/PAN/email/group opening Clients filtered. Added split-panel AuthShell for sign-in/onboarding. Redesigned Dashboard with brand welcome header, quick actions, linked KPI cards, grouped workspace launcher, recent jobs with progress bars, upcoming litigation deadlines for the next 7 days, and sharper server/access panel. Added `/litigation?tab=calendar` and `?new=matter` deep links plus Clients `?q=` deep link; removed uppercase eyebrow labels and refined litigation KPI/header styling. Verified with Playwright screenshots, impeccable measure align (0 findings on Dashboard/Litigation/Drafting/Clients), overflow/console/small-target audit clean, frontend typecheck + 20 files / 137 tests pass, rebuilt `web/dist`.
- 2027-01-02: Settings parity complete on the branch. Added `server/routers/settings.py` (`/api/settings` GET plus session + CSRF mutations for general, assessment years, groups, web interface/plugins, email/SMTP + templates, e-proceedings auto-fetch + clear warnings, calendar CalDAV/ntfy/Google, and backup), returning a whitelisted payload with write-only secrets, `has_*` flags, clear flags, no absolute server paths (output/backup) and no access token. Added validation for ports, times, active days/scope/actions, email templates/active template, calendar secret preservation, backup limits/destinations and safe relative backup include/exclude paths; extended the desktop-to-web sync for calendar/Google sync maps. Rebuilt the web Settings page with section navigation and `?section=` deep links covering Profile & appearance, General, Years & groups, Web & plugins, Email, Auto-fetch, Calendar, Backup and About/shortcuts; added `Textarea`, shared settings form helpers, types/API/hooks and mock fixtures. Updated Mail Docs/Help/README/WEB_FRONTEND/ADR (D10) wording to point to Settings → Email. Added `tests/web/test_settings_api.py` (11 tests) and expanded `web/src/__tests__/settings.test.tsx` (11 tests). Verification: backend `tests/web` + identifier + theme contrast 190 passed / 4 skipped; frontend 20 files / 144 tests + typecheck + production build pass; `web/dist` rebuilt; licence check pass.
- 2027-01-02: Tax workspace navigation and dashboard KPI pass. Removed Downloads and Documents from `/api/nav`, the sidebar fallback nav, dashboard workspace launcher and group navigation; renamed the Clients sidebar group to Clients & mail. Extracted reusable `DownloadsWorkspace` and `DocumentsWorkspace` components and added URL-backed tabs (`?tab=`) inside Income Tax (Overview/Downloads/Documents), GST (Returns/Ledgers/Reconciliation/Downloads/Documents) and TDS (Overview/Downloads/Documents), scoping document types and recent jobs per tax type and clearing `docType` presets on manual tab switches. Updated quick links in tax and proceedings pages to open the matching tax tab. Expanded Dashboard to eight clickable KPI cards (clients, active and queued jobs, open cases, due in 7 days, overdue cases, linked matters, fee outstanding) linking to `/clients`, `/activity` and `/litigation?kpi=...`; Litigation now applies `?kpi=` filters (and opens Matters for linked matters/fee outstanding). Legacy `/downloads` and `/documents` routes remain for old bookmarks/default pages outside the sidebar. Updated Help, WEB_FRONTEND, ADR D11, AGENT.md, mocks and frontend/backend tests; rebuilt `web/dist`. Verification: frontend 20 files / 150 tests + typecheck + production build pass; backend `tests/web` + identifier + theme contrast pass; licence check pass.

- 2027-01-02: Standalone server and live return-status pass. Added `server/__main__.py` and `run_web.py` to start the web server without PyQt6 with CLI overrides, token show/rotate commands and clean shutdown; `server/runtime.py` now accepts per-run `settings_override` without rewriting the vault. Fixed shared GST jobs so GST-only runs sign in through the GST portal, skip ITD warmup, pass the client folder to the GST handler and use PAN-or-GST-username folder identity; web job creation rejects mixed GST/other document types and validates GST/TDS credentials. Scoped tax Downloads client choices by tax type. Added live return-status checks: `POST /api/income-tax/return-status/check`, `return_status` runner path, return-status flags/year options and the Income Tax Live portal check UI. Updated WEB_FRONTEND, ADR D12 and tests (`test_standalone_server.py`, `test_return_status_api.py`, GST batch/job tests); rebuilt `web/dist`. Verification: backend `tests/web` + identifier + theme contrast pass; frontend 20 files / 151 tests + typecheck + production build pass.

- 2027-01-02: Settings side-effect actions pass. Added session + CSRF endpoints for email test/export/import, CalDAV test/create, ntfy test, calendar Sync now, Google OAuth connect/status/complete/cancel/disconnect/ensure-calendar, backup run/repository/verify/purge-preview/purge/restore-plan/restore, and in-process web server restart. Added `WebServerController.restart()` and `AppContext.restart_callback`; backup responses sanitize server paths and refuse encrypted repositories/active jobs; restore always takes a safety backup. Rebuilt web Settings UI with these actions and updated Help/About copy, mock routes, backend tests (`test_settings_actions_api.py`, 4 tests) and frontend tests (`settings-actions.test.tsx`, 5 tests). Updated WEB_FRONTEND and ADR D13.

- 2027-01-02: Help and system pass. Added `server/routers/system_help.py` with authenticated `/api/help/manual` (self-contained user manual HTML generated by Qt-free `ui.user_manual`, cached) and `/api/system/updates` (wraps `updater.check_for_update` with a 12s wait). Added Help page Help and support card with manual link, update check result, release link and GitHub bug/feature report links; tests `test_help_system_api.py` and updated `workspaces.test.tsx`.

- 2027-01-02: Triage-first proceedings and pre-filing drafting UX pass. Added `web/src/lib/notice-triage.ts` (portal date parsing, backend-matching KPI predicates, deadline-sorted action queue builders and case due summaries) and shared `NoticeActionQueue` component. Income Tax e-Proceedings and GST Notices & Orders now have clickable KPI cards (URL-backed `?kpi=`), a deadline-sorted Action queue with show-all and per-case due badges, and open a queued case directly; `?case=` deep links apply once so other cases remain selectable. Litigation dashboard adds a Next hearing focus card with relative countdown and Open case shortcut plus Today/Tomorrow/In Nd labels in Next 7 days. Drafting Checklist adds local readiness summary/count, unresolved `[bracket]` fields, verification and filing-date checks with one-click verification clause insert, linked-case deadline warning, save-state check and jump-to-field selection for merge/bracket tokens. Rewrote `Documentation/WEB_UX_RESEARCH.md` to generic patterns without third-party product names/links; updated WEB_FRONTEND, ADR D15 and tests (`notice-triage.test.ts`, proceedings/litigation/drafting tests). Verification: frontend 22 files / 179 tests + typecheck + production build pass; backend `tests/web` + identifier + theme contrast 230 passed / 4 skipped; rebuilt `web/dist`.

- 2027-01-02: Synthetic sample-data seed script. Completed `scripts/seed_sample_vault.py` with CLI (`--vault`, `--download-root`, `--app-dir`) and idempotent seeding of: 8 synthetic clients and groups; settings, email templates and return status; download history; Income Tax documents (26AS, AIS/TIS, ITR form/receipt/ITR-V/acknowledgement/JSON/status, intimation, paid/payable challans), Form 168 for TY 2026-27, TDS challans; IT e-Proceedings meta trees across notice/penalty/assessment/appeal/rectification/revision/default assessment with VC hearings, delayed and upcoming deadlines; GST notices/orders across DRC-01, DRC-07, ASMT-10, ASMT-05, REG-17, APL-01, APL-04, DRC-01C and MOV-10; GST returns and ledgers; litigation matters/fees/links, case history/hearings, ITAT/GSTAT/CESTAT tracker rows; 3 drafting drafts with snapshot; IT/GST sync history runs; and marked sample activity/email log lines. Added `tests/web/test_seed_sample_vault.py` (2 tests covering API model counts, files and idempotency) and documented the command in `WEB_FRONTEND.md`. Populated gitignored sample data in the worktree and main repo root. Verification: `scripts/seed_sample_vault.py` run twice with stable counts; API smoke via TestClient returned clients 8, IT e-Proceedings 11, GST proceedings 18, litigation 33 cases / 5 matters / 8 fees / 4 tribunal rows, drafting 3 drafts, activity logs 4/4; seed tests 2 passed; guards (`test_no_real_identifiers.py`, `test_theme_contrast.py`) pass.

- 2027-01-03: Focused drafting workspace and AI helper pass. Decluttered `DraftingPage`: removed permanent template gallery and Standards tab; templates moved to the New draft dialog; formatting compacted; find/replace behind a toggle; snapshots/duplicate/print/delete in a Draft actions menu with a Versions dialog; pre-filing checks behind a header button; right panel now has AI helper and Matter tabs. Added `GET /api/drafting/context` (linked case/matter, events, history, hearings and client documents with relative paths) and a Matter panel showing linked documents, compact case summary and collapsed Events/History/Hearings/Add note sections. Added `server/ai_assistant.py` with encrypted vault settings (`ai_helper`), OpenAI-compatible and Anthropic Messages API calls, prompt assembly grounded in draft/selection/case/matter/plain-text document excerpts, safe error mapping and connection test. Added settings API `PUT /api/settings/ai`, `POST /api/settings/ai/test`, `SettingsAI` type and `AISection` settings page; drafting page AI tab shows off state or chat with quick prompts, Insert at cursor and Copy, and posts to `POST /api/drafting/assist`. Added backend tests in `test_drafting_api.py` and `test_settings_api.py`; rewrote `drafting.test.tsx` and added AI settings test in `settings.test.tsx`. Updated `WEB_FRONTEND.md`, ADR D9/D10/D16, `WEB_UX_RESEARCH.md` and mock fixtures. Verification: backend `tests/web` + identifier + theme contrast 237 passed / 4 skipped; frontend 22 files / 182 tests + typecheck + production build pass; live Playwright smoke against the seeded sample vault confirmed 0 horizontal overflow at 1440/1024/390 px, 3 drafts, 8 template rows only behind New draft, AI-helper off link to `/settings?section=ai`, checks dialog, and 117 linked document download links in Matter; rebuilt `web/dist`.

- 2027-01-03: Fix drafting Print to print only the document. Added an on-demand body-level print root (React portal) with a print-only stylesheet that hides the entire app shell, prints the rendered title/markdown document with readable serif typography, tables and margins, and removes the portal after the print call. Added a drafting test asserting the print root sits outside `#root`, contains only the title/body, avoids duplicate leading headings, and is removed afterwards. Verification: frontend drafting 16 tests pass; typecheck and production build pass; guards pass.

- 2027-01-03: Single link in drafting. Removed the separate Linked matter selector, matter context card, matter badge and duplicate matter wording from Litigation Drafting; drafts now link only to a Case (right panel tab renamed Case, checklist/assistant copy updated). Changing the case link clears any legacy `matter_id`; `useDraftingContext` and the API client now send only `case_uid`; backend context/assist retain legacy `matter_id` fallback and omit separate matter context when a case is present. Updated drafting tests (17 tests including clearing legacy matter link), docs and plan. Verification: frontend 22 files / 184 tests + typecheck + production build pass; backend drafting tests and guards pass.

- 2027-01-03: Downloads year picker simplified. Replaced the inline year checkbox list in `DownloadsWorkspace` (used by the standalone Downloads page and the Income Tax/GST/TDS Downloads tabs) with a single `YearMultiSelect` dropdown: trigger shows selected summary (`Select years`, one year, `N years selected` or `All years (N)`), panel has **All** and **None** actions and year checkboxes, closes on outside click or Escape, and preserves option order in payloads. Updated downloads tests (8 tests including All/None/Escape) and docs. Verification: frontend 22 files / 185 tests + typecheck + production build pass.

- Manual merge with fork `main` is left to the user.
