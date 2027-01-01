# AayDocCapio — Developer Guide & AI Agent Guidelines

AayDocCapio is a PyQt6 desktop app for Indian CAs and tax professionals. It automates bulk download of Form 26AS, AIS, and TIS from the ITD e-Filing portal (`eportal.incometax.gov.in`) using Playwright browser automation. All client credentials are stored locally in an AES-128 encrypted vault — nothing is uploaded anywhere.

---

## AI Agent Response & Workflow Guidelines

### Mandatory workflow for every feature / bug fix / debug request

Follow these steps in order — no step is optional:

0. **Work on a dedicated branch** — at the start of a new chat/session, always create and switch to a fresh branch off `main` (`git checkout -b <type>/<short-description>`, e.g. `feature/bulk-ais-export` or `fix/26as-timeout`). If the task relates to an existing GitHub issue, switch to (or create) that issue's own branch and name it after the issue (`<type>/<issue-number>_<short-description>`, e.g. `fix/42_26as-timeout`). Never do feature/bug work directly on `main`, and never share a branch across unrelated tasks — this keeps the code clean and avoids confusion when other agents are working simultaneously.
1. **Open a GitHub issue** — before anything else, create a GitHub issue for the task (`gh issue create`). Use the appropriate label (`bug`, `enhancement`,'Feature') and priority (`P1`/`P2`/`P3`). Record the issue number.
   - Every issue body must mention the creation/report date in `YYYY-MM-DD` format.
2. **Plan** — prepare an implementation plan, save it as a `.md` file in the untracked `PlansofThisProject/` subfolder, and get user approval before writing any code.
   - Plan filenames must start with the issue number prefix: `F-<n>_<description>.md`, `B-<n>_<description>.md`, etc. (e.g. `F-13_last_20_log_history.md`).
3. **Implement** — build the feature or fix following the approved plan.
4. **Update documentation** — update `Documentation/ISSUES_BACKLOG.md` and any other relevant files in `Documentation/` to reflect the completed work.
5. **Close the issue** — before closing any GitHub issue, add a closing comment that states what changed, the verification performed, and the commit SHA or PR reference when available. Then close the GitHub issue (`gh issue close <number>`) once the implementation is done and verified.

### General guidelines

- **Plain English Only:** When explaining anything to the user (what a bug was, what changed, how something works, status updates), use plain, everyday language — not technical/programming jargon (no "race condition," "synchronous," internal variable/function names, etc.). The user is non-technical. Only use technical terms if the user explicitly asks for the technical explanation. This does not apply to the code itself, commit messages, or code comments — only to what's said to the user in conversation.
- **Concise Responses:** Avoid long conversational padding.

- **No Trailing Summaries:** Do not append summary sections at the end of responses.
- **No Emojis:** Do not use emojis in responses unless explicitly requested.
- **Proactive Execution:** Proactively run test/verification commands to ensure correctness.
- **Active Python Path:** Always use the explicit `.venv/bin/python` interpreter.
- **Adding Packages:** Verify the project dependency manager first (default to `venv + pip` and update `requirements.txt` via `pip freeze > requirements.txt`).
- **Compact Context:** Compact the context from time to time by summarizing findings or archiving logs to save tokens.
- **No Real Client Data, Ever:** No real client name, file, filename, identifier, username, password, or any other real-world detail may ever enter the codebase. This applies to code, comments, variable/string values, test fixtures, sample data, generated filenames, logs, screenshots, CHANGELOG entries, commit messages, PR/issue bodies and comments, plans, and documentation — everywhere, without exception. Never use a real client's name, company/entity name, username, TAN, PAN, GSTIN, DOB, email, phone, address, password, document filename, or any identifier that could point to a real person or entity. Always use the approved placeholders: names `Sample Client` / `Sample Pvt Ltd` / `Test User`; PAN `AABCP1234F`; TAN `ABCD12345E`; GST username `GSTLOGIN01`; email `client@example.com`; DOB `01-01-1990`; filenames `26AS_SampleClient_2023-24.txt`, `AIS_SampleClient_2023-24.pdf`; passwords `testpass` (never a real-looking or reused password).
- **Developer-Supplied Credentials for Testing:** If the developer gives you credentials (portal logins, real PAN/password/DOB, vault files, portal data exports) to test against, use them only in your local, untracked test environment. NEVER commit them to git/GitHub, never paste them into commits, PRs, issues, comments, or plans, and never hardcode them into the app, tests, or scripts. Delete any scratch file that held them once done.
- **Never Reuse Real Portal Responses:** Do not copy, paste, screenshot, or transcribe real portal/ITD responses (AIS/TIS JSON, 26AS TXT, PDF contents, error screens, activity-history text) into the code, tests, fixtures, or docs. Reconstruct realistic-looking but entirely synthetic dummy data for any sample or fixture. If a real response is needed to understand structure, reduce it to an anonymised schema and use invented values.
- **Placeholders Are Dummy Only:** All sample data written by the agent must be fabricated. If unsure whether a value is real, treat it as real and replace it with an approved placeholder.
- The guard test `test_no_real_identifiers.py` enforces this — run it before every commit (`pytest test_no_real_identifiers.py`).

## Collaboration & Planning Preferences

