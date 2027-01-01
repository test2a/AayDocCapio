# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Navigation and dashboard widget registry for the web interface (F-74).

Phase 0 serves the built-in entries. Phase 4 adds server-side plugin modules
that register additional entries through this same structure.
"""

from __future__ import annotations

NAV_ITEMS = [
    {
        "id": "dashboard",
        "label": "Dashboard",
        "path": "/",
        "icon": "layout-dashboard",
        "available": True,
    },
    {
        "id": "clients",
        "label": "Clients",
        "path": "/clients",
        "icon": "users",
        "available": True,
    },
    {
        "id": "downloads",
        "label": "Downloads",
        "path": "/downloads",
        "icon": "download",
        "available": True,
    },
    {
        "id": "settings",
        "label": "Settings",
        "path": "/settings",
        "icon": "settings",
        "available": True,
    },
]

WIDGETS = [
    {
        "id": "client-count",
        "title": "Clients",
        "description": "Number of clients saved in the vault.",
        "kind": "stat",
        "defaultSize": {"w": 3, "h": 2},
        "minSize": {"w": 2, "h": 2},
        "order": 10,
    },
    {
        "id": "queue-status",
        "title": "Download queue",
        "description": "Active and queued download jobs.",
        "kind": "stat",
        "defaultSize": {"w": 3, "h": 2},
        "minSize": {"w": 2, "h": 2},
        "order": 20,
    },
    {
        "id": "server-status",
        "title": "Server",
        "description": "Web server status and reachable addresses.",
        "kind": "stat",
        "defaultSize": {"w": 4, "h": 2},
        "minSize": {"w": 3, "h": 2},
        "order": 30,
    },
    {
        "id": "sample-notice",
        "title": "Welcome",
        "description": "Getting-started note for this workspace.",
        "kind": "markdown",
        "defaultSize": {"w": 4, "h": 2},
        "minSize": {"w": 3, "h": 2},
        "order": 40,
    },
]


def get_nav_items() -> list[dict]:
    return [dict(item) for item in NAV_ITEMS]


def get_widgets() -> list[dict]:
    return [dict(item) for item in WIDGETS]


def get_registry() -> dict:
    return {"version": 1, "widgets": get_widgets()}
