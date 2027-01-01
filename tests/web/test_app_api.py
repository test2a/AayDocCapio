# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the Phase 0 web API, auth gate and static serving (F-74)."""

from __future__ import annotations

import json

from server.auth import TOKEN_SETTING_ENCRYPTED, ensure_access_token, rotate_access_token
from server.net import BindPlan

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}


def _add_sample_client(vault):
    return vault.add_update_assessee(
        name="Sample Client",
        pan="AABCP1234F",
        dob="01-01-1990",
        password="testpass",
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )


def test_health_is_public_and_reports_build_state(build_client):
    client, _ = build_client()
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["app"] == "AayDocCapio"
    assert data["version"] == "0.0.0-test"
    assert data["frontend_built"] is True
    assert data["auth_mode"] == "open"
    assert "password" not in json.dumps(data).lower()


def test_missing_dist_health_and_placeholder(build_client):
    client, _ = build_client(with_dist=False)
    assert client.get("/api/health").json()["frontend_built"] is False
    page = client.get("/")
    assert page.status_code == 200
    assert "not built yet" in page.text.lower()
    assert "/api/health" not in page.text


def test_open_mode_session_and_no_login_required(build_client):
    client, _ = build_client(auth_mode="open")
    session = client.get("/api/auth/session").json()
    assert session["authenticated"] is True
    assert session["auth_required"] is False
    assert session["auth_mode"] == "open"
    assert session["profile"] is None

    assert client.get("/api/nav").status_code == 200
    assert client.get("/api/overview").status_code == 200
    assert client.get("/api/me").json()["is_open"] is True


def test_token_mode_requires_login_and_session_cookie(build_client, vault):
    token = ensure_access_token(vault)
    client, _ = build_client(auth_mode="token")

    session = client.get("/api/auth/session").json()
    assert session["authenticated"] is False
    assert session["auth_required"] is True
    assert client.get("/api/overview").status_code == 401
    assert client.get("/api/me").status_code == 401

    # Mutating requests need the custom header.
    res = client.post("/api/auth/login", json={"token": token})
    assert res.status_code == 400
    assert res.json()["detail"] == "Missing or invalid request header."

    # Wrong token is rejected and does not set a session.
    bad = client.post("/api/auth/login", json={"token": "wrong"},
                      headers=REQUEST_HEADERS)
    assert bad.status_code == 401
    assert bad.json()["detail"] == "Incorrect access token."
    assert client.get("/api/overview").status_code == 401

    good = client.post("/api/auth/login", json={"token": token},
                       headers=REQUEST_HEADERS)
    assert good.status_code == 200
    assert good.json() == {"ok": True}
    assert client.get("/api/auth/session").json()["authenticated"] is True
    overview = client.get("/api/overview")
    assert overview.status_code == 200
    assert overview.json()["auth_mode"] == "token"

    logout = client.post("/api/auth/logout", headers=REQUEST_HEADERS)
    assert logout.status_code == 200
    assert client.get("/api/overview").status_code == 401


def test_token_mode_never_exposes_token_or_secrets(build_client, vault):
    token = ensure_access_token(vault)
    _add_sample_client(vault)
    client, _ = build_client(auth_mode="token")
    client.post("/api/auth/login", json={"token": token}, headers=REQUEST_HEADERS)

    texts = []
    for path in ("/api/health", "/api/auth/session", "/api/me", "/api/nav",
                 "/api/registry", "/api/overview", "/api/branding",
                 "/api/preferences"):
        res = client.get(path)
        assert res.status_code == 200, path
        texts.append(res.text)
    combined = "\n".join(texts)
    lowered = combined.lower()
    assert token not in combined
    assert "testpass" not in combined
    assert "01-01-1990" not in combined
    assert "password" not in lowered
    assert "password_enc" not in lowered
    assert TOKEN_SETTING_ENCRYPTED not in combined
    assert "dob" not in lowered


def test_token_mode_rate_limits_failed_logins(build_client, vault):
    ensure_access_token(vault)
    client, _ = build_client(auth_mode="token")
    for _ in range(5):
        res = client.post("/api/auth/login", json={"token": "wrong"},
                          headers=REQUEST_HEADERS)
        assert res.status_code == 401
    locked = client.post("/api/auth/login", json={"token": "wrong"},
                         headers=REQUEST_HEADERS)
    assert locked.status_code == 429
    assert "Too many tries" in locked.json()["detail"]
    assert "Retry-After" in locked.headers


def test_rotating_token_invalidates_old_token(build_client, vault):
    old = ensure_access_token(vault)
    client, _ = build_client(auth_mode="token")
    new = rotate_access_token(vault)
    old_try = client.post("/api/auth/login", json={"token": old},
                          headers=REQUEST_HEADERS)
    assert old_try.status_code == 401
    new_try = client.post("/api/auth/login", json={"token": new},
                          headers=REQUEST_HEADERS)
    assert new_try.status_code == 200


