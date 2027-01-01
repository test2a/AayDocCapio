# Web Interface (Local LAN)

AayDocCapio can serve a browser interface from the running desktop app so staff
can use it from another computer, tablet or phone on the same local network.
The PyQt6 desktop app stays installed and keeps working normally.

Phase 0 provides the server, access gate, dashboard shell, theme/profile
settings and registry stub. Clients, live downloads and document files follow
in Phases 1–4 (see the plan referenced in the ADR).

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
- Passwords, GST/TDS passwords, dates of birth and encrypted fields are never
  returned by the web API. The browser receives only the data each screen
  needs.
- The interface uses plain HTTP on the local network. Do not expose the port to
  the public internet; a token can be observed on an untrusted network.
- Web preference profiles (display name, theme, default page) are saved in
  `web_preferences.json` in the app data folder. A display name is a preference
  label, not a security account.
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

## Browser API (Phase 0)

All responses are JSON except the static frontend. Mutating requests must send
`X-Requested-With: AayDocCapioWeb`.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/health` | public | Status, version, build state, access mode |
| GET | `/api/auth/session` | public | Current session and profile |
| POST | `/api/auth/login` | public | Exchange access token for session cookie |
| POST | `/api/auth/logout` | any | End the current session |
| GET | `/api/me` | session | Current mode and profile |
| POST | `/api/profile` | session | Create/rename the display-name profile |
| GET | `/api/nav` | session | Navigation items for the shell |
| GET | `/api/registry` | session | Dashboard widget manifests |
| GET | `/api/overview` | session | KPI counts, version, reachable URLs |
| GET/PUT | `/api/preferences` | session | Theme, default page, profile |
| GET | `/api/branding` | session | App/firm display names |

The server never exposes OpenAPI docs. Host and Origin checks reject requests
for unknown host names and cross-site origins. Unknown `/api/*` paths return a
JSON 404 rather than the single-page app.

## Frontend development

End users do not need Node; built assets live in `web/dist` and are committed.
Contributors need Node 22+ and npm.

```bash
# 1. Run the desktop app (starts the API on 127.0.0.1:8765 or the LAN IP)
python app.py

# 2. In another terminal, start the Vite dev server (proxies /api to 127.0.0.1:8765)
cd web
npm install
npm run dev

# Checks and production build
npm run typecheck
npm run test
npm run build
```

Commit the updated `web/dist` with frontend changes. CI rebuilds it and fails
if the committed output is stale.

## Testing

```bash
python -m pytest tests/web -q
python -m pytest test_no_real_identifiers.py test_theme_contrast.py -q
python scripts/check_licenses.py
```

All tests use synthetic placeholders such as `Sample Client`, `AABCP1234F` and
`testpass`. Never add real client data to fixtures, docs or screenshots.

## Packaging

Windows Nuitka builds include `web/dist` and the `server` package plus the
Uvicorn/FastAPI/Starlette modules; macOS PyInstaller builds add `web/dist` and
collect the server/Uvicorn submodules. Briefcase metadata lists `server` and
`web/dist`. Update the build scripts if a new runtime data folder is added.

## Troubleshooting

| Symptom | What to check |
|---|---|
| "Port 8765 is already in use" | Choose another port in Settings and apply. |
| Page shows "web interface files are not built yet" | Run `cd web && npm install && npm run build`, then restart AayDocCapio (not needed in packaged builds). |
| Other devices cannot connect | Confirm bind mode is Local network (LAN), use the LAN URL (not 127.0.0.1), and allow the port through the firewall. |
| Login says "Incorrect access token" | Copy the current token from desktop Settings; regenerate it if it was replaced. |
| "Too many tries" | Wait for the lockout to finish (it grows after repeated failures), then try again. |
| LAN URL missing or wrong after switching networks | Reopen Settings and click Apply & Restart; if no LAN address exists the app falls back to 127.0.0.1. |
| Want no network listener at all | Turn off Enable web interface or choose This device only. |
