# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Phase 4 plugin registry and per-profile dashboard layout tests (synthetic data)."""

from __future__ import annotations

import json

from server.registry import build_registry, discover_plugins


def test_sample_plugin_is_off_by_default(build_client):
    client, _ = build_client()
    nav = client.get("/api/nav").json()["items"]
    assert "sample-notice" not in [item["id"] for item in nav]
    registry = client.get("/api/registry").json()
    assert registry.get("plugins") == []
    assert "sample-plugin-notice" not in [w["id"] for w in registry["widgets"]]
    assert client.get("/api/plugins/sample_notice/notice").status_code == 404


def test_sample_plugin_enabled_adds_nav_widget_endpoint_and_is_auth_protected(
    build_client, vault,
):
    vault.update_setting("web_plugins", ["sample_notice"])
    client, _ = build_client()
    nav = client.get("/api/nav").json()["items"]
    plugin_nav = [item for item in nav if item["id"] == "sample-notice"]
    assert plugin_nav and plugin_nav[0]["path"] == "/sample-notice"
    assert plugin_nav[0]["dataEndpoint"] == "/api/plugins/sample_notice/notice"
    assert plugin_nav[0]["plugin"] == "sample_notice"

    registry = client.get("/api/registry").json()
    assert [p["id"] for p in registry["plugins"]] == ["sample_notice"]
    plugin_widgets = [w for w in registry["widgets"] if w["id"] == "sample-plugin-notice"]
    assert plugin_widgets and plugin_widgets[0]["plugin"] == "sample_notice"
    assert plugin_widgets[0]["dataEndpoint"] == "/api/plugins/sample_notice/notice"

    notice = client.get("/api/plugins/sample_notice/notice")
    assert notice.status_code == 200
    body = notice.json()
    assert "sample plugin" in body["markdown"].lower()
    assert isinstance(body["items"], list)
    assert "password" not in json.dumps(body).lower()

    # The same plugin route requires a session in token mode.
    token_client, _ = build_client(auth_mode="token")
    assert token_client.get("/api/plugins/sample_notice/notice").status_code == 401
    assert token_client.get("/api/health").status_code == 200


def test_broken_or_missing_plugin_is_skipped(tmp_path, vault):
    plugin_dir = tmp_path / "broken_plugin"
    plugin_dir.mkdir()
    (plugin_dir / "__init__.py").write_text(
        "def register(api):\n    raise RuntimeError('broken sample plugin')\n",
        encoding="utf-8",
    )
    good_dir = tmp_path / "good_plugin"
    good_dir.mkdir()
    (good_dir / "__init__.py").write_text(
        "def register(api):\n"
        "    api.add_widget({'id': 'good-widget', 'title': 'Good Widget', 'kind': 'stat'})\n",
        encoding="utf-8",
    )
    messages = []
    registry = build_registry(
        vault, log=messages.append, plugins_dir=tmp_path,
        enabled_plugins=["broken_plugin", "missing_plugin", "good_plugin"],
    )
    ids = [w["id"] for w in registry.widgets()]
    assert "good-widget" in ids
    assert "good-widget" not in [w["id"] for w in registry.widgets() if w.get("plugin") != "good_plugin"]
    assert [p["id"] for p in registry.plugins] == ["good_plugin"]
    assert any("broken_plugin" in m for m in messages)
    assert any("missing_plugin" in m for m in messages)
    # Built-in entries stay intact after plugin failures.
    assert "dashboard" in [item["id"] for item in registry.nav_items()]
    # Discovery ignores private/cache folders.
    assert discover_plugins(tmp_path) == sorted([plugin_dir, good_dir])


def test_dashboard_layout_is_saved_per_profile_and_validated(build_client):
    client, _ = build_client()
    client.post("/api/profile", json={"name": "Sample User"},
                headers={"X-Requested-With": "AayDocCapioWeb"})
    prefs = client.get("/api/preferences").json()
    assert prefs["dashboard"] is None

    layout = {
        "widgets": [
            {"id": "client-count", "w": 99, "h": -2, "order": 2, "hidden": False},
            {"id": "sample-notice", "w": 2, "h": 3, "order": 0, "hidden": True},
            {"id": "client-count", "w": 1, "h": 1, "order": 5, "hidden": False},
        ]
    }
    saved = client.put(
        "/api/preferences", json={"dashboard": layout},
        headers={"X-Requested-With": "AayDocCapioWeb"},
    )
    assert saved.status_code == 200
    widgets = saved.json()["dashboard"]["widgets"]
    assert [w["id"] for w in widgets] == ["client-count", "sample-notice"]
    assert widgets[0]["w"] == 3 and widgets[0]["h"] == 1
    assert widgets[1]["hidden"] is True and widgets[1]["h"] == 3

    fetched = client.get("/api/preferences").json()
    assert fetched["dashboard"] == saved.json()["dashboard"]

    # Saving a theme alone keeps the saved layout.
    themed = client.put(
        "/api/preferences", json={"theme": "dark"},
        headers={"X-Requested-With": "AayDocCapioWeb"},
    )
    assert themed.status_code == 200
    assert themed.json()["theme"] == "dark"
    assert themed.json()["dashboard"] == saved.json()["dashboard"]

    # Invalid shapes are rejected with a plain message.
    for bad in ({"widgets": "not-a-list"}, {"widgets": ["not-a-dict"]}, "not-a-dict"):
        response = client.put(
            "/api/preferences", json={"dashboard": bad},
            headers={"X-Requested-With": "AayDocCapioWeb"},
        )
        assert response.status_code in (400, 422)

    # A second profile keeps its own layout.
    other = build_client()[0]
    other.post("/api/profile", json={"name": "Second Sample User"},
               headers={"X-Requested-With": "AayDocCapioWeb"})
    assert other.get("/api/preferences").json()["dashboard"] is None
    other.put(
        "/api/preferences",
        json={"dashboard": {"widgets": [{"id": "queue-status", "w": 1, "h": 2, "order": 0, "hidden": False}]}},
        headers={"X-Requested-With": "AayDocCapioWeb"},
    )
    assert other.get("/api/preferences").json()["dashboard"]["widgets"][0]["id"] == "queue-status"
    # First profile is unchanged.
    assert client.get("/api/preferences").json()["dashboard"]["widgets"][0]["id"] == "client-count"