def test_profile_and_preferences_flow(build_client):
    client, _ = build_client()
    prefs = client.get("/api/preferences").json()
    assert prefs["profile"] is None
    assert prefs["theme"] == "system"

    res = client.put("/api/preferences", json={"theme": "dark"},
                     headers=REQUEST_HEADERS)
    assert res.status_code == 409

    for bad_name in ("", "   ", "x" * 61):
        bad = client.post("/api/profile", json={"name": bad_name},
                          headers=REQUEST_HEADERS)
        assert bad.status_code == 400

    saved = client.post("/api/profile", json={"name": "  Sample User  "},
                        headers=REQUEST_HEADERS)
    assert saved.status_code == 200
    profile = saved.json()["profile"]
    assert profile["name"] == "Sample User"

    updated = client.put("/api/preferences",
                         json={"theme": "dark", "default_page": "/settings"},
                         headers=REQUEST_HEADERS)
    assert updated.status_code == 200
    assert updated.json()["theme"] == "dark"
    assert updated.json()["default_page"] == "/settings"

    invalid = client.put("/api/preferences", json={"theme": "neon"},
                         headers=REQUEST_HEADERS)
    assert invalid.status_code == 400
    invalid_page = client.put("/api/preferences", json={"default_page": "/evil"},
                              headers=REQUEST_HEADERS)
    assert invalid_page.status_code == 400

    fetched = client.get("/api/preferences").json()
    assert fetched["profile"]["name"] == "Sample User"
    assert fetched["theme"] == "dark"
    assert fetched["default_page"] == "/settings"

    renamed = client.post("/api/profile", json={"name": "Sample User Two"},
                          headers=REQUEST_HEADERS)
    assert renamed.json()["profile"]["id"] == profile["id"]
    assert renamed.json()["profile"]["name"] == "Sample User Two"


def test_overview_counts_clients_and_shows_urls(build_client, vault):
    _add_sample_client(vault)
    lan_bind = BindPlan(
        mode="lan",
        host="192.168.1.20",
        port=8765,
        urls=["http://192.168.1.20:8765"],
        lan_urls=["http://192.168.1.20:8765"],
        local_urls=[],
        lan=True,
    )
    client, _ = build_client(bind=lan_bind)
    overview = client.get("/api/overview").json()
    assert overview["client_count"] == 1
    assert overview["lan_urls"] == ["http://192.168.1.20:8765"]
    assert overview["recent_jobs"] == []
    assert overview["active_jobs"] == 0
    assert overview["queued_jobs"] == 0


def test_registry_and_nav(build_client):
    client, _ = build_client()
    nav = client.get("/api/nav").json()["items"]
    ids = [item["id"] for item in nav]
    assert ids == [
        "dashboard", "clients", "income-tax", "gst", "tds", "litigation",
        "mail", "activity", "help", "settings",
    ]
    assert all(item["available"] for item in nav)
    assert [item["path"] for item in nav] == [
        "/", "/clients", "/income-tax", "/gst", "/tds", "/litigation",
        "/mail", "/activity", "/help", "/settings",
    ]
    assert "downloads" not in ids
    assert "documents" not in ids
    registry = client.get("/api/registry").json()
    assert registry["version"] == 1
    widget_ids = [widget["id"] for widget in registry["widgets"]]
    assert {"client-count", "queue-status", "server-status",
            "sample-notice"}.issubset(widget_ids)
    for widget in registry["widgets"]:
        assert widget["kind"] in ("stat", "markdown", "list")
        assert widget["defaultSize"]["w"] >= widget["minSize"]["w"]


def test_host_and_origin_guards(build_client):
    client, _ = build_client()
    bad_host = client.get("/api/health", headers={"host": "evil.example"})
    assert bad_host.status_code == 400
    assert "not allowed" in bad_host.json()["detail"]

    bad_origin = client.put(
        "/api/preferences",
        json={"theme": "dark"},
        headers={**REQUEST_HEADERS, "origin": "http://evil.example"},
    )
    assert bad_origin.status_code == 403
    good_origin = client.put(
        "/api/preferences",
        json={"theme": "dark"},
        headers={**REQUEST_HEADERS, "origin": "http://testserver"},
    )
    assert good_origin.status_code == 409  # allowed origin, no profile yet


def test_unknown_api_route_returns_json_not_spa(build_client):
    client, _ = build_client()
    res = client.get("/api/does-not-exist")
    assert res.status_code == 404
    assert res.headers["content-type"].startswith("application/json")
    assert "<html" not in res.text.lower()


def test_static_spa_assets_and_security_headers(build_client):
    client, _ = build_client()
    index = client.get("/")
    assert index.status_code == 200
    assert "sample shell" in index.text
    assert index.headers["x-content-type-options"] == "nosniff"
    assert index.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in index.headers["content-security-policy"]

    spa_route = client.get("/settings")
    assert spa_route.status_code == 200
    assert "sample shell" in spa_route.text

    asset = client.get("/assets/app.js")
    assert asset.status_code == 200
    assert "sample" in asset.text
    assert "immutable" in asset.headers["cache-control"]

    missing_asset = client.get("/assets/not-there.js")
    assert missing_asset.status_code == 200
    assert "sample shell" in missing_asset.text


def test_static_path_traversal_is_blocked(build_client, vault, tmp_path):
    # A file next to the dist folder must never be served from the static route.
    secret = tmp_path / "outside.txt"
    secret.write_text("outside-secret-value", encoding="utf-8")
    client, _ = build_client()
    for path in ("/..%2Foutside.txt", "/%2e%2e/outside.txt", "/assets/..%2F..%2Foutside.txt"):
        res = client.get(path)
        assert "outside-secret-value" not in res.text
        assert res.status_code in (200, 404)
        if res.status_code == 200:
            assert "sample shell" in res.text