- **Evidence before architecture.** Verify domain facts (real data, real schemas, real behaviour) before designing against them — don't guess when something can be checked.
- **Ask before hard-to-reverse decisions; decide and record the rest.** Foundational choices (data layer, core tooling, external integrations) get confirmed directly. Lower-risk, easily-revisited choices can be made autonomously — but record the reasoning (as an ADR or equivalent), don't just decide silently.
- **Break plans into small, independently verifiable sub-plans.** Each piece should have its own goal, deliverables, and verification — not one monolithic block that only proves itself once everything is done.
- **Placeholder future work, don't plan ahead of what's known.** Stub out later phases/features so nothing is forgotten, but leave them undetailed until they actually start.
- **Make scope boundaries explicit.** What's in scope vs. deferred belongs in its own labeled section, not left implicit.
- **Dependency order should be real, not ceremonial.** Sequence work by genuine dependency, not artificial phase gates — stay agile (parallel work, short iterations, an early end-to-end "walking skeleton") within and across that order.
- **Everything discussed must land in the project**, not just live in conversation or scratch space — documentation, decisions, and diagrams need a durable home in the repo.
- **Plans keep evolving until explicitly approved.** Expect iteration before commitment, not during execution.

---

## Project Layout

```
AayDocCapio/
├── app.py                      # Single-file UI — main window, all Qt widgets
├── version.py                  # Single source of truth: __version__ = "X.Y.Z"
├── themes.py                   # ThemeColors dataclass, light/dark theme builders
├── vault.py                    # Encrypted client vault (AES-128 Fernet)
├── config.py                   # App paths (_app_dir, _default_download_dir)
├── utils.py                    # Shared utilities (get_timestamp, etc.)
├── as26_converter.py           # 26AS TXT → Excel + HTML converter
├── assessment_years.json       # AY list with enabled/disabled flags
├── requirements.txt            # Runtime pip dependencies
├── automation/
│   ├── auth.py                 # ITD portal login (Playwright, async)
│   ├── browser.py              # Chrome/Chromium launch + context factory
│   ├── downloader.py           # Batch orchestrator, per-client worker
│   ├── downloader_26as.py      # Form 26AS download flow
│   ├── downloader_ais_tis.py   # AIS + TIS download flow (see details below)
│   └── pdf_unlocker.py         # pikepdf-based PDF password remover
├── ui/
│   ├── widgets.py              # Reusable Qt widgets
│   ├── dialogs.py              # Modal dialogs
│   └── helpers.py              # UI helper functions
├── core/                       # Qt-free shared modules (desktop + web)
│   ├── automation_gate.py      # Process-wide gate: one browser batch at a time
│   ├── batch_runner.py         # Shared download batch runner (run_batch, BatchHooks)
│   ├── client_delete.py        # Quarantined client-deletion helpers
│   ├── client_presence.py      # Vault-backed identity lookup for document lists
│   ├── files.py                # Safe file listing, download, zip and conversion (Phase 2)
│   ├── jobs.py                 # FIFO download job queue, history and SSE events
│   ├── log_history.py          # Shared download log-history store
│   ├── vault_lock.py           # Per-vault-path re-entrant lock
│   └── years.py                # Assessment-year resolution helpers
├── server/                     # FastAPI backend for the local web interface (F-74)
│   ├── app.py                  # App factory, auth middleware, security headers, routes
│   ├── auth.py                 # Access-token gate and in-memory sessions
│   ├── job_runner.py           # Headless web job runner over core/batch_runner.py
│   ├── net.py                  # LAN/loopback bind planning
│   ├── prefs.py                # Per-profile web preferences (web_preferences.json)
│   ├── registry.py             # Built-in nav/widgets plus local plugin discovery
│   ├── runtime.py              # Background Uvicorn thread and JobQueue wiring
│   └── routers/
│       ├── _deps.py            # Shared router dependencies and safe download helpers
│       ├── activity.py         # Activity Log API: email log tail and recent jobs
│       ├── clients.py          # Clients CRUD, meta, export, template, import API
│       ├── files.py            # Documents API: folders, list, download, zip, convert
│       ├── gst.py              # GST API: overview, return preview, files, reconciliation
│       ├── jobs.py             # Download jobs API and SSE events
│       ├── litigation.py       # Litigation API: overview, matters, hearings, notes
│       ├── mail.py             # Mail Docs API: options, scan and send documents
│       └── tax.py              # Income Tax and TDS APIs: return status and saved challans
├── plugins/                    # Local web plugins (F-74 Phase 4; disabled by default)
│   └── sample_notice/          # Example plugin: nav page, endpoint and dashboard widget
├── web/                        # React + TypeScript + Vite frontend (built to web/dist)
├── tests/web/                  # Web backend/API tests (synthetic data only)
├── scripts/
│   ├── bump.sh                 # Version bump helper
│   ├── release.sh              # Full release automation (Linux/WSL)
│   ├── setup.sh                # Dev environment setup (Linux/macOS)
│   ├── setup_and_build.ps1     # Windows build (Nuitka + Inno + WiX)
│   ├── installer.iss           # Inno Setup script (EXE installer)
│   └── installer.wxs           # WiX MSI script
├── resources/                  # Icons, fonts, installer graphics
├── docs/                       # GitHub Pages landing page (index.html)
└── Documentation/              # ADRs, PRD, build guides, backlog
```

---

## Key Architecture Decisions

