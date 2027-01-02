# ADR - Local MCP server for AayDocCapio (F-75, 2027-01-02)

## Context

Users and local AI tools needed controlled access to AayDocCapio's saved data and
download workflows without automating the PyQt window. The MCP server must be off
by default, local-only, read-first, audited and usable from both the desktop app
and a standalone command line. The client can disconnect mid-job, and clients
such as Claude Desktop, Cursor and VS Code support different transports.

## Decision

1. **Two transports, one server.** Desktop Settings starts an in-process
   Streamable HTTP server on `127.0.0.1:8766/mcp` (separate from the web port
   8765). `python -m server.mcp` runs stdio by default and also accepts
   `--transport http`. The MCP layer is Qt-free and reuses the shared vault,
   job queue, automation gate and services.
2. **Three permission tiers with two locks.** Tools are `read`, `write` or
   `destructive`. Read tools are always available. Write and destructive tools
   need the vault setting `mcp_write_enabled` to be true **and**
   `"confirm": true` on the call. The write-mode toggle is checked before schema
   validation and confirmation. Write mode is off by default and cannot be
   changed through MCP.
3. **Loopback plus bearer token.** HTTP binds `127.0.0.1` only, requires
   `Authorization: Bearer <token>` on `/mcp`, and applies DNS-rebinding Host and
   Origin checks (`421` / `403`). The token is generated on first use, stored
   encrypted as `mcp_access_token_enc`, rotated from Settings or the CLI, and
   never returned by the web API, logs or audit log. Stdio trusts its local
   parent process.
4. **Redaction at the boundary, with an explicit opt-in.** By default every
   tool result is redacted recursively before it is returned or audited:
   secrets, DOB, tokens, cookies, portal raw payloads, PAN/TAN/GSTIN, emails,
   e-Proceedings links/passwords/recordings, download URLs and local absolute
   paths are masked or removed. Files are described by relative path and
   metadata only. For trusted local agents only, the default-off vault setting
   `mcp_allow_full_data` (desktop/web Settings -> **Trusted agent full data
   access**) or the CLI flag `--full-data` turns off result redaction so raw PII,
   credentials, absolute paths and portal details can be returned. The mode is
   evaluated live per call, never changes write permissions, and the audit log,
   `audit_list` and logged arguments always stay redacted.
   **Credential-tool exception (F-76, #76):** the default rule that MCP results
   never return stored passwords has one deliberate, narrow opt-in. A separate
   default-off setting, `mcp_allow_credentials` (desktop/web Settings ->
   **Allow credential tools**), or the CLI flag `--allow-credentials`, enables
   three dedicated tools: `credentials_get`, `credentials_wrong_list` and
   `credentials_upsert`. Only those tools may return stored password fields,
   and only while the setting is on; every other tool remains sanitized under
   the normal rules. `credentials_upsert` still requires write mode and
   `confirm: true`. The exception is independent of `mcp_allow_full_data`, keeps
   the loopback/token rules unchanged, and is audited with the tool name, client
   id(s) and timestamp — never passwords. Tool errors and audit entries stay
   redacted even while credential tools are enabled. This surfaces the existing
   wait for a human to fix wrong portal passwords as an explicit AI-agent
   workflow for fixing rejected logins and onboarding clients.
5. **Append-only audit.** Tool calls, resource reads and failed HTTP
   authentication append JSON lines to `mcp_audit.jsonl` beside the vault with
   redacted arguments, outcome, error code, duration and transport. It rotates
   at 2 MiB.
6. **Jobs through the shared queue.** `jobs_start`, `jobs_get` and `jobs_stop`
   use the shared job queue and automation gate, so MCP, desktop and web jobs
   never run a browser batch at the same time. Disabling the server or a client
   disconnecting does not affect the desktop or web app.

## Rejected alternatives

- **LAN or hosted MCP** - exposes client data to other devices and is out of
  scope.
- **No token on HTTP** - any local process could call tools; bearer auth and
  Host/Origin checks are cheap and block accidental or cross-site access.
- **Allowing writes with only `confirm: true`** - a prompt-injected client could
  pass the flag; a separate Settings toggle keeps writes off unless the user
  turns them on.
- **Raw Playwright or filesystem tools, and default credential access** - raw
  browser/filesystem control is not exposed, and stored passwords stay hidden
  by default; tools return safe projections and use existing service functions
  only. Credential reads/writes exist only behind the separate, explicit
  `credentials_*` opt-in rather than being mixed into normal tools.
- **Reusing full-data access or normal tools for credentials** - would widen a
  broad PII exemption or expose passwords through unrelated responses; a narrow
  tool set with its own setting and audit fields keeps the exception
  reviewable and easy to switch off.
- **Returning raw tool data and redacting in the UI** - too easy to leak in
  logs, audit or alternate clients; redaction happens once in the server unless
  the user explicitly enables full data access for trusted agents.
- **Making full data access the default or enabling it through a normal tool
  call** - the default must stay sanitized; full access requires a separate
  setting or CLI flag the user turns on locally, and the audit remains redacted.

## Implications

- Search/download features available only in the desktop app remain desktop
  actions; MCP exposes the shared saved-data and job workflows.
- Rotating the access token requires updating client configs.
- The audit log is local and append-only; it is as sensitive as the vault
  metadata folder.
- Enabling **Allow credential tools** lets a connected local AI agent read and
  update stored portal passwords; turn it off immediately when the task is done.
  Normal tools stay sanitized and the audit log remains redacted throughout.
- Builds must bundle `server.mcp`, `mcp==1.30.0` and its SSE/Starlette/Uvicorn
  dependencies; see `Documentation/MCP_SERVER.md`.
