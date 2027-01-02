# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run the AayDocCapio local MCP server without the desktop app (F-75).

Usage:
    python -m server.mcp                       # stdio transport (default)
    python -m server.mcp --transport http      # Streamable HTTP on 127.0.0.1
    python -m server.mcp --full-data           # raw data for trusted agents
    python -m server.mcp --allow-credentials   # opt in to credential tools (F-76)
    python -m server.mcp --print-config
    python -m server.mcp --show-token
    python -m server.mcp --rotate-token

The standalone server shares the vault, job runner and audit log with the
desktop app. It never imports Qt.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import json
import os
import signal
import sys
import threading
from typing import Any

from config import _app_dir
from vault import VaultManager
from version import __version__

from .context import DEFAULT_MCP_PORT, McpContext, read_mcp_settings
from .http import ensure_mcp_token, rotate_mcp_token
from .runtime import McpServerController, client_config
from .server import build_mcp_server


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m server.mcp",
        description=(
            "Run the AayDocCapio local MCP server. Share the vault with the "
            "desktop app; read-only and PII-sanitized by default; writes need "
            "write mode and confirm: true."
        ),
    )
    parser.add_argument(
        "--transport",
        choices=("stdio", "http"),
        default="stdio",
        help="Transport to run (default: stdio).",
    )
    parser.add_argument(
        "--vault",
        default=None,
        help="Path to the shared encrypted vault (default: app data folder).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help=(
            "Port for the Streamable HTTP transport on 127.0.0.1 "
            f"(default: saved setting or {DEFAULT_MCP_PORT})."
        ),
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help=(
            "Allow write and destructive tools for this run. Each call still "
            "needs confirm: true."
        ),
    )
    parser.add_argument(
        "--full-data",
        action="store_true",
        help=(
            "Trusted-agent mode: return raw data without PII sanitization "
            "(passwords, DOB, PAN/email, raw portal fields and local paths). "
            "The audit log stays redacted. Off by default."
        ),
    )
    parser.add_argument(
        "--allow-credentials",
        action="store_true",
        help=(
            "Allow the dedicated credentials_* tools to read and update stored "
            "portal passwords for this run. Independent of --full-data; write "
            "tools still need --write and confirm: true. The audit log stays "
            "redacted. Off by default."
        ),
    )
    parser.add_argument(
        "--log-file",
        default=None,
        help="Optional log file for status lines (stderr is always used).",
    )
    parser.add_argument(
        "--print-config",
        action="store_true",
        help=(
            "Print a copyable MCP client configuration for the chosen "
            "transport and exit. The real token is never printed here."
        ),
    )
    parser.add_argument(
        "--show-token",
        action="store_true",
        help="Print the saved MCP access token and exit (creates one if missing).",
    )
    parser.add_argument(
        "--rotate-token",
        action="store_true",
        help="Replace the MCP access token, print the new one and exit.",
    )
    return parser


