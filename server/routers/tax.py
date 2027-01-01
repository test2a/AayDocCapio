# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Income Tax and TDS workspace API for the web interface (F-74 Phase 3)."""

from __future__ import annotations

import mimetypes
import os
from pathlib import Path, PureWindowsPath
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from automation.challan_index import (
    format_size,
    format_timestamp,
    scan_saved_challans,
)
from core.files import _is_link_like
from server.auth import Session
from server.routers._deps import (
    client_display_map,
    download_root,
    get_ctx,
    require_auth_dep,
)

router = APIRouter(tags=["tax"])

_NOT_FOUND_DETAIL = "That challan file was not found."
_NOT_ALLOWED_DETAIL = "That file is not allowed."


def _text(value: Any) -> str:
    """Plain string for a stored value; empty string when missing."""
    if value is None:
        return ""
    return str(value)


def _lookup_challan_target(
    root_path: Path, parts: list[str]
) -> tuple[Path | None, bool]:
    """Walk ``parts`` under ``root_path`` without following links.

    Returns ``(target, unsafe)``. ``unsafe`` is True when a path component is
    a symlink/junction; ``target`` is None when a component does not exist.
    """
    current = root_path
    for part in parts:
        current = current / part
        if not os.path.lexists(current):
            return None, False
        if _is_link_like(current):
            return None, True
    return current, False


def _safe_relative_path(root: str, path: str) -> str | None:
    """Return a safe forward-slash relative path under ``root``, or None."""
    if not root or not path or not isinstance(path, str) or "\x00" in path:
        return None
    try:
        root_abs = os.path.abspath(root)
        path_abs = os.path.abspath(path)
        rel = os.path.relpath(path_abs, root_abs)
    except (OSError, ValueError):
        return None
    if not rel or rel == ".":
        return None
    if os.path.isabs(rel):
        return None
    rel_posix = rel.replace(os.sep, "/")
    if os.altsep:
        rel_posix = rel_posix.replace(os.altsep, "/")
    parts = rel_posix.split("/")
    if not parts or any(part in ("", ".", "..") for part in parts):
        return None
    root_path = Path(root_abs)
    target, unsafe = _lookup_challan_target(root_path, parts)
    if target is None or unsafe or not target.is_file():
        return None
    try:
        resolved_root = root_path.resolve()
        resolved_target = target.resolve()
    except OSError:
        return None
    if resolved_target != resolved_root and resolved_root not in resolved_target.parents:
        return None
    return rel_posix


def _parse_download_path(value: str) -> list[str] | None:
    """Validate a client-supplied challan relative path."""
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        return None
    text = value.replace("\\", "/")
    if text.startswith("/"):
        return None
    win = PureWindowsPath(text)
    if win.is_absolute() or win.drive or win.root:
        return None
    parts = text.split("/")
    if not parts or any(part in ("", ".", "..") for part in parts):
        return None
    if any(":" in part for part in parts):
        return None
    return parts


