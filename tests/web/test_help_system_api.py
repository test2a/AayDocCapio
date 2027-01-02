# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the web help manual and update-check endpoints (F-74)."""

from __future__ import annotations

import ui.user_manual as user_manual
import updater
from server.auth import ensure_access_token


def test_help_manual_requires_session_and_returns_html(
    build_client, vault, tmp_path, monkeypatch
):
    token = ensure_access_token(vault)
    manual = tmp_path / "manual.html"
    manual.write_text(
        "<!doctype html><html><body><h1>Sample Manual</h1></body></html>",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        user_manual, "_write_user_manual_html", lambda: str(manual)
    )
    client, _ = build_client(auth_mode="token")
    assert client.get("/api/help/manual").status_code == 401
    client.post("/api/auth/login", json={"token": token}, headers={
        "X-Requested-With": "AayDocCapioWeb",
    })
    res = client.get("/api/help/manual")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/html")
    assert "Sample Manual" in res.text
    assert res.headers["cache-control"] == "no-store"


def test_system_updates_reports_available_and_up_to_date(
    build_client, monkeypatch
):
    client, _ = build_client()
    monkeypatch.setattr(
        updater,
        "check_for_update",
        lambda callback: callback("9.9.9", "https://example.com/releases/v9.9.9"),
    )
    res = client.get("/api/system/updates")
    assert res.status_code == 200
    body = res.json()
    assert body["update_available"] is True
    assert body["latest_version"] == "9.9.9"
    assert body["release_url"] == "https://example.com/releases/v9.9.9"
    assert body["current_version"]
    assert "9.9.9" in body["message"]

    monkeypatch.setattr(
        updater,
        "check_for_update",
        lambda callback: callback(None, None),
    )
    up_to_date = client.get("/api/system/updates")
    assert up_to_date.status_code == 200
    body = up_to_date.json()
    assert body["update_available"] is False
    assert body["latest_version"] == body["current_version"]
    assert body["status"] == "up_to_date"
