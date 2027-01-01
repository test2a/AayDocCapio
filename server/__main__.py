# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run the AayDocCapio web interface without starting the PyQt6 desktop app.

Usage:
    python -m server
    python -m server --port 8765 --bind localhost
    python -m server --show-token
    python -m server --rotate-token

The server uses the same vault, download folder, output layout and shared
automation layer as the desktop app, so either interface sees the same data.
Only Qt-free modules are imported here.
"""

from __future__ import annotations

import argparse
import datetime
import os
import signal
import sys
import threading
from typing import Any

from config import _app_dir, _bundled_dir
from server.auth import ensure_access_token, rotate_access_token
from server.net import normalize_bind_mode
from server.runtime import BackendRuntime, WebServerController
from vault import VaultManager
from version import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m server",
        description=(
            "Run the AayDocCapio browser interface without opening the "
            "desktop app. It shares the same vault and downloads."
        ),
    )
    parser.add_argument(
        "--vault",
        default=os.path.join(_app_dir(), "tax_vault.json"),
        help="Path to the shared encrypted vault (default: app data folder).",
    )
    parser.add_argument(
        "--static-dir",
        default=os.environ.get(
            "AAYDOC_WEB_DIST",
            os.path.join(_bundled_dir(), "web", "dist"),
        ),
        help="Folder containing the built web frontend.",
    )
    parser.add_argument(
        "--prefs",
        default=os.path.join(_app_dir(), "web_preferences.json"),
        help="Browser profile preferences file.",
    )
    parser.add_argument(
        "--log-file",
        default=os.path.join(_app_dir(), "app.log"),
        help="Server log file (default: app.log in the app data folder).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Override the saved port (1024-65535).",
    )
    parser.add_argument(
        "--bind",
        choices=("lan", "localhost"),
        default=None,
        help="Override the saved bind mode for this run.",
    )
    parser.add_argument(
        "--access",
        choices=("open", "token"),
        default=None,
        help="Override the saved sign-in mode for this run.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Start even if the saved web interface setting is disabled.",
    )
    parser.add_argument(
        "--show-token",
        action="store_true",
        help="Print the saved access token and exit (creates one if missing).",
    )
    parser.add_argument(
        "--rotate-token",
        action="store_true",
        help="Replace the access token, print the new one and exit.",
    )
    parser.add_argument(
        "--no-browser-check",
        action="store_true",
        help="Skip the background Chrome/Chromium readiness check.",
    )
    return parser


def _make_log(log_file: str):
    path = os.path.abspath(log_file)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)

    def log(message: str) -> None:
        stamp = datetime.datetime.now().strftime("%d-%m-%Y %H:%M:%S")
        line = f"[{stamp}] {message}"
        try:
            print(line, flush=True)
        except Exception:
            pass
        try:
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass

    return log


def _browser_check(log) -> None:
    """Background Chromium check matching the desktop startup behaviour."""

    def _run() -> None:
        import asyncio

        from automation.browser import _install_chromium, _playwright_browsers_dir

        browsers_dir = _playwright_browsers_dir()
        chromium_exists = (
            any(name.startswith("chromium") for name in os.listdir(browsers_dir))
            if os.path.exists(browsers_dir)
            else False
        )
        if chromium_exists:
            log("[Browser] Chromium ready.")
            return
        log("[Browser] Chromium not found - installing in background...")
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(_install_chromium(log))
        except Exception as exc:  # noqa: BLE001 - startup helper must not crash
            log(f"[Browser] Auto-install failed: {exc}")
            log(
                "[Browser] Run 'playwright install chromium' manually if "
                "downloads fail."
            )
        finally:
            try:
                loop.close()
            except Exception:
                pass

    threading.Thread(
        target=_run, name="aaydoc-browser-check", daemon=True
    ).start()


def _overrides_from_args(args: argparse.Namespace) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    if args.port is not None:
        overrides["port"] = args.port
    if args.bind is not None:
        overrides["bind_mode"] = normalize_bind_mode(args.bind)
    if args.access is not None:
        overrides["access_mode"] = args.access
    if args.force:
        overrides["enabled"] = True
    return overrides


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    vault_path = os.path.abspath(args.vault)
    vault_dir = os.path.dirname(vault_path)
    if vault_dir:
        os.makedirs(vault_dir, exist_ok=True)
    vault = VaultManager(vault_path=vault_path)

    if args.rotate_token:
        print(rotate_access_token(vault), flush=True)
        return 0
    if args.show_token:
        print(ensure_access_token(vault), flush=True)
        return 0

    log = _make_log(args.log_file)
    overrides = _overrides_from_args(args)
    controller = WebServerController(
        vault=vault,
        runtime=BackendRuntime(),
        static_dir=os.path.abspath(args.static_dir),
        version=__version__,
        prefs_path=os.path.abspath(args.prefs),
        log=log,
        settings_override=overrides,
    )

    stop_event = threading.Event()

    def _request_stop(signum, _frame) -> None:
        log(f"[Web] Stop requested (signal {signum}).")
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

    log(
        f"[Web] Starting AayDocCapio standalone web server v{__version__} "
        f"with vault {os.path.basename(vault_path)}."
    )
    state = controller.start()
    if not state.running:
        if state.enabled is False:
            log(
                "[Web] Web interface is disabled in Settings. Use --force "
                "to start it for this run."
            )
        else:
            log(f"[Web] Could not start: {state.error or 'unknown error'}")
        try:
            controller.shutdown()
        except Exception:
            pass
        return 1

    if not args.no_browser_check:
        _browser_check(log)

    try:
        while not stop_event.wait(0.5):
            current = controller.state
            if not current.running:
                log("[Web] Server stopped unexpectedly.")
                return 1
    except KeyboardInterrupt:
        pass
    finally:
        log("[Web] Stopping web interface...")
        try:
            controller.shutdown()
        except Exception:
            pass
        log("[Web] Stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