- **PyQt6** for UI — `QTableWidget` for client grid, `QDialog` for modals, stylesheet-based theming. Do not switch to tkinter or CustomTkinter.
- **Playwright async** for browser automation — each client gets an isolated `BrowserContext`. Never share contexts between clients.
- **Real Google Chrome** (`channel="chrome"`) is required for AIS/TIS downloads. Bundled Chromium silently fails on the AIS portal. 26AS works with either.
- **Fixed viewport 1600×900** — the ITD portal layout breaks at narrower sizes.
- **`asyncio.run()` in a background `QThread`** — keeps the Qt event loop alive during downloads. Never call Qt widgets from the worker thread; use signals.
- **`selected_ids` set** is the source of truth for client selection state. Checkbox visual state and count label must always be derived from this set, never the other way around.
- **Theme detection** — use `getattr(_t(), "name", "").lower() != "light"` to check for dark mode. `_t()` returns the active `ThemeColors` instance.
- **Document lists follow the vault (B-145)** — every view that lists downloaded files (`ui/eproceedings_model.build_cases`, `ui/gst_proceedings_model._scan_cases`, `automation/challan_index.scan_saved_challans`) skips a client folder whose PAN / GST username / TDS login is not in the vault, and never walks an underscore folder such as `_Deleted Clients`. The identities come from `core/client_presence.py`; a new document-list reader must call `identities_from_clients(...)` too. Filtering is read-side only — files are never renamed or erased.
- **Web interface shares the automation layer (F-74)** — the desktop app and the browser UI (`server/` + `web/`, documented in `Documentation/WEB_FRONTEND.md`) both run downloads through the Qt-free `core/batch_runner.run_batch`. Desktop and web jobs share the process-wide `core/automation_gate.AUTOMATION_GATE` (one browser batch at a time) and the per-vault-path re-entrant lock in `core/vault_lock.py`. `core/jobs.py` runs one FIFO web job at a time on the server thread; `server/job_runner.py` creates a fresh headless `BrowserManager` per job. Web APIs require a session (implicit in open mode), mutating `/api/*` calls need `X-Requested-With: AayDocCapioWeb`, and responses/job records/logs never include secrets, DOB, full PANs or local file paths. Phases 1–4 are available. Pages: Dashboard (with clickable KPI cards), Clients, Income Tax (with Overview, Downloads and Documents tabs, plus e-Proceedings and Computation of Income workspaces), GST (with Returns, Ledgers, Reconciliation, Downloads and Documents tabs, plus GST Notices & Orders and full-year preview), TDS (with Overview, Downloads and Documents tabs), Litigation (cross-module workbench with calendar, matters/fees and tribunals) plus Litigation Drafting, Mail Docs, Activity Log, Help, Settings (plus enabled plugin pages), and any of these built-in paths can be a profile default page. Phase 2 Documents serves files from the configured server download folder through `core/files.py` / `server/routers/files.py` and rejects traversal, absolute/drive paths, symlinks and Windows junctions/reparse points; e-Proceedings files are browsed in Documents. Phase 3 adds the workspace APIs (`server/routers/tax.py`, `gst.py`, `litigation.py`, `mail.py`, `activity.py`, helpers in `_deps.py`) for saved/vault data, downloads inside the tax workspaces, litigation editing and Mail Docs scan/send; the UX refresh adds `proceedings.py` (Income Tax e-Proceedings and GST proceedings with whitelisted file downloads), `computation.py` (Computation of Income and Excel download), `drafting.py` (vault setting `web_drafting` templates/drafts/snapshots), extended `gst.py` full-year preview and `litigation.py` unified cases/events/KPIs/actions/fees/ICS export. The Litigation hub and Drafting workspace are a browser-first layout not constrained by the PyQt6 desktop UI (research in `Documentation/WEB_UX_RESEARCH.md`; skeleton test data must stay synthetic and no client secrets/DOB/paths are returned). Live portal fetches and TDS/TCS challan generation remain desktop-only. Web Mail Docs sending needs SMTP configured in the desktop app under Settings → Email Settings (scanning still works without it). Phase 4 adds per-profile dashboard layouts (`server/prefs.py`) and local plugins under `plugins/` loaded by `server/registry.py`.
- **Web plugin SDK convention (F-74 Phase 4)** — each folder under `plugins/` with `__init__.py` or `plugin.py` exposes `register(api)` and calls `api.add_nav(item)`, `api.add_widget(manifest)` and/or `api.add_router(router)`. Enabled plugin ids come from the vault setting `web_plugins` (list or comma-separated string, default off). Plugin routers are mounted with the session auth dependency; missing or broken plugins are logged and skipped. A widget/nav `dataEndpoint` returns `{markdown, items}` or `{value, hint}`, rendered generically by the frontend so no core frontend edit or rebuild is needed. `plugins/sample_notice/` is the example; keep sample/plugin content synthetic.

---

## AIS / TIS Download Flow

### Two phases

**Phase 1 — `run_request_ais()` in `downloader_ais_tis.py`**

- Opens the AIS portal, selects the FY, clicks "Request PDF"
- If AIS is ready instantly → downloads it, unlocks it
- Also downloads TIS immediately (TIS is always available at request time)
- Ends by calling `status_callback(combined_status_label(ais_outcome, tis_outcome))`
- Returns the `ais_outcome` dict with `ais_outcome["tis"] = tis_outcome`

**Phase 2 — `run_download_ais_tis()` in `downloader_ais_tis.py`**

- Used when Phase 1 queued AIS for generation ("Activity History" mode)
- Fetches AIS PDF from the Activity History section
- Ends by calling `status_callback(combined_status_label(ais_outcome, tis_outcome))`
- Returns `{"ais": ais_outcome, "tis": tis_outcome}`

### Outcome dict pattern

Every document result is a dict created by `_outcome()`:

```python
def _outcome(status, unlocked=None, reason=None, **extra):
    return {"status": status, "unlocked": unlocked, "reason": reason, **extra}
```

