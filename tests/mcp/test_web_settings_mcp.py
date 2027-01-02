# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Web Settings MCP API tests (F-75)."""

from __future__ import annotations

import json

from server.mcp.http import ensure_mcp_token, get_mcp_token
from server.mcp.runtime import McpServerState

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}


class FakeMcpController:
    """Minimal stand-in for McpServerController used by the settings API."""

    def __init__(self, vault):
        self.vault = vault
        self.restart_calls = 0
        self.fail_with: str | None = None
        self.state = McpServerState(enabled=False, running=False)

    def restart(self):
        self.restart_calls += 1
        if self.fail_with:
            raise RuntimeError(self.fail_with)
        enabled = bool(self.vault.get_setting("mcp_enabled", False))
        port = int(self.vault.get_setting("mcp_port", 8766))
        write_enabled = bool(self.vault.get_setting("mcp_write_enabled", False))
        full_data_enabled = bool(
            self.vault.get_setting("mcp_allow_full_data", False))
        credentials_enabled = bool(
            self.vault.get_setting("mcp_allow_credentials", False))
        self.state = McpServerState(
            enabled=enabled,
            running=enabled,
            host="127.0.0.1" if enabled else "",
            port=port,
            url=f"http://127.0.0.1:{port}/mcp" if enabled else "",
            connected_clients=2 if enabled else 0,
            write_enabled=write_enabled if enabled else False,
            full_data_enabled=full_data_enabled if enabled else False,
            credentials_enabled=credentials_enabled if enabled else False,
        )
        return self.state


def _client(build_client, vault, *, controlled=True):
    controller = FakeMcpController(vault) if controlled else None
    client, ctx = build_client(mcp_controller=controller)
    if controller is not None:
        ctx.mcp_restart_callback = controller.restart
    return client, ctx, controller


def test_settings_exposes_mcp_without_token(build_client, vault):
    token = ensure_mcp_token(vault)
    client, _ctx, _controller = _client(build_client, vault, controlled=False)

    response = client.get("/api/settings")
    assert response.status_code == 200
    data = response.json()
    mcp = data["mcp"]
    assert mcp["enabled"] is False
    assert mcp["port"] == 8766
    assert mcp["write_enabled"] is False
    assert mcp["full_data_enabled"] is False
    assert mcp["effective_full_data_enabled"] is False
    assert mcp["allow_credentials"] is False
    assert mcp["effective_credentials_enabled"] is False
    assert mcp["running"] is False
    assert mcp["host"] == "127.0.0.1"
    assert mcp["url"] == "http://127.0.0.1:8766/mcp"
    assert mcp["connected_clients"] == 0
    assert mcp["token_configured"] is True
    assert mcp["managed"] is False
    assert mcp["restart_required"] is True
    assert "<your MCP access token>" in mcp["snippet"]
    assert mcp["client_config"]["http"]["url"].endswith("/mcp")
    assert mcp["client_config"]["stdio"]["transport"] == "stdio"
    assert token not in response.text
    assert "mcp_access_token_enc" not in response.text


