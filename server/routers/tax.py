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
from pydantic import BaseModel, Field

from automation.challan_index import (
    format_size,
    format_timestamp,
    scan_saved_challans,
)
from config import _app_dir, _bundled_dir
from core.files import _is_link_like
from core.years import ay_json_path, load_ay_list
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


class ReturnStatusCheckBody(BaseModel):
    client_ids: list[str] = Field(default_factory=list)
    year: str = ""


def _mask_pan(pan: str) -> str:
    pan = str(pan or "")
    return pan[:3] + "XXXXXXX" if len(pan) >= 3 else "UNKNOWN"


def _return_status_year_options() -> list[dict[str, str]]:
    entries = load_ay_list(ay_json_path(_app_dir(), _bundled_dir()))
    options: list[dict[str, str]] = []
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("enabled", True):
            continue
        year = entry.get("year") if isinstance(entry.get("year"), dict) else {}
        ay = _text(year.get("AY")).strip()
        if not ay:
            continue
        label = _text(entry.get("label")).strip() or f"AY {ay}"
        options.append({"value": ay, "label": label})
    return options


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
                "filed": bool(entry.get("filed")) if entry.get("filed") is not None else None,
                "revised": bool(entry.get("revised")) if entry.get("revised") is not None else None,
                "rectified": bool(entry.get("rectified")) if entry.get("rectified") is not None else None,
                "e_verified": bool(entry.get("e_verified")) if entry.get("e_verified") is not None else None,
                "processed": bool(entry.get("processed")) if entry.get("processed") is not None else None,
                "everify_pending": (
                    bool(entry.get("everify_pending"))
                    if entry.get("everify_pending") is not None
                    else None
                ),
            })

    sorted_years = sorted(years, reverse=True)
    year_filter = (year or "").strip()
    if year_filter:
        rows = [row for row in all_rows if row["year"] == year_filter]
    else:
        rows = all_rows
    rows.sort(key=lambda row: (row["year"], row["pan"]), reverse=True)
    return {
        "years": sorted_years,
        "year_options": _return_status_year_options(),
        "rows": rows,
    }


@router.post("/api/income-tax/return-status/check", status_code=201)
def income_tax_return_status_check(
    body: ReturnStatusCheckBody,
    request: Request,
    _session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    jobs = getattr(ctx, "jobs", None)
    if jobs is None:
        raise HTTPException(
            status_code=503,
            detail="The job service is not available yet.",
        )

    year = _text(body.year).strip()
    year_options = {item["value"] for item in _return_status_year_options()}
    if not year or year not in year_options:
        raise HTTPException(
            status_code=400, detail="Choose an available assessment year."
        )

    client_ids = [str(cid).strip() for cid in (body.client_ids or []) if str(cid).strip()]
    if not client_ids:
        raise HTTPException(status_code=400, detail="Select at least one client.")
    known = {str(c.get("id") or ""): c for c in ctx.vault.get_all_assessees()}
    selected = []
    for cid in client_ids:
        client = known.get(cid)
        if client is None:
            raise HTTPException(
                status_code=400,
                detail="One of the selected clients could not be found.",
            )
        if "Income Tax" not in ctx.vault.credential_sources(client):
            raise HTTPException(
                status_code=400,
                detail="Select clients with saved Income Tax credentials.",
            )
        selected.append(client)

    rows = []
    for client in selected:
        cid = str(client.get("id") or "")
        rows.append({
            "id": f"{cid}::{year}",
            "client_id": cid,
            "name": _text(client.get("name")),
            "pan_masked": _mask_pan(_text(client.get("pan"))),
            "year_label": year,
            "status": "Waiting",
            "terminal": False,
        })

    job = jobs.submit(
        kind="return_status",
        params={
            "client_ids": [str(c.get("id") or "") for c in selected],
            "year": year,
        },
        rows=rows,
        year_labels=[year],
        doc_types=[{"id": "return_status", "label": "Return Status"}],
        message="Waiting to check return status.",
    )
    return {"job": job}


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