**Status values:** `"downloaded"`, `"requested"`, `"too_large"`, `"no_data"`, `"not_found"`, `"timeout"`, `"aborted"`, `"skipped"`, `"already_present"`, `"failed"`

**`unlocked` field:** `True` = PDF unlocked, `False` = unlock failed (wrong password), `None` = not attempted

### Status display

```python
def _doc_label(o, name):   # e.g. "AIS" or "TIS"
    # Returns e.g. "✅ AIS unlocked", "⚠️ TIS locked — wrong password", "⬜ AIS — no data for this FY"

def combined_status_label(ais_o, tis_o):
    # Returns e.g. "⚠️ AIS locked — wrong password | ✅ TIS unlocked"
```

### Critical detection order in AIS polling loop

When polling the modal for AIS status, check in this exact order:

1. `"don't have any|do not have any"` → `_outcome("no_data")` — MUST be first
2. `"too large|unable to generate as pdf"` → `_outcome("too_large")` — but NOT `"ais utility"` (that string is always present in modal)
3. `"reference id|activity history|submitted successfully"` → `_outcome("requested")`

---

## Status Callback Architecture

There are TWO distinct `set_status` functions in `app.py` — don't confuse them:

### Local `set_status(pan, text)` — inside the batch runner

```python
def set_status(pan, text):
    if self._progress_dialog:
        self._progress_dialog.set_status(pan, text)          # updates batch progress dialog
    terminal = ("✅", "❌", "🕐", "⏹", "⬜", "⚠")           # ⚠ is REQUIRED here
    if ay_label and any(text.startswith(p) for p in terminal):
        self.vault.record_download(pan, ay_label, text, path) # persists to vault
```

**Critical:** The `⚠` prefix MUST be in the terminal list. Without it, `"⚠️ AIS locked — wrong password | ⚠️ TIS locked — wrong password"` never gets saved to the vault, so the main grid keeps showing the old status from a previous run.

---

## PDF Unlock

**Password format (ITD convention):**

- AIS / TIS: `lowercase_pan + DDMMYYYY` e.g. `aabcp1234f01011990`
- Form 26AS: `DDMMYYYY` (DOB only, no PAN)

**9 candidates tried** (`pdf_unlocker.py`):
3 DOB formats × 3 PAN variants:

- DOB formats: `DDMMYYYY`, `DDMMYY`, `DD/MM/YYYY`
- PAN variants: lowercase PAN + DOB, DOB only, UPPERCASE PAN + DOB

---

## Vault

`vault.py` — AES-128 Fernet encryption, stored in `tax_vault.json`.

Key methods:

```python
vault.get_clients()                          # → list of {pan, name, password, dob, ...}
vault.save_client(pan, name, pwd, dob)       # add/update
vault.record_download(pan, ay, status, path) # persist download status
vault.get_download_history(ay_label)         # → {pan: {status, path, ts}}
```

Every `VaultManager` for the same vault file shares a re-entrant lock from
`core/vault_lock.py` (`vault_lock(path)`), so desktop edits, web API writes and
job status updates cannot interleave their read-modify-write cycles. New vault
write methods must stay under that lock.

---

## Versioning

**Single source of truth:** `version.py`

```python
__version__ = "1.6.3"   # ← only file to edit when bumping
```

To bump version:

```bash
bash scripts/bump.sh patch    # X.Y.Z → X.Y.(Z+1)
bash scripts/bump.sh minor    # X.Y.Z → X.(Y+1).0
bash scripts/bump.sh 1.7.0    # exact version
```

---

## Release Workflow

> **Trigger phrase:** When the user says something like "let's bump the version", "time to release", "bump to X.Y.Z", or "new release", follow this checklist in full. No steps are optional.

### Step 1 — Bump `version.py`

```bash
bash scripts/bump.sh X.Y.Z    # sets exact version, e.g. bash scripts/bump.sh 1.7.0
```

This is the single source of truth. Build scripts (`setup_and_build.ps1`, `release.sh`) pick it up automatically.

### Step 2 — Update `CHANGELOG.md` and `Documentation/CHANGELOG.md`

Prepend a new release block above the previous `[X.Y.Z]` entry in **both files**:

```markdown
## [X.Y.Z] — YYYY-MM-DD

### New Features
#### <Feature Name>
- **<Feature>** — <description>

### Improvements
- ...

### Bug Fixes
- ...

---
```

Ask the user what bullet points to include, or auto-generate based on the feature description they provide. Always include the consolidation/consolidated sheet note if the JSON-to-Excel converter was changed.

### Step 3 — Update `README.md` and `Documentation/README.md`

In **both files**:

- Version badge on line 3: `**vOLD**` → `**vNEW**`
- Section heading: `## What's New in OLD` → `## What's New in NEW`
- Replace the What's New body with a concise summary of the new release (matching CHANGELOG bullets, shorter form)

### Step 4 — Update `docs/index.html`

Two sub-tasks:

**A. Version bump** — replace ALL occurrences of the old version string and date:

```bash
sed -i 's/vOLD/vNEW/g; s/OLD.VERSION/NEW.VERSION/g; s/DD Mon YYYY/DD Mon YYYY/g' docs/index.html
```

Then verify with: `grep -n "OLD" docs/index.html`

Locations to check: release badge, all download hrefs (`.exe`, `.msi`, macOS `.zip`), `<h2>` in What's New, installer filename references in prose (upgrade notice, install instructions, SmartScreen walkthrough).

