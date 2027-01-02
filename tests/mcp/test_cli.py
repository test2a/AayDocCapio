# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""CLI tests for ``python -m server.mcp`` (F-75)."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from tests.mcp.helpers import (
    ROOT,
    call_tool,
    free_port,
    open_http_session,
    run_async,
)


def _env() -> dict[str, str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(ROOT) + (os.pathsep + existing if existing else "")
    return env


def _run_cli(vault_path: str | Path, *args: str, timeout: float = 30.0):
    return subprocess.run(
        [
            sys.executable, "-m", "server.mcp",
            "--vault", str(vault_path),
            *args,
        ],
        cwd=str(ROOT),
        env=_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def test_print_config_shows_placeholder_and_never_the_token(seeded, tmp_path):
    shown = _run_cli(seeded.vault_path, "--show-token")
    assert shown.returncode == 0, shown.stderr
    token = shown.stdout.strip()
    assert len(token) >= 20

    http_cfg = _run_cli(
        seeded.vault_path, "--print-config", "--transport", "http")
    assert http_cfg.returncode == 0, http_cfg.stderr
    payload = json.loads(http_cfg.stdout)
    server = payload["mcpServers"]["aaydoc-capio"]
    assert server["type"] == "http"
    assert server["url"].endswith(":8766/mcp")
    assert server["headers"]["Authorization"] == "Bearer <your MCP access token>"
    assert token not in http_cfg.stdout
    assert seeded.vault_path not in http_cfg.stdout

    stdio_cfg = _run_cli(seeded.vault_path, "--print-config")
    assert stdio_cfg.returncode == 0, stdio_cfg.stderr
    stdio_payload = json.loads(stdio_cfg.stdout)
    server = stdio_payload["mcpServers"]["aaydoc-capio"]
    assert server["command"] == "python"
    assert server["args"][:4] == ["-m", "server.mcp", "--transport", "stdio"]
    assert "--vault" in server["args"]
    assert token not in stdio_cfg.stdout

    # Custom port is reflected in the printed HTTP config.
    custom = _run_cli(
        seeded.vault_path, "--print-config", "--transport", "http",
        "--port", "9001")
    assert custom.returncode == 0, custom.stderr
    assert ":9001/mcp" in custom.stdout

    # Tokens are identical on repeated reads and rotate to a different value.
    again = _run_cli(seeded.vault_path, "--show-token")
    assert again.stdout.strip() == token
    rotated = _run_cli(seeded.vault_path, "--rotate-token")
    assert rotated.returncode == 0, rotated.stderr
    new_token = rotated.stdout.strip()
    assert new_token and new_token != token
    after = _run_cli(seeded.vault_path, "--show-token")
    assert after.stdout.strip() == new_token
    assert _run_cli(seeded.vault_path, "--print-config").stdout.find(new_token) == -1


def test_invalid_port_exits_with_clear_message(seeded):
    result = _run_cli(seeded.vault_path, "--port", "80")
    assert result.returncode == 2
    assert "Port must be between 1024 and 65535." in result.stderr


def test_cli_http_transport_starts_serves_and_stops(seeded, tmp_path):
    port = free_port()
    log_file = tmp_path / "mcp_cli.log"
    token_result = _run_cli(seeded.vault_path, "--show-token")
    token = token_result.stdout.strip()

    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    proc = subprocess.Popen(
        [
            sys.executable, "-m", "server.mcp",
            "--transport", "http",
            "--vault", str(seeded.vault_path),
            "--port", str(port),
            "--write",
            "--log-file", str(log_file),
        ],
        cwd=str(ROOT),
        env=_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )
    lines: list[str] = []

    def _reader() -> None:
        assert proc.stderr is not None
        for line in proc.stderr:
            lines.append(line.rstrip("\n"))

    reader = threading.Thread(target=_reader, daemon=True)
    reader.start()

    url = f"http://127.0.0.1:{port}/mcp"
    try:
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            if (
                any(f"Server running at {url}" in line for line in lines)
                and any("Access token is required" in line for line in lines)
            ):
                break
            time.sleep(0.05)
        assert any(f"[MCP] Server running at {url}" in line for line in lines), (
            lines)
        assert any("Bound to this device only (127.0.0.1)" in line for line in lines)
        assert any("Write actions are enabled" in line for line in lines)
        assert any("Access token is required" in line for line in lines)
        assert token not in "\n".join(lines)

        async def _call() -> None:
            async with open_http_session(url, token) as session:
                result, payload = await call_tool(session, "server_status", {})
                assert result.isError is False
                assert payload["result"]["transport"] == "http"
                assert payload["result"]["write_actions_enabled"] is True
                listed = await session.list_tools()
                assert len(listed.tools) == 30

        run_async(_call)

        # The CLI log file mirrors the status lines.
        log_text = log_file.read_text(encoding="utf-8")
        assert f"Server running at {url}" in log_text
        assert token not in log_text

        # Ask the process to stop and wait for the stop log lines.
        if os.name == "nt":
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=10)
        reader.join(timeout=5)
        assert proc.returncode == 0, lines
        assert any("[MCP] Stopped." in line for line in lines), lines
    finally:
        if proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=5)
            except Exception:
                pass


def test_print_config_uses_saved_port_setting(seeded):
    seeded.vault.update_setting("mcp_port", 9100)
    result = _run_cli(
        seeded.vault_path, "--print-config", "--transport", "http")
    assert result.returncode == 0, result.stderr
    assert ":9100/mcp" in result.stdout


def test_print_config_full_data_adds_flag_only_when_selected(seeded):
    default = _run_cli(seeded.vault_path, "--print-config")
    assert default.returncode == 0, default.stderr
    default_args = json.loads(default.stdout)["mcpServers"]["aaydoc-capio"]["args"]
    assert "--full-data" not in default_args

    explicit = _run_cli(
        seeded.vault_path, "--print-config", "--full-data")
    assert explicit.returncode == 0, explicit.stderr
    explicit_args = json.loads(
        explicit.stdout)["mcpServers"]["aaydoc-capio"]["args"]
    assert "--full-data" in explicit_args

    seeded.vault.update_setting("mcp_allow_full_data", True)
    saved = _run_cli(seeded.vault_path, "--print-config")
    assert saved.returncode == 0, saved.stderr
    saved_args = json.loads(saved.stdout)["mcpServers"]["aaydoc-capio"]["args"]
    assert "--full-data" in saved_args


def test_print_config_allow_credentials_adds_flag_only_when_selected(seeded):
    default = _run_cli(seeded.vault_path, "--print-config")
    assert default.returncode == 0, default.stderr
    default_args = json.loads(default.stdout)["mcpServers"]["aaydoc-capio"]["args"]
    assert "--allow-credentials" not in default_args

    explicit = _run_cli(
        seeded.vault_path, "--print-config", "--allow-credentials")
    assert explicit.returncode == 0, explicit.stderr
    explicit_args = json.loads(
        explicit.stdout)["mcpServers"]["aaydoc-capio"]["args"]
    assert "--allow-credentials" in explicit_args
    assert "--full-data" not in explicit_args

    seeded.vault.update_setting("mcp_allow_credentials", True)
    saved = _run_cli(seeded.vault_path, "--print-config")
    assert saved.returncode == 0, saved.stderr
    saved_args = json.loads(saved.stdout)["mcpServers"]["aaydoc-capio"]["args"]
    assert "--allow-credentials" in saved_args
