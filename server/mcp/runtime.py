# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lifecycle control for the local MCP server (F-75).

``McpServerController`` starts and stops the Streamable HTTP endpoint inside a
background event loop, mirrors the web server controller lifecycle, and is
used by both the desktop Settings page and the standalone CLI.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import errno
import json
import os
import socket
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

import uvicorn

from server.runtime import BackendRuntime, _QuietServer

from .context import (
    DEFAULT_MCP_PORT,
    MCP_CREDENTIALS_KEY,
    MCP_ENABLED_KEY,
    MCP_FULL_DATA_KEY,
    MCP_PORT_KEY,
    MCP_WRITE_KEY,
    McpContext,
    read_mcp_settings,
)
from .http import (
    MCP_PATH,
    create_mcp_http_app,
    ensure_mcp_token,
    get_mcp_token,
    rotate_mcp_token,
)

MCP_HOST = "127.0.0.1"
TOKEN_PLACEHOLDER = "<your MCP access token>"
#: Placeholder used in the stdio snippet; the real vault path is never printed.
VAULT_PLACEHOLDER = "<path to tax_vault.json>"
DEFAULT_SERVER_NAME = "aaydoc-capio"


@dataclass
class McpServerState:
    enabled: bool = False
    running: bool = False
    host: str = ""
    port: int = 0
    url: str = ""
    connected_clients: int = 0
    write_enabled: bool = False
    full_data_enabled: bool = False
    credentials_enabled: bool = False
    error: str = ""


def build_url(port: int, host: str = MCP_HOST) -> str:
    return f"http://{host or MCP_HOST}:{int(port or DEFAULT_MCP_PORT)}{MCP_PATH}"


def client_config(
    port: int = DEFAULT_MCP_PORT,
    *,
    transport: str = "http",
    name: str = DEFAULT_SERVER_NAME,
    full_data: bool = False,
    credentials: bool = False,
) -> dict[str, Any]:
    """Return a copyable MCP client configuration.

    The snippet never contains the real access token or a real local path;
    the user pastes the token from Settings in place of the placeholder. For
    stdio, ``full_data`` adds ``--full-data`` and ``credentials`` adds
    ``--allow-credentials`` to the client arguments.
    """
    if str(transport).lower() == "stdio":
        args = [
            "-m",
            "server.mcp",
            "--transport",
            "stdio",
            "--vault",
            VAULT_PLACEHOLDER,
        ]
        if full_data:
            args.append("--full-data")
        if credentials:
            args.append("--allow-credentials")
        config = {
            "mcpServers": {
                name: {
                    "command": "python",
                    "args": args,
                }
            }
        }
        return {
            "transport": "stdio",
            "server_name": name,
            "config": config,
            "snippet": json.dumps(config, indent=2),
            "token_placeholder": "",
        }

    url = build_url(port)
    config = {
        "mcpServers": {
            name: {
                "type": "http",
                "url": url,
                "headers": {"Authorization": f"Bearer {TOKEN_PLACEHOLDER}"},
            }
        }
    }
    return {
        "transport": "http",
        "server_name": name,
        "host": MCP_HOST,
        "port": int(port or DEFAULT_MCP_PORT),
        "url": url,
        "token_placeholder": TOKEN_PLACEHOLDER,
        "config": config,
        "snippet": json.dumps(config, indent=2),
    }


