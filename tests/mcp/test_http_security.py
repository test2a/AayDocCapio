# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""HTTP transport security tests: bearer auth, Host/Origin checks, token rotation."""

from __future__ import annotations

import json

import httpx

from server.mcp.http import rotate_mcp_token
from tests.mcp.helpers import (
    call_tool,
    open_http_session,
    run_async,
)

INITIALIZE_BODY = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "sample-client", "version": "1.0"},
    },
}


def _headers(http_server, **extra):
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Host": f"127.0.0.1:{http_server.port}",
    }
    headers.update(extra)
    return headers


def _post(http_server, headers):
    return httpx.post(
        http_server.url, headers=headers, json=INITIALIZE_BODY, timeout=5.0)


def test_missing_or_wrong_token_is_rejected_with_401(http_server):
    for headers in (
        _headers(http_server),
        _headers(http_server, Authorization="Bearer wrong-token"),
        _headers(http_server, Authorization="Basic abcdef"),
        _headers(http_server, Authorization="Bearer"),
        _headers(http_server, Authorization=http_server.token),
    ):
        response = _post(http_server, headers)
        assert response.status_code == 401, response.text
        body = response.json()
        assert body["ok"] is False
        assert body["error"]["code"] == "unauthorized"
        assert http_server.token not in response.text
        assert response.headers.get("www-authenticate") == "Bearer"

    # Failed auth attempts are recorded in the audit log.
    with open(http_server.audit_path, encoding="utf-8") as handle:
        rows = [json.loads(line) for line in handle if line.strip()]
    failures = [row for row in rows if row.get("error_code") == "unauthorized"]
    assert len(failures) >= 5
    assert all(row.get("action") == "http_request" for row in failures)
    assert all(row.get("ok") is False for row in failures)
    assert http_server.token not in json.dumps(rows)


def test_bad_host_and_origin_headers_are_rejected(http_server):
    auth = f"Bearer {http_server.token}"

    bad_host = _post(
        http_server,
        {"Content-Type": "application/json",
         "Accept": "application/json, text/event-stream",
         "Host": "evil.example", "Authorization": auth},
    )
    assert bad_host.status_code == 421, bad_host.text
    assert "Invalid Host header" in bad_host.text

    bad_host_port = _post(
        http_server,
        {"Content-Type": "application/json",
         "Accept": "application/json, text/event-stream",
         "Host": "evil.example:8766", "Authorization": auth},
    )
    assert bad_host_port.status_code == 421, bad_host_port.text

    bad_origin = _post(
        http_server,
        _headers(http_server, Authorization=auth,
                 Origin="http://evil.example"),
    )
    assert bad_origin.status_code == 403, bad_origin.text
    assert "Invalid Origin header" in bad_origin.text

    good_host = _post(
        http_server,
        _headers(http_server, Authorization=auth),
    )
    assert good_host.status_code == 200, good_host.text
    assert "event: message" in good_host.text


def test_unknown_path_returns_404_json(http_server):
    response = httpx.get(
        f"http://127.0.0.1:{http_server.port}/not-mcp",
        headers={"Host": f"127.0.0.1:{http_server.port}"},
        timeout=5.0,
    )
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert "/mcp" in body["error"]["message"]


async def _rotation_flow(http_server):
    old_token = http_server.token
    new_token = rotate_mcp_token(http_server.vault)
    assert new_token != old_token

    stale = _post(
        http_server,
        _headers(http_server, Authorization=f"Bearer {old_token}"),
    )
    assert stale.status_code == 401

    async with open_http_session(http_server.url, new_token) as session:
        result, payload = await call_tool(session, "server_status", {})
        assert result.isError is False
        assert payload["result"]["transport"] == "http"

    # A session opened with the old token cannot be created via raw HTTP.
    fresh_old = _post(
        http_server,
        _headers(http_server, Authorization=f"Bearer {old_token}"),
    )
    assert fresh_old.status_code == 401


def test_token_rotation_applies_without_restart(http_server):
    run_async(lambda: _rotation_flow(http_server))