@router.get("/api/income-tax/return-status")
def income_tax_return_status(
    request: Request,
    year: str = "",
    _session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    try:
        history = ctx.vault.get_return_status_all()
    except Exception:
        history = {}
    if not isinstance(history, dict):
        history = {}

    clients_by_pan: dict[str, dict[str, Any]] = {}
    for client in ctx.vault.get_all_assessees():
        if not isinstance(client, dict):
            continue
        pan_key = _text(client.get("pan")).strip().upper()
        if pan_key and pan_key not in clients_by_pan:
            clients_by_pan[pan_key] = client

    years: set[str] = set()
    all_rows: list[dict[str, Any]] = []
    for pan, ay_map in history.items():
        if not isinstance(pan, str) or not isinstance(ay_map, dict):
            continue
        pan_text = pan.strip()
        client = clients_by_pan.get(pan_text.upper())
        for ay_label, entry in ay_map.items():
            if not isinstance(ay_label, str) or not isinstance(entry, dict):
                continue
            years.add(ay_label)
            all_rows.append({
                "pan": pan_text,
                "client_id": _text(client.get("id")) if client else "",
                "name": _text(client.get("name")) if client else "",
                "year": ay_label,
                "status": _text(entry.get("status")),
                "status_date": _text(entry.get("status_date")),
                "filing_date": _text(entry.get("filing_date")),
                "ack_no": _text(entry.get("ack_no")),
                "section": _text(entry.get("section")),
                "revised_section": _text(entry.get("revised_section")),
                "refund_status": _text(entry.get("refund_status")),
            })

    sorted_years = sorted(years, reverse=True)
    year_filter = (year or "").strip()
    if year_filter:
        rows = [row for row in all_rows if row["year"] == year_filter]
    else:
        rows = all_rows
    rows.sort(key=lambda row: (row["year"], row["pan"]), reverse=True)
    return {"years": sorted_years, "rows": rows}


def _challan_list(
    request: Request,
    doc_type: str,
    download_path: str,
    year: str,
    client_id: str,
) -> dict[str, Any]:
    ctx = get_ctx(request)
    root = download_root(ctx.vault)
    if not root or not os.path.isdir(root):
        return {"challans": []}

    records = scan_saved_challans(root, ctx.vault.get_all_assessees())
    display_map = client_display_map(ctx.vault)
    year_filter = (year or "").strip()
    client_filter = (client_id or "").strip()

    challans: list[dict[str, Any]] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        if _text(record.get("doc_type")) != doc_type:
            continue
        rel = _safe_relative_path(root, _text(record.get("path")))
        if rel is None:
            continue
        identity = _text(record.get("client_id")).strip().upper()
        vault_client = display_map.get(identity) if identity else None
        if isinstance(vault_client, dict):
            mapped_id = _text(vault_client.get("id"))
            mapped_name = _text(vault_client.get("name"))
        else:
            mapped_id = ""
            mapped_name = ""
        if client_filter and mapped_id != client_filter:
            continue
        rec_year = _text(record.get("year"))
        if year_filter and rec_year != year_filter:
            continue
        filename = _text(record.get("filename")) or rel.rsplit("/", 1)[-1]
        client_name = mapped_name or _text(record.get("client_name"))
        challans.append({
            "id": rel,
            "filename": filename,
            "client_id": mapped_id,
            "client_label": _text(record.get("client_label")),
            "client_name": client_name,
            "year": rec_year,
            "status": _text(record.get("status")),
            "doc_type": _text(record.get("doc_type")),
            "payment_type": _text(record.get("payment_type")),
            "size_label": format_size(record.get("size", 0)),
            "modified": format_timestamp(record.get("mtime")),
            "download_url": f"{download_path}?path={quote(rel, safe='/')}",
        })
    return {"challans": challans}


def _download_challan(
    request: Request,
    path: str,
    doc_type: str,
) -> FileResponse:
    ctx = get_ctx(request)
    root = download_root(ctx.vault)
    if not root or not os.path.isdir(root):
        raise HTTPException(status_code=404, detail=_NOT_FOUND_DETAIL)

    parts = _parse_download_path(path)
    if parts is None:
        raise HTTPException(status_code=400, detail=_NOT_ALLOWED_DETAIL)
    rel = "/".join(parts)

    root_path = Path(os.path.abspath(root))
    target, unsafe = _lookup_challan_target(root_path, parts)
    if unsafe:
        raise HTTPException(status_code=400, detail=_NOT_ALLOWED_DETAIL)
    if target is None or not target.is_file():
        raise HTTPException(status_code=404, detail=_NOT_FOUND_DETAIL)
    try:
        resolved_root = root_path.resolve()
        resolved_target = target.resolve()
    except OSError:
        raise HTTPException(status_code=404, detail=_NOT_FOUND_DETAIL) from None
    if resolved_target != resolved_root and resolved_root not in resolved_target.parents:
        raise HTTPException(status_code=400, detail=_NOT_ALLOWED_DETAIL)

    # Whitelist: only a file the challan index currently recognises for this
    # doc type (inside a client's download folder) may be downloaded.
    allowed = False
    for record in scan_saved_challans(root, ctx.vault.get_all_assessees()):
        if not isinstance(record, dict):
            continue
        if _text(record.get("doc_type")) != doc_type:
            continue
        if _safe_relative_path(root, _text(record.get("path"))) == rel:
            allowed = True
            break
    if not allowed:
        raise HTTPException(status_code=404, detail=_NOT_FOUND_DETAIL)

    media_type = (
        mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    )
    return FileResponse(
        target,
        filename=target.name,
        media_type=media_type,
        content_disposition_type="attachment",
    )


@router.get("/api/income-tax/challans")
def income_tax_challans(
    request: Request,
    year: str = "",
    client_id: str = "",
    _session: Session = Depends(require_auth_dep),
):
    return _challan_list(
        request,
        "Income Tax",
        "/api/income-tax/challans/download",
        year,
        client_id,
    )


@router.get("/api/tds/challans")
def tds_challans(
    request: Request,
    year: str = "",
    client_id: str = "",
    _session: Session = Depends(require_auth_dep),
):
    return _challan_list(
        request,
        "TDS/TCS",
        "/api/tds/challans/download",
        year,
        client_id,
    )


@router.get("/api/income-tax/challans/download")
def income_tax_challan_download(
    request: Request,
    path: str = "",
    _session: Session = Depends(require_auth_dep),
):
    return _download_challan(request, path, "Income Tax")


@router.get("/api/tds/challans/download")
def tds_challan_download(
    request: Request,
    path: str = "",
    _session: Session = Depends(require_auth_dep),
):
    return _download_challan(request, path, "TDS/TCS")
