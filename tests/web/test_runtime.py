# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the backend runtime thread and web server lifecycle (F-74)."""

from __future__ import annotations

import socket
import time
import urllib.request

from server.runtime import BackendRuntime, WebServerController, read_web_settings


def _free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def _wait_http(url: str, timeout: float = 5.0) -> str:
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                return response.read().decode("utf-8")
        except Exception as exc:  # noqa: BLE001 - poll until ready
            last_error = exc
            time.sleep(0.05)
    raise AssertionError(f"server did not answer {url}: {last_error}")


def _controller(vault, tmp_path, static_dist, logs):
    return WebServerController(
        vault=vault,
        runtime=BackendRuntime(),
        static_dir=str(static_dist),
        version="0.0.0-test",
        prefs_path=str(tmp_path / "web_preferences.json"),
        log=logs.append,
    )


def test_read_web_settings_defaults(vault):
    settings = read_web_settings(vault)
    assert settings["enabled"] is True
    assert settings["port"] == 8765
    assert settings["bind_mode"] == "lan"
    assert settings["access_mode"] == "open"


def test_backend_runtime_start_stop_idempotent():
    runtime = BackendRuntime()
    loop = runtime.start()
    assert loop is not None
    assert runtime.running is True
    assert runtime.start() is loop
    runtime.stop()
    assert runtime.running is False
    runtime.stop()


def test_controller_disabled_opens_no_server(vault, tmp_path, static_dist):
    vault.update_setting("web_enabled", False)
    logs = []
    controller = _controller(vault, tmp_path, static_dist, logs)
    state = controller.start()
    assert state.enabled is False
    assert state.running is False
    assert state.error == ""
    assert any("disabled" in line.lower() for line in logs)
    controller.shutdown()


def test_controller_starts_serves_health_and_stops(vault, tmp_path, static_dist):
    port = _free_port()
    vault.update_setting("web_bind_mode", "localhost")
    vault.update_setting("web_port", port)
    logs = []
    controller = _controller(vault, tmp_path, static_dist, logs)
    try:
        state = controller.start()
        assert state.running is True, state.error
        assert state.enabled is True
        assert state.host == "127.0.0.1"
        assert state.port == port
        assert state.urls == [f"http://127.0.0.1:{port}"]
        assert state.frontend_built is True
        assert state.error == ""
        body = _wait_http(f"http://127.0.0.1:{port}/api/health")
        assert '"status":"ok"' in body
        assert any(f"http://127.0.0.1:{port}" in line for line in logs)

        page = _wait_http(f"http://127.0.0.1:{port}/")
        assert "sample shell" in page
    finally:
        controller.shutdown()

    # After shutdown the port is closed.
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.settimeout(0.5)
    try:
        assert probe.connect_ex(("127.0.0.1", port)) != 0
    finally:
        probe.close()


def test_controller_reports_port_in_use(vault, tmp_path, static_dist):
    holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    holder.bind(("127.0.0.1", 0))
    holder.listen(1)
    port = holder.getsockname()[1]
    try:
        vault.update_setting("web_bind_mode", "localhost")
        vault.update_setting("web_port", port)
        logs = []
        controller = _controller(vault, tmp_path, static_dist, logs)
        try:
            state = controller.start()
            assert state.running is False
            assert "already in use" in state.error
            assert any("already in use" in line for line in logs)
        finally:
            controller.shutdown()
    finally:
        holder.close()


def test_controller_reports_invalid_port(vault, tmp_path, static_dist):
    vault.update_setting("web_port", 80)
    logs = []
    controller = _controller(vault, tmp_path, static_dist, logs)
    try:
        state = controller.start()
        assert state.running is False
        assert "1024 and 65535" in state.error
    finally:
        controller.shutdown()


def test_controller_token_mode_generates_encrypted_token(vault, tmp_path, static_dist):
    from server.auth import TOKEN_SETTING_ENCRYPTED, get_access_token

    port = _free_port()
    vault.update_setting("web_access_mode", "token")
    vault.update_setting("web_bind_mode", "localhost")
    vault.update_setting("web_port", port)
    logs = []
    controller = _controller(vault, tmp_path, static_dist, logs)
    try:
        state = controller.start()
        assert state.running is True, state.error
        assert state.auth_mode == "token"
        token = get_access_token(vault)
        assert token
        raw = vault._get_raw()
        assert raw["settings"][TOKEN_SETTING_ENCRYPTED] != token
        assert any("access token" in line.lower() for line in logs)
        # The token is never put in the startup log.
        assert token not in "\n".join(logs)
    finally:
        controller.shutdown()


def test_controller_restart_replaces_server(vault, tmp_path, static_dist):
    port = _free_port()
    vault.update_setting("web_bind_mode", "localhost")
    vault.update_setting("web_port", port)
    logs = []
    controller = _controller(vault, tmp_path, static_dist, logs)
    try:
        first = controller.start()
        assert first.running is True, first.error
        vault.update_setting("web_enabled", False)
        second = controller.start()
        assert second.enabled is False
        assert second.running is False
        vault.update_setting("web_enabled", True)
        third = controller.start()
        assert third.running is True, third.error
    finally:
        controller.shutdown()