def test_put_mcp_settings_saves_and_restarts_controller(build_client, vault):
    client, _ctx, controller = _client(build_client, vault)
    assert get_mcp_token(vault) == ""

    response = client.put(
        "/api/settings/mcp",
        headers=REQUEST_HEADERS,
        json={
            "enabled": True,
            "port": 8877,
            "write_enabled": True,
            "full_data_enabled": True,
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    mcp = data["mcp"]
    assert mcp["enabled"] is True
    assert mcp["port"] == 8877
    assert mcp["write_enabled"] is True
    assert mcp["full_data_enabled"] is True
    assert mcp["effective_full_data_enabled"] is True
    assert mcp["running"] is True
    assert mcp["url"] == "http://127.0.0.1:8877/mcp"
    assert mcp["connected_clients"] == 2
    assert mcp["effective_write_enabled"] is True
    assert mcp["token_configured"] is True
    assert mcp["managed"] is True
    assert mcp["restart_required"] is False
    assert controller.restart_calls == 1

    assert vault.get_setting("mcp_enabled", False) is True
    assert int(vault.get_setting("mcp_port", 0)) == 8877
    assert vault.get_setting("mcp_write_enabled", False) is True
    assert vault.get_setting("mcp_allow_full_data", False) is True
    token = get_mcp_token(vault)
    assert token and token not in response.text
    assert "Bearer <your MCP access token>" in mcp["snippet"]

    # Partial updates keep the other saved values.
    response = client.put(
        "/api/settings/mcp",
        headers=REQUEST_HEADERS,
        json={"write_enabled": False},
    )
    assert response.status_code == 200, response.text
    assert response.json()["mcp"]["write_enabled"] is False
    assert response.json()["mcp"]["full_data_enabled"] is True
    assert response.json()["mcp"]["port"] == 8877
    assert controller.restart_calls == 2

    # Disabling stops the controller.
    response = client.put(
        "/api/settings/mcp",
        headers=REQUEST_HEADERS,
        json={"enabled": False},
    )
    assert response.status_code == 200, response.text
    mcp = response.json()["mcp"]
    assert mcp["enabled"] is False
    assert mcp["running"] is False
    assert controller.restart_calls == 3


def test_put_mcp_credentials_opt_in_is_separate_and_documented(build_client, vault):
    client, _ctx, controller = _client(build_client, vault)
    response = client.put(
        "/api/settings/mcp",
        headers=REQUEST_HEADERS,
        json={"allow_credentials": True},
    )
    assert response.status_code == 200, response.text
    mcp = response.json()["mcp"]
    assert mcp["allow_credentials"] is True
    assert mcp["full_data_enabled"] is False
    assert vault.get_setting("mcp_allow_credentials", False) is True
    assert controller.restart_calls == 1

    # The stdio client snippet opts in; the HTTP snippet does not carry the
    # flag because the remote server reads the saved setting.
    stdio_args = mcp["client_config"]["stdio"]["config"]["mcpServers"][
        "aaydoc-capio"]["args"]
    assert "--allow-credentials" in stdio_args

    response = client.put(
        "/api/settings/mcp",
        headers=REQUEST_HEADERS,
        json={"allow_credentials": False},
    )
    assert response.status_code == 200, response.text
    assert response.json()["mcp"]["allow_credentials"] is False
    assert vault.get_setting("mcp_allow_credentials", False) is False


def test_put_mcp_rejects_invalid_and_conflicting_ports(build_client, vault):
    vault.update_setting("web_port", 8765)
    client, _ctx, controller = _client(build_client, vault)

    conflict = client.put(
        "/api/settings/mcp",
        headers=REQUEST_HEADERS,
        json={"enabled": True, "port": 8765},
    )
    assert conflict.status_code == 400
    assert conflict.json()["detail"] == (
        "The MCP port must be different from the web interface port."
    )

    low = client.put(
        "/api/settings/mcp",
        headers=REQUEST_HEADERS,
        json={"port": 80},
    )
    assert low.status_code == 400
    assert "1024" in low.json()["detail"]

    high = client.put(
        "/api/settings/mcp",
        headers=REQUEST_HEADERS,
        json={"port": 70000},
    )
    assert high.status_code == 400

    assert controller.restart_calls == 0
    assert vault.get_setting("mcp_enabled", False) is False


def test_put_mcp_reports_restart_failure(build_client, vault):
    client, _ctx, controller = _client(build_client, vault)
    controller.fail_with = "port is busy"
    response = client.put(
        "/api/settings/mcp",
        headers=REQUEST_HEADERS,
        json={"enabled": True, "port": 8899},
    )
    assert response.status_code == 500
    assert response.json()["detail"] == (
        "The MCP server could not be restarted: port is busy"
    )
    # The settings were still saved before the restart failed.
    assert vault.get_setting("mcp_enabled", False) is True
    assert int(vault.get_setting("mcp_port", 0)) == 8899


def test_rotate_token_changes_token_and_never_returns_it(build_client, vault):
    old_token = ensure_mcp_token(vault)
    client, _ctx, _controller = _client(build_client, vault)

    response = client.post(
        "/api/settings/mcp/rotate-token", headers=REQUEST_HEADERS)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["ok"] is True
    assert "new MCP access token" in data["message"]
    new_token = get_mcp_token(vault)
    assert new_token and new_token != old_token
    assert new_token not in response.text
    assert old_token not in response.text

    settings = client.get("/api/settings")
    assert new_token not in settings.text
    assert settings.json()["mcp"]["token_configured"] is True


def test_restart_endpoint_unavailable_without_controller(build_client, vault):
    client, _ctx, _controller = _client(build_client, vault, controlled=False)
    response = client.post(
        "/api/settings/mcp/restart", headers=REQUEST_HEADERS)
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "desktop Settings" in detail
    assert "python -m server.mcp --transport http" in detail


def test_restart_endpoint_applies_saved_settings(build_client, vault):
    vault.update_setting("mcp_enabled", True)
    vault.update_setting("mcp_port", 8911)
    client, _ctx, controller = _client(build_client, vault)

    response = client.post(
        "/api/settings/mcp/restart", headers=REQUEST_HEADERS)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["ok"] is True
    assert data["message"] == "MCP server settings applied from Settings."
    assert data["mcp"]["running"] is True
    assert data["mcp"]["port"] == 8911
    assert controller.restart_calls == 1

    controller.fail_with = "could not bind"
    failed = client.post(
        "/api/settings/mcp/restart", headers=REQUEST_HEADERS)
    assert failed.status_code == 500
    assert failed.json()["detail"] == (
        "The MCP server could not be restarted: could not bind"
    )


def test_mcp_settings_post_requires_request_header(build_client, vault):
    client, _ctx, _controller = _client(build_client, vault)
    response = client.post("/api/settings/mcp/rotate-token")
    assert response.status_code == 400
    assert "request header" in response.json()["detail"].lower()