def _make_log(log_file: str | None):
    path = os.path.abspath(log_file) if log_file else ""

    def log(message: str) -> None:
        stamp = datetime.datetime.now().strftime("%d-%m-%Y %H:%M:%S")
        line = f"[{stamp}] {message}"
        try:
            # stderr only: stdout belongs to JSON-RPC when using stdio.
            print(line, file=sys.stderr, flush=True)
        except Exception:
            pass
        if path:
            try:
                parent = os.path.dirname(path)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                with open(path, "a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
            except OSError:
                pass

    return log


def _open_vault(vault_arg: str | None) -> tuple[Any, str]:
    vault_path = os.path.abspath(
        vault_arg or os.path.join(_app_dir(), "tax_vault.json")
    )
    parent = os.path.dirname(vault_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    return VaultManager(vault_path=vault_path), vault_path


def _overrides_from_args(args: argparse.Namespace) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    if args.transport == "http":
        overrides["enabled"] = True
    if args.port is not None:
        overrides["port"] = args.port
    if args.write:
        overrides["write_enabled"] = True
    if args.full_data:
        overrides["full_data"] = True
    if args.allow_credentials:
        overrides["credentials"] = True
    return overrides


def _print_config(args: argparse.Namespace, vault) -> int:
    transport = args.transport
    port = args.port
    full_data = bool(getattr(args, "full_data", False))
    credentials = bool(getattr(args, "allow_credentials", False))
    try:
        saved = read_mcp_settings(vault)
        if port is None:
            port = int(saved["port"])
        if not full_data:
            full_data = bool(saved["full_data"])
        if not credentials:
            credentials = bool(saved["credentials"])
    except Exception:
        if port is None:
            port = DEFAULT_MCP_PORT
    payload = client_config(
        int(port),
        transport=transport,
        full_data=full_data,
        credentials=credentials,
    )
    if transport == "stdio" and args.vault:
        # Only include the vault path the user explicitly typed on the CLI.
        config = payload["config"]
        cmd_args = [
            "-m", "server.mcp", "--transport", "stdio",
            "--vault", os.path.abspath(args.vault),
        ]
        if full_data:
            cmd_args.append("--full-data")
        if credentials:
            cmd_args.append("--allow-credentials")
        config["mcpServers"]["aaydoc-capio"]["args"] = cmd_args
        payload["snippet"] = json.dumps(config, indent=2)
    print(payload["snippet"], flush=True)
    return 0


def _run_stdio(vault, args: argparse.Namespace, log) -> int:
    from mcp.server.stdio import stdio_server

    ctx = McpContext(
        vault=vault,
        version=__version__,
        log=log,
        transport="stdio",
        write_override=True if args.write else None,
        full_data_override=True if args.full_data else None,
        credentials_override=(
            True if args.allow_credentials else None
        ),
        client_label="mcp-stdio",
    )
    server = build_mcp_server(ctx)

    async def _serve() -> None:
        async with stdio_server() as (read_stream, write_stream):
            await server.run(
                read_stream,
                write_stream,
                server.create_initialization_options(),
            )

    log(
        f"[MCP] Starting AayDocCapio MCP server v{__version__} on stdio "
        f"(write actions {'enabled' if ctx.write_enabled else 'disabled'}, "
        f"full data access {'enabled' if ctx.full_data_enabled else 'disabled'}, "
        f"credential tools {'enabled' if ctx.credentials_enabled else 'disabled'})."
    )
    if ctx.full_data_enabled:
        log(
            "[MCP] WARNING: full data access is enabled. Tool results are "
            "returned without PII sanitization; the audit log stays redacted."
        )
    if ctx.credentials_enabled:
        log(
            "[MCP] WARNING: credential access is enabled. Connected agents can "
            "read and update stored portal passwords through the credentials_* "
            "tools; the audit log stays redacted."
        )
    try:
        asyncio.run(_serve())
    except KeyboardInterrupt:
        pass
    finally:
        try:
            ctx.close()
        except Exception:
            pass
    return 0


def _run_http(vault, args: argparse.Namespace, log) -> int:
    overrides = _overrides_from_args(args)
    controller = McpServerController(
        vault=vault,
        log=log,
        version=__version__,
        settings_override=overrides,
    )

    stop_event = threading.Event()

    def _request_stop(signum, _frame) -> None:
        log(f"[MCP] Stop requested (signal {signum}).")
        stop_event.set()

    if threading.current_thread() is threading.main_thread():
        for sig_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
            sig = getattr(signal, sig_name, None)
            if sig is None:
                continue
            try:
                signal.signal(sig, _request_stop)
            except (OSError, ValueError):
                pass

    log(f"[MCP] Starting AayDocCapio MCP server v{__version__} (Streamable HTTP).")
    state = controller.start()
    if not state.running:
        if state.enabled is False:
            log("[MCP] MCP server is disabled in Settings.")
        else:
            log(f"[MCP] Could not start: {state.error or 'unknown error'}")
        try:
            controller.shutdown()
        except Exception:
            pass
        return 1

    try:
        while not stop_event.wait(0.5):
            if not controller.state.running:
                log("[MCP] Server stopped unexpectedly.")
                return 1
    except KeyboardInterrupt:
        pass
    finally:
        log("[MCP] Stopping MCP server...")
        try:
            controller.shutdown()
        except Exception:
            pass
        log("[MCP] Stopped.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # Fail early on an invalid port before opening the vault.
    if args.port is not None and not (1024 <= int(args.port) <= 65535):
        print("Port must be between 1024 and 65535.", file=sys.stderr)
        return 2

    vault, _vault_path = _open_vault(args.vault)

    if args.rotate_token:
        print(rotate_mcp_token(vault), flush=True)
        return 0
    if args.show_token:
        print(ensure_mcp_token(vault), flush=True)
        return 0
    if args.print_config:
        return _print_config(args, vault)

    log = _make_log(args.log_file)
    if args.transport == "http":
        return _run_http(vault, args, log)
    return _run_stdio(vault, args, log)


if __name__ == "__main__":
    raise SystemExit(main())
