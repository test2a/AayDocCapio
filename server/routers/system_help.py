# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Help manual and update-check API for the web interface (F-74)."""

from __future__ import annotations

import threading
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse

from server.auth import Session
from server.routers._deps import get_ctx, require_auth_dep
from version import __version__

router = APIRouter(tags=["help"])


def _manual_html(ctx) -> str:
    cached = getattr(ctx, "_user_manual_html", None)
    if isinstance(cached, str) and cached:
        return cached
    try:
        from ui.user_manual import _write_user_manual_html

        path = _write_user_manual_html()
        with open(path, "r", encoding="utf-8") as handle:
            html = handle.read()
    except Exception as exc:  # noqa: BLE001 - shown as a simple error page
        raise HTTPException(
            status_code=500,
            detail=f"The user manual could not be prepared: {exc}",
        ) from None
    setattr(ctx, "_user_manual_html", html)
    return html


@router.get("/api/help/manual")
def help_manual(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    html = _manual_html(ctx)
    return HTMLResponse(content=html, headers={"Cache-Control": "no-store"})


@router.get("/api/system/updates")
def system_updates(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    result: dict[str, Any] = {"tag": "", "url": ""}
    done = threading.Event()

    def callback(tag: str = "", url: str = "") -> None:
        result["tag"] = str(tag or "")
        result["url"] = str(url or "")
        done.set()

    try:
        from updater import check_for_update

        check_for_update(callback)
    except Exception:
        return {
            "current_version": __version__,
            "latest_version": "",
            "update_available": False,
            "release_url": "",
            "status": "unavailable",
            "message": "Could not check for updates right now.",
        }
    if not done.wait(12):
        return {
            "current_version": __version__,
            "latest_version": "",
            "update_available": False,
            "release_url": "",
            "status": "timeout",
            "message": "The update check is taking longer than expected. Try again later.",
        }
    tag = str(result.get("tag") or "")
    url = str(result.get("url") or "")
    if tag:
        return {
            "current_version": __version__,
            "latest_version": tag,
            "update_available": True,
            "release_url": url or "https://download.aaydoccapio.com/",
            "status": "available",
            "message": f"Version {tag} is available.",
        }
    return {
        "current_version": __version__,
        "latest_version": __version__,
        "update_available": False,
        "release_url": "",
        "status": "up_to_date",
        "message": "You are using the latest version.",
    }