class McpServerController:
    """Starts, stops and reports the in-process MCP HTTP server."""

    def __init__(
        self,
        vault,
        *,
        runtime: BackendRuntime | None = None,
        log: Callable[[str], None] | None = None,
        version: str = "",
        jobs=None,
        audit=None,
        settings_override: dict | None = None,
    ):
        self.vault = vault
        self._owns_runtime = runtime is None
        self.runtime = runtime or BackendRuntime(name="aaydoc-mcp-runtime")
        self.log = log
        self.version = str(version or "")
        self.jobs = jobs
        self.audit = audit
        self.settings_override = dict(settings_override or {})
        self._lock = threading.RLock()
        self._server: _QuietServer | None = None
        self._serve_future: concurrent.futures.Future | None = None
        self._sock: socket.socket | None = None
        self._ctx: McpContext | None = None
        self._app = None
        self._state = McpServerState()

    # -- helpers ---------------------------------------------------------------

    def _emit(self, message: str) -> None:
        if self.log:
            try:
                self.log(message)
            except Exception:
                pass

    @property
    def state(self) -> McpServerState:
        with self._lock:
            state = self._state
            running = bool(state.running and self._server is not None and self._app is not None)
            connected = 0
            write_enabled = bool(state.write_enabled)
            full_data_enabled = bool(state.full_data_enabled)
            credentials_enabled = bool(state.credentials_enabled)
            if running:
                try:
                    connected = int(self._app.connected_count())
                except Exception:
                    connected = 0
                if self._ctx is not None:
                    try:
                        write_enabled = bool(self._ctx.write_enabled)
                        full_data_enabled = bool(self._ctx.full_data_enabled)
                        credentials_enabled = bool(
                            self._ctx.credentials_enabled)
                    except Exception:
                        pass
            return McpServerState(
                enabled=bool(state.enabled),
                running=running,
                host=state.host,
                port=state.port,
                url=state.url,
                connected_clients=connected,
                write_enabled=write_enabled,
                full_data_enabled=full_data_enabled,
                credentials_enabled=credentials_enabled,
                error=state.error,
            )

    def _stop_server_locked(self) -> None:
        server = self._server
        future = self._serve_future
        sock = self._sock
        ctx = self._ctx
        self._server = None
        self._serve_future = None
        self._sock = None
        self._ctx = None
        self._app = None
        if server is not None:
            server.should_exit = True
        if future is not None:
            try:
                future.result(timeout=5)
            except concurrent.futures.TimeoutError:
                try:
                    future.cancel()
                except Exception:
                    pass
            except Exception:
                pass
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if ctx is not None:
            try:
                ctx.close()
            except Exception:
                pass

    def _stop_owned_runtime_locked(self) -> None:
        if self._owns_runtime and self.runtime is not None:
            try:
                self.runtime.stop()
            except Exception:
                pass

    def _write_override(self) -> bool | None:
        if "write_enabled" in self.settings_override:
            return bool(self.settings_override["write_enabled"])
        return None

    def _full_data_override(self) -> bool | None:
        if "full_data" in self.settings_override:
            return bool(self.settings_override["full_data"])
        return None

    def _credentials_override(self) -> bool | None:
        if "credentials" in self.settings_override:
            return bool(self.settings_override["credentials"])
        return None

    # -- lifecycle -------------------------------------------------------------

    def start(self) -> McpServerState:
        with self._lock:
            self._stop_server_locked()
            state = McpServerState()

            try:
                settings = read_mcp_settings(self.vault, self.settings_override)
            except ValueError as exc:
                state.enabled = True
                state.error = str(exc)
                self._state = state
                self._emit(f"[MCP] Could not start the MCP server: {exc}")
                return self.state

            state.enabled = bool(settings["enabled"])
            state.write_enabled = bool(settings["write_enabled"])
            state.full_data_enabled = bool(settings["full_data"])
            state.credentials_enabled = bool(settings["credentials"])
            if not settings["enabled"]:
                state.enabled = False
                state.port = int(settings["port"])
                self._state = state
                self._emit("[MCP] MCP server is disabled in Settings.")
                return self.state

            port = int(settings["port"])
            state.host = MCP_HOST
            state.port = port
            state.url = build_url(port)

            sock: socket.socket | None = None
            ctx: McpContext | None = None
            app = None
            try:
                ensure_mcp_token(self.vault)

                try:
                    self.runtime.start()
                except Exception as exc:
                    state.error = "The background service could not start."
                    self._state = state
                    self._emit(f"[MCP] Could not start: {exc}")
                    return self.state

                ctx = McpContext(
                    vault=self.vault,
                    version=self.version,
                    log=self.log,
                    transport="http",
                    audit=self.audit,
                    jobs=self.jobs,
                    write_override=self._write_override(),
                    full_data_override=self._full_data_override(),
                    credentials_override=self._credentials_override(),
                    client_label="mcp-http",
                )
                app = create_mcp_http_app(
                    ctx,
                    get_mcp_token(self.vault),
                    port=port,
                    audit=ctx.audit,
                )

                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                if os.name != "nt":
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((MCP_HOST, port))
                sock.listen(2048)
                sock.setblocking(False)

                config = uvicorn.Config(
                    app,
                    host=MCP_HOST,
                    port=port,
                    log_config=None,
                    access_log=False,
                    server_header=False,
                    proxy_headers=False,
                    lifespan="on",
                )
                server = _QuietServer(config)
                loop = self.runtime.loop
                if loop is None:
                    raise RuntimeError("The background service is not running.")
                future = asyncio.run_coroutine_threadsafe(
                    server.serve(sockets=[sock]), loop
                )

                deadline = time.monotonic() + 5.0
                while not server.started and time.monotonic() < deadline:
                    if future.done():
                        break
                    time.sleep(0.02)

                if not server.started:
                    detail = ""
                    if future.done():
                        try:
                            future.result(timeout=0.1)
                        except Exception as exc:
                            detail = str(exc)
                    server.should_exit = True
                    try:
                        sock.close()
                    except OSError:
                        pass
                    if ctx is not None:
                        try:
                            ctx.close()
                        except Exception:
                            pass
                    state.error = "The MCP server did not start in time."
                    if detail:
                        state.error = f"{state.error} {detail}".strip()
                    self._state = state
                    self._emit(f"[MCP] Could not start the MCP server: {state.error}")
                    return self.state

                state.running = True
                self._server = server
                self._serve_future = future
                self._sock = sock
                self._ctx = ctx
                self._app = app
                self._state = state
                self._log_started(state)

                def _watch(fut: concurrent.futures.Future) -> None:
                    try:
                        fut.result()
                    except Exception:
                        pass

                future.add_done_callback(_watch)
                return self.state
            except OSError as exc:
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
                if ctx is not None:
                    try:
                        ctx.close()
                    except Exception:
                        pass
                if exc.errno in (errno.EADDRINUSE, 10048):
                    state.error = (
                        f"Port {port} is already in use. Choose another port "
                        "in Settings > MCP Server."
                    )
                else:
                    state.error = f"Could not listen on {MCP_HOST}:{port}: {exc}"
                self._state = state
                self._emit(f"[MCP] {state.error}")
                return self.state
            except Exception as exc:  # noqa: BLE001 - status carries the message
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
                if ctx is not None:
                    try:
                        ctx.close()
                    except Exception:
                        pass
                state.error = f"The MCP server could not start: {exc}"
                self._state = state
                self._emit(f"[MCP] {state.error}")
                return self.state

    def _log_started(self, state: McpServerState) -> None:
        self._emit(f"[MCP] Server running at {state.url}")
        self._emit(
            "[MCP] Bound to this device only (127.0.0.1); other devices cannot connect."
        )
        if state.write_enabled:
            self._emit(
                "[MCP] Write actions are enabled. Every write and destructive call "
                "still needs confirm: true."
            )
        else:
            self._emit(
                "[MCP] Read-only mode. Turn on write actions in Settings > MCP Server "
                "to allow changes."
            )
        if state.full_data_enabled:
            self._emit(
                "[MCP] WARNING: trusted-agent full data access is enabled. Tool "
                "results are returned without PII sanitization; the audit log "
                "stays redacted."
            )
        else:
            self._emit(
                "[MCP] Data sanitization is on. Enable 'Trusted agent full data "
                "access' in Settings > MCP Server or start with --full-data to "
                "return raw data."
            )
        if state.credentials_enabled:
            self._emit(
                "[MCP] WARNING: credential access is enabled. Connected agents "
                "can read and update stored portal passwords through the "
                "credentials_* tools; the audit log stays redacted."
            )
        else:
            self._emit(
                "[MCP] Credential access is off. Enable 'Allow credential tools' "
                "in Settings > MCP Server or start with --allow-credentials to "
                "let agents read or update portal passwords."
            )
        self._emit(
            "[MCP] Access token is required. Copy the connection details from "
            "Settings > MCP Server, or run python -m server.mcp --show-token."
        )

    def stop(self) -> McpServerState:
        with self._lock:
            self._stop_server_locked()
            self._stop_owned_runtime_locked()
            self._state = McpServerState(enabled=self._state.enabled)
            return self.state

    def restart(self) -> McpServerState:
        """Stop and start the server in-process so saved MCP settings apply."""
        with self._lock:
            self._stop_server_locked()
            self._state = McpServerState(enabled=self._state.enabled)
        return self.start()

    def shutdown(self) -> None:
        with self._lock:
            self._stop_server_locked()
            self._stop_owned_runtime_locked()
            self._state = McpServerState()

    # -- settings helpers ------------------------------------------------------

    def connection_info(self) -> dict[str, Any]:
        state = self.state
        port = state.port or self._configured_port()
        info = client_config(
            port,
            full_data=state.full_data_enabled,
            credentials=state.credentials_enabled,
        )
        info.update({
            "running": state.running,
            "enabled": state.enabled,
            "url": state.url or info.get("url", ""),
            "connected_clients": state.connected_clients,
            "write_enabled": state.write_enabled,
            "full_data_enabled": state.full_data_enabled,
            "credentials_enabled": state.credentials_enabled,
            "error": state.error,
        })
        return info

    def _configured_port(self) -> int:
        try:
            return int(read_mcp_settings(self.vault, self.settings_override)["port"])
        except Exception:
            return DEFAULT_MCP_PORT


__all__ = [
    "DEFAULT_MCP_PORT",
    "McpServerController",
    "McpServerState",
    "MCP_CREDENTIALS_KEY",
    "MCP_ENABLED_KEY",
    "MCP_FULL_DATA_KEY",
    "MCP_PORT_KEY",
    "MCP_WRITE_KEY",
    "TOKEN_PLACEHOLDER",
    "build_url",
    "client_config",
    "ensure_mcp_token",
    "get_mcp_token",
    "rotate_mcp_token",
]
