# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared dependencies for the Phase 3 workspace routers (F-74)."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request, Response

from config import _default_download_dir
from server.app import AppContext
from server.auth import SESSION_COOKIE, Session


def get_ctx(request: Request) -> AppContext:
    ctx = getattr(request.app.state, "ctx", None)
    if ctx is None:
        raise HTTPException(status_code=500, detail="Server context is not available.")
    return ctx


def require_auth_dep(request: Request, response: Response) -> Session:
    ctx = get_ctx(request)
    session = ctx.auth.get_session(request.cookies.get(SESSION_COOKIE))
    if session is None and ctx.auth.auth_mode == "open":
        session = ctx.auth.create_session()
        response.set_cookie(
            key=SESSION_COOKIE,
            value=ctx.auth.cookie_value(session.sid),
            max_age=7 * 24 * 60 * 60,
            httponly=True,
            samesite="strict",
            path="/",
        )
    if session is None:
        raise HTTPException(status_code=401, detail="Sign in required.")
    return session


def download_root(vault) -> str:
    configured = str(vault.get_setting("download_root_dir", "") or "").strip()
    return configured or _default_download_dir()


def find_client(vault, client_id: str) -> dict[str, Any] | None:
    target = str(client_id or "")
    if not target:
        return None
    for client in vault.get_all_assessees():
        if str(client.get("id") or "") == target:
            return client
    return None


def require_client(vault, client_id: str) -> dict[str, Any]:
    client = find_client(vault, client_id)
    if client is None:
        raise HTTPException(status_code=404, detail="Client not found.")
    return client


def client_display_map(vault) -> dict[str, dict[str, Any]]:
    """Map normalised PAN/TAN/GST/TDS identities to their vault client."""
    out: dict[str, dict[str, Any]] = {}
    for client in vault.get_all_assessees():
        for field in ("pan", "tds_username", "gst_username", "tan"):
            key = str(client.get(field) or "").strip().upper()
            if key and key not in out:
                out[key] = client
    return out
