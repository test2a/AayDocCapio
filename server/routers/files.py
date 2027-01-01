# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Documents / downloaded files API for the web interface (F-74 Phase 2)."""

from __future__ import annotations

import mimetypes
import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from config import _default_download_dir
from core.files import (
    FileAccessError,
    client_folders,
    convert_file,
    create_zip,
    download_file,
    list_files,
    list_folders,
)
from server.app import AppContext
from server.auth import SESSION_COOKIE, Session

router = APIRouter(prefix="/api/files", tags=["files"])


class ConvertBody(BaseModel):
    client_id: str = ""
    folder: str = ""
    path: str = ""


def _ctx(request: Request) -> AppContext:
    ctx = getattr(request.app.state, "ctx", None)
    if ctx is None:
        raise HTTPException(status_code=500, detail="Server context is not available.")
    return ctx


def require_auth_dep(request: Request, response: Response) -> Session:
    ctx = _ctx(request)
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


def _download_root(vault) -> str:
    configured = str(vault.get_setting("download_root_dir", "") or "").strip()
    return configured or _default_download_dir()


def _find_client(vault, client_id: str) -> dict[str, Any] | None:
    for client in vault.get_all_assessees():
        if str(client.get("id") or "") == str(client_id or ""):
            return client
    return None


def _require_client(ctx: AppContext, client_id: str) -> dict[str, Any]:
    client = _find_client(ctx.vault, client_id)
    if client is None:
        raise HTTPException(status_code=404, detail="Client not found.")
    return client


class _CleanupFile:
    def __init__(self, path: str):
        self.path = path

    async def __call__(self) -> None:
        try:
            os.unlink(self.path)
        except OSError:
            pass


@router.get("/folders")
def files_folders(request: Request, response: Response, client_id: str = "",
                  _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    client = _require_client(ctx, client_id)
    root = _download_root(ctx.vault)
    return {
        "client_id": str(client.get("id") or ""),
        "root_configured": bool(root),
        "folders": list_folders(root, client),
    }


@router.get("/list")
def files_list(request: Request, response: Response, client_id: str = "",
               folder: str = "", _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    client = _require_client(ctx, client_id)
    root = _download_root(ctx.vault)
    try:
        return list_files(root, client, folder)
    except FileAccessError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.get("/download")
def files_download(request: Request, response: Response, client_id: str = "",
                   folder: str = "", path: str = "",
                   _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    client = _require_client(ctx, client_id)
    root = _download_root(ctx.vault)
    try:
        target = download_file(root, client, folder, path)
    except FileAccessError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    media_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    return FileResponse(target, filename=target.name, media_type=media_type)


@router.get("/zip")
def files_zip(request: Request, response: Response, client_id: str = "",
              folder: str = "", _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    client = _require_client(ctx, client_id)
    root = _download_root(ctx.vault)
    try:
        tmp_path, filename = create_zip(root, client, folder)
    except FileAccessError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except Exception:
        raise HTTPException(status_code=500, detail="Could not build the zip file.") from None
    return FileResponse(
        tmp_path,
        filename=filename,
        media_type="application/zip",
        background=BackgroundTask(_CleanupFile(tmp_path)),
    )


@router.post("/convert")
def files_convert(body: ConvertBody, request: Request, response: Response,
                  _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    client = _require_client(ctx, body.client_id)
    root = _download_root(ctx.vault)

    def _log(message: str) -> None:
        if ctx.log:
            try:
                ctx.log(f"[WebFiles] {message}")
            except Exception:
                pass

    try:
        created = convert_file(root, client, body.folder, body.path, log=_log)
    except FileAccessError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except PermissionError:
        raise HTTPException(
            status_code=400,
            detail="The converted file could not be saved because it is open in another program.",
        ) from None
    except Exception as exc:
        _log(f"[Warning] Conversion failed: {type(exc).__name__}")
        raise HTTPException(
            status_code=400,
            detail="This file could not be converted. Check that it is a valid downloaded file.",
        ) from None
    try:
        files = list_files(root, client, body.folder)["files"]
    except FileAccessError:
        files = []
    return {
        "ok": True,
        "message": f"Converted {body.path} to {', '.join(created)}.",
        "created": created,
        "files": files,
    }
