# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the standalone no-Qt web server entry point (F-74)."""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from server.__main__ import build_parser, main
from server.runtime import BackendRuntime, WebServerController


def _free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def test_parser_reads_override_options():
    args = build_parser().parse_args([
        "--port", "9001", "--bind", "localhost", "--access", "token",
        "--force", "--no-browser-check",
    ])
    assert args.port == 9001
    assert args.bind == "localhost"
    assert args.access == "token"
    assert args.force is True
    assert args.no_browser_check is True


def test_token_provisioning_commands(tmp_path, capsys):
    vault_path = str(tmp_path / "tax_vault.json")
    assert main(["--vault", vault_path, "--show-token"]) == 0
    first = capsys.readouterr().out.strip()
    assert len(first) >= 20

    assert main(["--vault", vault_path, "--show-token"]) == 0
    assert capsys.readouterr().out.strip() == first

    assert main(["--vault", vault_path, "--rotate-token"]) == 0
    rotated = capsys.readouterr().out.strip()
    assert rotated and rotated != first


def test_controller_override_does_not_write_vault(vault, tmp_path, static_dist):
    port = _free_port()
    logs: list[str] = []
    controller = WebServerController(
        vault=vault,
        runtime=BackendRuntime(),
        static_dir=str(static_dist),
        version="0.0.0-test",
        prefs_path=str(tmp_path / "web_preferences.json"),
        log=logs.append,
        settings_override={
            "port": port,
            "bind_mode": "localhost",
            "access_mode": "open",
            "enabled": True,
        },
    )
    try:
        state = controller.start()
        assert state.running is True, state.error
        assert state.port == port
        assert state.bind_mode == "localhost"
        # CLI overrides are per-run only and never rewrite the shared vault.
        assert vault.get_setting("web_port", 8765) == 8765
        assert vault.get_setting("web_bind_mode", "lan") == "lan"
    finally:
        controller.shutdown()


def test_standalone_entry_starts_without_qt_or_desktop(
    tmp_path, static_dist
):
    port = _free_port()
    vault_path = tmp_path / "tax_vault.json"
    log_path = tmp_path / "standalone.log"
    root = Path(__file__).resolve().parents[2]
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "server",
            "--vault",
            str(vault_path),
            "--static-dir",
            str(static_dist),
            "--prefs",
            str(tmp_path / "web_preferences.json"),
            "--log-file",
            str(log_path),
            "--port",
            str(port),
            "--bind",
            "localhost",
            "--access",
            "open",
            "--no-browser-check",
        ],
        cwd=str(root),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 25.0
        health = None
        while time.monotonic() < deadline:
            if process.poll() is not None:
                output = process.stdout.read() if process.stdout else ""
                raise AssertionError(
                    f"standalone server exited early ({process.returncode}): "
                    f"{output}"
                )
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/api/health", timeout=1
                ) as response:
                    health = json.loads(response.read().decode("utf-8"))
                break
            except Exception:
                time.sleep(0.1)
        assert health is not None, "standalone server did not answer health"
        assert health["status"] == "ok"
        assert health["auth_mode"] == "open"
        assert health["frontend_built"] is True

        # The browser app is served without the desktop process.
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/", timeout=3
        ) as response:
            page = response.read().decode("utf-8")
        assert "sample shell" in page
        assert log_path.is_file()
        assert "Starting AayDocCapio standalone web server" in log_path.read_text(
            encoding="utf-8"
        )
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