**B. What's New section** — replace the entire `<div class="change-list">` block inside `<section id="whats-new">` with new `<div class="change-item">` entries matching the new release features.

**C. New feature card (if applicable)** — if a new user-facing capability was added, add a `<div class="card">` to the Features section (`<div class="cards">`, ~line 968). Follow the existing card pattern:

```html
<div class="card">
  <span class="card-icon">EMOJI</span>
  <h3>Feature Name</h3>
  <p>One or two sentences describing the feature for a new visitor.</p>
</div>
```

### Step 5 — Update `pyproject.toml`

```
version = "OLD"  →  version = "NEW"
```

This file is not used in the active build pipeline but must stay consistent.

### Step 6 — Verify

```bash
# Should return zero matches (CHANGELOG historical entries and AGENT.md example are expected)
grep -r "OLD_VERSION" --include="*.py" --include="*.md" --include="*.html" --include="*.toml" .

# Confirm live version
python3 -c "from version import __version__; print(__version__)"
```

### Step 7 — Commit and push to main

Stage all changed files, commit with a descriptive message, and push directly to `main`:

```bash
git add <files>
git commit -m "feat: <description> + vX.Y.Z release"
git push origin main
```

### Step 8 — Build & Release

```bash
# Build Windows installers (run from PowerShell on Windows machine):
powershell -ExecutionPolicy Bypass -File "\\wsl.localhost\Ubuntu-24.04\home\deepak\projects\AayDocCapio\scripts\setup_and_build.ps1"
# Run the release script from WSL:
bash scripts/release.sh
```

### Files NOT touched during a version bump

- `scripts/bump.sh`, `scripts/release.sh`, `scripts/setup_and_build.ps1` — read `version.py` dynamically
- `scripts/installer.iss`, `scripts/installer.wxs` — version injected at build time via template variables
- `AGENT.md` example version strings — illustrative only, update manually only when keeping docs current

---

## Release Announcements

> **Trigger phrase:** When the user says something like "announce the release", "post about this release", "write WhatsApp/LinkedIn message", "flyer", "draft announcement", generate the prompts below and hand them to the user to run in ChatGPT or NanoBanana.

### Step 1 — Gather inputs from CHANGELOG.md

Read the latest `## [X.Y.Z]` block from `Documentation/CHANGELOG.md` and extract:

- Version number and date
- Feature names and one-line descriptions
- Audience impact (what CAs/tax professionals can now do)

### Step 2A — Generate text announcement prompt

Hand the user the following filled-in prompt to paste into ChatGPT / NanoBanana for **WhatsApp + LinkedIn text**:

---

**TEXT PROMPT TEMPLATE** (fill `[VERSION]`, `[DATE]`, and `[FEATURES]` before handing to the user):

```text
You are a product communications specialist writing for an Indian CA / tax professional audience.

Product: AayDocCapio — a Windows desktop app for Indian CAs that automates bulk download of Form 26AS, AIS, and TIS from the ITD e-Filing portal. All data stays local; nothing is uploaded anywhere.

New release: v[VERSION] — [DATE]

Key new features:
[FEATURES — paste bullet points from CHANGELOG verbatim]

Write TWO announcements:

---

1. WHATSAPP MESSAGE
- Audience: CA colleagues and clients in a WhatsApp group
- Tone: warm, conversational, professional — like a message from a trusted colleague
- Length: 5–8 lines max, no more
- Format: plain text, minimal formatting (a few line breaks, maybe 1–2 bold phrases using *asterisks*)
- Open with the biggest benefit, not the version number
- End with a soft call-to-action (e.g. "Let me know if you'd like to try it")
- Do NOT use hashtags
- Do NOT use emojis unless they add genuine clarity (1–2 max if used)

---

2. LINKEDIN POST
- Audience: Indian CAs, tax professionals, fintech followers on LinkedIn
- Tone: professional, proud, clear — founder sharing a milestone
- Length: 150–200 words
- Format: short punchy opening line (no "Excited to announce"), then 3–4 bullet points of key features, then a closing line
- Use line breaks generously for readability
- End with 4–6 relevant hashtags (#AayDocCapio #IncomeTax #CA #TaxTech #ITD or similar)
- Do NOT start with "I am excited" or "Thrilled to share"

---

Keep both grounded in concrete CA workflow benefits — what pain does this solve, what time does it save. Avoid marketing fluff.
```

---

### Step 2B — Generate flyer image prompt

Hand the user the following filled-in prompt to paste into **ChatGPT (DALL·E / GPT-4o image gen) or NanoBanana** for a shareable visual flyer:

---

**FLYER PROMPT TEMPLATE** (fill `[VERSION]`, `[DATE]`, `[HERO]`, `[SUBHERO]`, `[MOCKUP_DESCRIPTION]`, `[FLOW_ITEMS]`, and `[FEATURES]` before handing to the user):

