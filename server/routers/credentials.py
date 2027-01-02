# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wrong-credentials list, notification stream and import/export API (F-76).

Every endpoint is session-gated like the rest of the web workspace. Responses
never include stored passwords or dates of birth; the export carries a blank
``New Password`` column instead.
"""

from __future__ import annotations

import asyncio
import datetime
import json
import queue
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from core import credential_events
from core.credential_health import clear_credential_flags, normalise_portal
from core.credential_import import (
    CredentialImportError,
    build_wrong_rows,
    export_bytes,
    import_credentials,
    wrong_list_items,
)
from server.auth import Session
from server.routers._deps import require_auth_dep

router = APIRouter(prefix="/api/credentials", tags=["credentials"])

CSV_MEDIA_TYPE = "text/csv; charset=utf-8"
XLSX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
_MAX_IMPORT_BYTES = 10 * 1024 * 1024


class ClearEntry(BaseModel):
    client_id: str = ""
    client_key: str = ""
    portal: str | None = None


class ClearBody(BaseModel):
    entries: list[ClearEntry] = Field(default_factory=list)


def _vault(request: Request):
    ctx = getattr(request.app.state, "ctx", None)
    if ctx is None:
        raise HTTPException(status_code=500, detail="Server context is not available.")
    return ctx.vault


def _sse_frame(data: dict[str, Any], event_id: int | None = None) -> str:
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"data: {json.dumps(data, separators=(',', ':'))}")
    return "\n".join(lines) + "\n\n"


@router.get("/wrong")
def wrong_credentials(
    request: Request,
    response: Response,
    _session: Session = Depends(require_auth_dep),
):
    vault = _vault(request)
    items = wrong_list_items(vault)
    return {
        "items": items,
        "count": len(items),
        "client_count": len({
            str(item.get("client_id") or item.get("client_key") or "")
            for item in items
        }),
    }


@router.post("/wrong/clear")
def clear_wrong_credentials(
    body: ClearBody,
    request: Request,
    response: Response,
    _session: Session = Depends(require_auth_dep),
):
    vault = _vault(request)
    entries = list(body.entries or [])
    if not entries:
        raise HTTPException(
            status_code=400,
            detail="Choose at least one wrong credential to clear.",
        )
    clients = vault.get_all_assessees()
    by_id = {str(c.get("id") or ""): c for c in clients}
    cleared = 0
    skipped: list[dict[str, Any]] = []
    for entry in entries:
        client_id = str(entry.client_id or "").strip()
        client_key = str(entry.client_key or "").strip()
        portal = entry.portal
        target: dict[str, Any] | str | None = None
        if client_id and client_id in by_id:
            target = by_id[client_id]
        elif client_key:
            target = client_key
        else:
            skipped.append({
                "client_id": client_id,
                "client_key": client_key,
                "portal": portal or "",
                "reason": "Client was not found.",
            })
            continue
        canonical = None
        if portal not in (None, ""):
            canonical = normalise_portal(portal)
            if not canonical:
                skipped.append({
                    "client_id": client_id,
                    "client_key": client_key,
                    "portal": str(portal),
                    "reason": "Unknown portal.",
                })
                continue
        try:
            ok = clear_credential_flags(vault, target, canonical)
        except Exception:
            ok = False
        if not ok:
            skipped.append({
                "client_id": client_id,
                "client_key": client_key,
                "portal": canonical or "",
                "reason": "Client was not found.",
            })
            continue
        cleared += 1
        row = target if isinstance(target, dict) else {}
        credential_events.publish({
            "type": "credential_cleared",
            "client_id": str(row.get("id") or client_id),
            "client_key": client_key or str(row.get("pan") or ""),
            "client_name": str(row.get("name") or ""),
            "portal": canonical or "",
            "portal_label": "",
        })
    return {"ok": True, "cleared": cleared, "skipped": skipped}


@router.get("/wrong/export")
def export_wrong_credentials(
    request: Request,
    response: Response,
    format: str = "csv",
    _session: Session = Depends(require_auth_dep),
):
    vault = _vault(request)
    kind = str(format or "csv").strip().lower()
    if kind not in ("csv", "xlsx"):
        raise HTTPException(
            status_code=400, detail="Unsupported export format. Use csv or xlsx."
        )
    rows = build_wrong_rows(vault)
    try:
        data = export_bytes(rows, kind)
    except (CredentialImportError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    filename = f"AayDocCapio-wrong-credentials-{stamp}.{kind}"
    media_type = CSV_MEDIA_TYPE if kind == "csv" else XLSX_MEDIA_TYPE
    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/wrong/import")
async def import_wrong_credentials(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    _session: Session = Depends(require_auth_dep),
):
    vault = _vault(request)
    filename = (file.filename or "").lower()
    if not (filename.endswith(".xlsx") or filename.endswith(".csv")):
        raise HTTPException(status_code=400, detail="Choose an .xlsx or .csv file.")
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        size += len(chunk)
        if size > _MAX_IMPORT_BYTES:
            raise HTTPException(
                status_code=400,
                detail="The file is too large to import (maximum 10 MB).",
            )
        chunks.append(chunk)
    data = b"".join(chunks)
    try:
        report = import_credentials(vault, data, filename)
    except CredentialImportError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Could not import that file. Use a CSV or XLSX wrong-credentials export.",
        ) from None
    updated = report.get("updated", [])
    unmatched = report.get("unmatched", [])
    invalid = report.get("invalid", [])
    if updated:
        credential_events.publish({
            "type": "credentials_imported",
            "updated": len(updated),
            "unmatched": len(unmatched),
            "invalid": len(invalid),
        })
    return {
        "updated": updated,
        "unmatched": unmatched,
        "invalid": invalid,
        "counts": {
            "updated": len(updated),
            "unmatched": len(unmatched),
            "invalid": len(invalid),
        },
    }


@router.get("/events")
async def credential_events_stream(
    request: Request,
    response: Response,
    _session: Session = Depends(require_auth_dep),
):
    last_event_id = request.headers.get("last-event-id")
    cursor: int | None = None
    if last_event_id is not None:
        try:
            cursor = int(last_event_id)
        except ValueError:
            cursor = None

    async def stream():
        subscriber = credential_events.subscribe()
        try:
            yield _sse_frame({
                "type": "hello",
                "revision": credential_events.revision(),
            })
            resume_from = cursor
            if resume_from is not None:
                for event in credential_events.recent(200):
                    revision = int(event.get("revision") or 0)
                    if revision > resume_from:
                        yield _sse_frame(event, event_id=revision)
                        resume_from = revision
            while True:
                if await request.is_disconnected():
                    return
                try:
                    event = await asyncio.to_thread(subscriber.get, True, 1.0)
                except queue.Empty:
                    yield ": keep-alive\n\n"
                    continue
                revision = event.get("revision")
                yield _sse_frame(event, event_id=revision)
        finally:
            credential_events.unsubscribe(subscriber)

    headers = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(
        stream(), media_type="text/event-stream", headers=headers
    )
