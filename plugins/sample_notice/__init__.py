# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sample F-74 plugin: adds a Dashboard widget and a plugin page.

Enable it by adding ``sample_notice`` to the ``web_plugins`` vault setting
(comma-separated string or list). It registers a nav entry, a dashboard widget
fed by its own API endpoint, and the endpoint itself. No core frontend file
needs changing: the web app renders any registry widget whose manifest has a
``dataEndpoint`` with the generic widget renderer.
"""

from __future__ import annotations

from fastapi import APIRouter, Request

PLUGIN = {
    "name": "Sample Notice",
    "description": "Example plugin showing a notice widget and page.",
}

router = APIRouter(prefix="/api/plugins/sample_notice", tags=["plugins"])


@router.get("/notice")
def sample_notice(request: Request):
    vault = getattr(request.app.state.ctx, "vault", None)
    client_count = 0
    if vault is not None:
        try:
            client_count = len(vault.get_all_assessees())
        except Exception:
            client_count = 0
    return {
        "title": "Sample notice",
        "markdown": (
            "This card was added by the sample plugin in the plugins folder. "
            f"The vault currently has {client_count} "
            f"{'client' if client_count == 1 else 'clients'}. "
            "Disable the plugin in the web_plugins server setting to remove it."
        ),
        "items": [
            "Plugins can add a navigation page, dashboard widgets and API endpoints.",
            "Turn this plugin on or off without rebuilding the web interface.",
        ],
    }


def register(api) -> None:
    api.add_router(router)
    api.add_nav({
        "id": "sample-notice",
        "label": "Sample Notice",
        "path": "/sample-notice",
        "icon": "file-text",
        "available": True,
        "dataEndpoint": "/api/plugins/sample_notice/notice",
    })
    api.add_widget({
        "id": "sample-plugin-notice",
        "title": "Sample plugin notice",
        "description": "Added by the sample plugin in the plugins folder.",
        "kind": "markdown",
        "dataEndpoint": "/api/plugins/sample_notice/notice",
        "defaultSize": {"w": 3, "h": 2},
        "minSize": {"w": 2, "h": 1},
        "order": 50,
    })