```text
Create a professional product release announcement flyer as a portrait image (1080 × 1350 px), suitable for WhatsApp and LinkedIn.

─── BRAND & PALETTE ───
Product name: AayDocCapio (render as "AayDoc Capio™" — "AayDoc" in white, "Capio" in electric blue #2979FF)
Background: deep navy #0A1628, full bleed
Primary accent: electric blue #2979FF (headlines, highlights, arrows, links)
Body text: white #FFFFFF
Secondary text: light grey #B0BEC5
Typography: Inter or similar clean geometric sans-serif — NO script, NO decorative fonts

─── THREE-ZONE LAYOUT (top to bottom) ───

ZONE 1 — HEADLINE (top ~35% of image, left-aligned, 60px left/right padding)
- Hero headline: large, bold, white, ~72px, 2–3 lines
  [HERO — e.g. "Now Convert\nAIS JSON —\nto Excel"]
  (key word or phrase on its own line in electric blue #2979FF, bold)
- Blue underline accent bar (~60px wide, 3px tall) below the last hero line
- Sub-headline: white, ~24px, normal weight
  [SUBHERO — e.g. "Full capital gains workbook generated in one click"]
- Email provider / tool logos row (small icon + label pairs, ~28px tall, separated by bullet dots):
  [FLOW_ITEMS — e.g. icon labels like "TDS/TCS • Salary • SFT • Dividends • More"]

ZONE 2 — CENTRAL VISUAL MOCKUP (middle ~40% of image)
- A dark laptop (MacBook Pro style, no logo) shown at a slight upward angle, left-of-center
- The laptop screen shows a simplified UI mockup of [MOCKUP_DESCRIPTION]
  Use dark sidebar (#0F2040) with white menu labels; main panel lighter navy (#162033); blue active item highlight
- From the laptop screen, 3–4 glowing blue curved arrows radiate to the right toward output cards:
  [OUTPUT_CARDS — e.g. 3–4 rounded dark cards, each with an icon + short label like "STCG Sheet ✓", "Capital Market (All) ✓", "Audit Trail ✓", "ReadMe – Capital Gains ✓"]
  Each card has a small green checkmark badge (✓ in green circle) on its right edge
- Floating file icons mid-flight along the arrows: PDF icon, Excel (green X) icon

ZONE 3 — BRANDING FOOTER (bottom ~25%, slightly lighter navy #0D1E35, centered)
- Product wordmark large: "AayDoc" (white, bold, ~52px) + "Capio™" (electric blue, bold, ~52px)
- Thin blue divider line (~120px wide) below wordmark
- Tagline: "Tax Documents. [TAGLINE_HIGHLIGHT]" — highlighted word(s) in electric blue
  [TAGLINE — e.g. "Tax Documents. Converted to Insights."]

─── EXACT TEXT TO RENDER ───
(Render every word exactly as written — do not paraphrase or omit)

Hero line 1–3: [HERO]
Sub-headline: [SUBHERO]
Flow items row: [FLOW_ITEMS]
Output card labels: [OUTPUT_CARDS]
Footer tagline: [TAGLINE]
Bottom-right corner (tiny, grey): download.aaydoccapio.com

─── RENDERING RULES ───
- Laptop mockup must look realistic — dark aluminium chassis, thin bezel, keyboard visible
- Glowing blue arrows must look like animated data-flow lines (soft neon glow, not flat)
- Output cards: rounded corners (12px), dark fill (#0F2040), thin blue border (#2979FF 40% opacity)
- No drop shadows on text; subtle glow on arrows and card borders only
- No watermarks, no outer frames, no device brand logos
- Output: single flat flyer image, no mockup shell around it
```

---

### Step 3 — Save announcement assets (optional)

If the user asks to save the drafted messages or flyer prompts, save them as `Plans/announcement_vX.Y.Z.md` (untracked, in `.gitignore`'d `Plans/` folder).

---

## Dev Environment Setup

### Linux / macOS / WSL (run from source)

```bash
bash scripts/setup.sh        # creates .venv, installs deps, installs Playwright Chromium
source .venv/bin/activate
python app.py
```

### Windows (run from source)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
python app.py
```

---

## Runtime Dependencies

| Package | Purpose |
|---|---|
| `PyQt6>=6.11.0` | Desktop GUI framework |
| `playwright>=1.60.0` | Browser automation |
| `cryptography>=48.0.0` | AES-128 Fernet vault encryption |
| `pikepdf>=10.7.2` | PDF password removal |
| `openpyxl>=3.1.5` | Excel bulk-import / vault template generation |
| `xlsxwriter>=3.2.0` | 26AS converter — streaming writer for large files |
| `pillow>=12.2.0` | Custom checkbox image generation |

---

## Windows Build Prerequisites

| Tool | Purpose | How to get |
|---|---|---|
| Nuitka | Python → native exe | `pip install nuitka ordered-set zstandard` |
| Inno Setup 6+ | `.exe` installer | jrsoftware.org/isdl.php |
| .NET 8 SDK | Required by WiX | dotnet.microsoft.com/download |
| WiX Toolset v4+ | `.msi` installer | `dotnet tool install --global wix` |
| WixToolset.UI.wixext | Wizard UI | `wix extension add WixToolset.UI.wixext --global` |

---

## Coding Conventions

### Theme-aware colors

Always use `ThemeColors` fields — never hardcode hex colors:

```python
from themes import _t
_bt = _t()
item.setForeground(QColor(_bt.text_primary))
item.setBackground(QColor(_bt.bg_table))
```

### Selection state

`self.selected_ids` (a `set`) is always the authoritative selection state. Never modify it during row filtering — only hide rows.

### Thread safety

Download workers run in a `QThread`. Update UI only via Qt signals — never call widget methods from a worker thread directly.

The web job worker is a separate thread in `core/jobs.py` running jobs on the server runtime's asyncio loop (`server/runtime.py`); it must never touch Qt widgets. Shared vault writes are serialised by `core/vault_lock.py`, and browser automation from both desktop and web must hold `AUTOMATION_GATE` and run through `core/batch_runner.run_batch`.

### Web backend and frontend (F-74)

- Shared job/domain code belongs in `core/` and must stay Qt-free (no PyQt imports) so it can be tested without a display. `server/` code runs on a background thread and must not create or touch Qt widgets.
- Every `/api/*` route except the public auth/health routes requires a session dependency. Client API responses must use the public field allowlist plus the booleans `has_it_credential`, `has_birth_date`, `has_gst_credential` and `has_tds_credential`; never return passwords, GST/TDS passwords, DOB, encrypted fields or the access token. Blank/omitted secrets on update keep the stored value.
- Job rows, job logs and SSE events must not contain credentials, full PANs or local file paths. Log lines pass through `_safe_log_line` in `server/job_runner.py` (masks PANs, redacts `password`/`dob`/`token`/`secret` values). Validate every job request server-side (existing clients, enabled years, registered document types) and keep the output directory fixed server-side. Credentials are resolved from the vault only inside the running job.
- `GET /api/clients/export` intentionally returns plain-text passwords like the desktop export; document that warning wherever export is exposed. Import accepts `.xlsx` or `.csv` with the template columns.
- Tests in `tests/web/` use synthetic placeholders only and must send `X-Requested-With: AayDocCapioWeb` on mutating requests. Run `.venv\Scripts\python -m pytest tests/web -q` (or `.venv/bin/python`).
- Frontend changes: run `cd web && npm run typecheck && npm run test && npm run build` and commit the updated `web/dist`. Node 20+ is required for contributors (CI uses Node 22). Any new dependency must be AGPL-compatible (`scripts/check_licenses.py`). Project design/UX skills are installed under `.agents/skills/` (auto-discovered by OpenCode) — use the `skill` tool with `impeccable`, `frontend-design`, `ui-ux-pro-max` or the curated `designer-skills` subset (layout, typography, colour, forms, states, accessibility and visual critique) when designing or reviewing frontend work; `skills-lock.json` records the sources.
- **Documents/files security (F-74 Phase 2)** — `core/files.py` is the only place that resolves downloaded file paths. Resolve against the configured server download root and the client's own vault-identity folders; reject `..`, absolute/drive paths, NUL bytes, symlinks and Windows junctions/reparse points (`_is_link_like` checks `is_symlink`, `is_junction`, `os.path.isjunction` and `FILE_ATTRIBUTE_REPARSE_POINT`). Do not replace this with a plain `Path.resolve()` containment check alone, because on Windows a junction resolves to its target and can escape the intended folder. Zip downloads use a temporary file cleaned up after the response. Conversion reads the client's PAN/DOB from the vault server-side and never returns secrets or DOB. Keep `POST /api/files/convert` behind the CSRF header.
- **Workspace security (F-74 Phase 3)** — all Phase 3 and UX-refresh endpoints require a session and all mutating workspace calls (`POST/PUT/DELETE /api/litigation/*`, `/api/litigation/events/ignore`, `/api/litigation/cases/*`, `/api/litigation/calendar` actions, `/api/income-tax/proceedings/case`, `/api/gst/proceedings/action`, `/api/drafting/*`, `/api/mail/scan`, `/api/mail/send`) need the CSRF header. `proceedings.py` file downloads validate relative paths, reject NUL/absolute/drive/`.`/`..`/`:` parts, symlinks and Windows junctions, check containment and serve only case-whitelisted files. `drafting.py` stores plain Markdown/JSON in vault setting `web_drafting` (500k chars, 200 drafts, 20 snapshots per draft) and merges case/matter fields server-side without returning secrets or DOB. `litigation.py` ICS export masks client names unless `include_client=1`. `computation.py` returns no absolute paths, filenames, DOB or passwords, and downloads clean up their temp folder. `/api/mail/options` must never return SMTP host/user/password or other email settings; `/api/mail/scan` exposes attachment names and sizes only (no server paths), and `/api/mail/send` requires SMTP configured in the desktop app and re-scans attachments server-side. Challan downloads (`/api/income-tax/challans/download`, `/api/tds/challans/download`) accept only a validated relative path under the download root and a file currently in `automation.challan_index.scan_saved_challans` for that document type; `GET /api/gst/file` resolves only inside the selected client's folder and rejects traversal, absolute/drive paths, NUL bytes, symlinks and Windows junctions/reparse points. GST reconciliation builds its workbook in a temporary folder because `core.gst_reports.workbook.save_report_workbook` writes under a client directory, then cleans up the temp folder after the response. `GET /api/activity` masks PANs (first three characters plus `XXXXXXX`) and replaces `password`/`token` values with `[hidden]`. Default page validation in `server/prefs.py` accepts only the built-in page paths.
- **Dashboard layout and plugins (F-74 Phase 4)** — dashboard layout is stored per profile in `web_preferences.json` via `PUT /api/preferences` and validated/clamped in `server/prefs.py` (width 1–3, height 1–4, order 0–9999, at most 60 unique widget ids). It is a preference, not an auth boundary. Plugins are trusted local code: only load ids listed in `web_plugins`, catch and log failures, and mount plugin routers with the session auth dependency. Do not hardcode plugin widgets in core frontend files; use the generic `dataEndpoint` renderer. Sample plugin content must stay synthetic.

---

## Common Pitfalls

| Pitfall | Fix |
|---|---|
| AIS/TIS downloads silently fail | Must use `channel="chrome"` (real Chrome), not bundled Chromium |
| `expect_download` never fires | Call it on `Page`, not `BrowserContext` |
| Portal never reaches `networkidle` | Use `wait_until="domcontentloaded"` + `asyncio.sleep(3)` |
| AIS "no data" misclassified as "queued" | Check `"don't have any"` BEFORE `"activity history"` in the polling loop |
| AIS always flagged "too large" | Don't include `"ais utility"` in the too-large regex — it's always present in the modal |
| `⚠️` statuses not shown in main grid | `"⚠"` must be in terminal prefixes in local `set_status` |
| PDF unlock fails | Verify DOB in vault matches PAN card exactly (DD-MM-YYYY format) |
| Web Documents exposes or follows a linked folder/file | Reject symlinks and Windows junctions/reparse points via `core/files.py` `_is_link_like`; never rely only on resolved-path checks |
| Web plugin fails to load or is ignored | Check `plugins/<id>/__init__.py` exists, `register(api)` is defined, the id is in the `web_plugins` vault setting, and the web server was restarted |
| Web dashboard layout not saved | A profile display name must be set first; layout is saved per profile in `web_preferences.json` with server-side clamping |
| Web Mail Docs says email is not set up yet | Configure SMTP in the desktop app under Settings → Email Settings; scanning still works without SMTP |
| Web GST reconciliation download fails with 400 | Download the required GST returns for that client, year and GSTIN first; the workbook is built from stored returns only |
| Web challan or GST file download returns 400/404 | Paths must be relative, contain no `..`, absolute/drive parts or links/junctions; challans must also be recognised by the challan index and GST files must be inside the client's folder |

---

## Session Memory & Lessons Learned

### Capital Market Consolidated Sheet

- **Blueprint Structure:** The revised `⭐ Capital Market (All)` sheet contains exactly 30 columns (shifted left to start at Column A, removing the blueprint's margin space column A). The freeze pane is set to lock headers (top 2 rows) and the first 11 columns (up to `Security Class` Column K).

- **Cell-by-Cell Linkage:** Raw data columns are linked directly to individual SFT sheets using Excel formulas (e.g. `='SFT-17-LES(M) (Eq Sale)'!B12`). Column mapping is dynamically resolved for depository (SFT-17), RTA (SFT-18), and off-market (SFT-17-LES(OC)) sheets.
- **Grandfathering & Gain Formulas (Excel-driven):**
  - `Assets Eligible for GrandFathering` (Col U): `=IF(AND(ISNUMBER(SEARCH("Long", L{xr})), OR(K{xr}="Listed Equity Share", K{xr}="Unit of Equity Oriented Mutual Fund", K{xr}="Unit of Business Trust", AND(K{xr}="Other Units", S{xr}>0))), "Yes - Eligible", IF(ISNUMBER(SEARCH("Short", L{xr})), "No - Short term Asset", "No - Ineligible Asset"))`
  - `Effective FMV` (Col V): `=IF(U{xr}="Yes - Eligible", T{xr}, 0)`
  - `Adj. FMV` (Col W): `=MIN(O{xr}, V{xr})`
  - `Adj. Cost of Acquisition` (Col X): `=MAX(Q{xr}, W{xr})`
  - `Capital Gain (w/o Indexation)` (Col Y): `=O{xr}-X{xr}`
  - `Capital Gain (w/ Indexation)` (Col Z): `=O{xr}-R{xr}`
  - `STCG` (Col AA): `=IF(ISNUMBER(SEARCH("Short", L{xr})), Y{xr}, 0)`
  - `LTCG w/o Indexation` (Col AB): `=IF(ISNUMBER(SEARCH("Long", L{xr})), Y{xr}, 0)`
  - `LTCG with Indexation` (Col AC): `=IF(ISNUMBER(SEARCH("Long", L{xr})), Z{xr}, 0)`
- **Defined Names:** Register workbook-scoped defined names pointing to entire columns for formula validation: `CostWoIndex` ($Q:$Q), `CostWIndex` ($R:$R), `EligibleAssetForGF` ($U:$U), `AdjustedFMV` ($W:$W), `AdjustedCostWoIndex` ($X:$X), `CapitalGainWoIndex` ($Y:$Y), `CapitalGainWIndex` ($Z:$Z), `STCG` ($AA:$AA), `LTCGWoIndex` ($AB:$AB), and `LTCGWIndex` ($AC:$AC).
- **Gains Visual Treatment:** Long-term gain rows are highlighted using a soft blue background (`#f0f4ff` for standard cells, `#e6f2ff` for formulas) to distinguish them from short-term transactions.
- **Subtotal & Grand Total Formulas:** SFT group subtotal rows use standard `=SUM` formulas. The Grand Total row directly sums these subtotal cells rather than summing ranges to avoid double-counting.
- **Plain-English Explanation Sheet ("ReadMe - Capital Gains"):** A guide sheet in the grey general theme (`#808080`) containing columns: `Column`, `Field Name`, `Plain English Explanation`, and `Tax Reference`. Explains all grandfathering/indexation columns in non-formula language for client transparency. Explicitly documents the post-23-Jul-2024 budget rule (abolition of indexation and flat 12.5% LTCG rate). Includes a prominent legal disclaimer block styled in soft red (`#F2DCDB`) stating that the calculations are informational, provided on a best-efforts basis, and do not constitute professional tax advice.

---

## Key Pending Updates & Open Issues

Refer to `Documentation/ISSUES_BACKLOG.md` for the canonical tracker. Key active priorities:

- **B-02 & B-06 (PDF/TXT ZIP Unlock):** Expand DOB formats used for password attempts when unlocking files.
- **F-10 (Large 26AS Direct Downloads):** Implement automated logins to `tdscpc.gov.in` to poll on-demand 26AS requests.
