# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Download job API + SSE events for the web interface (F-74 Phase 1)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from config import _app_dir, _bundled_dir, _default_download_dir
from core.years import ay_json_path, load_ay_list
from server.app import AppContext
from server.auth import SESSION_COOKIE, Session
from automation.batch_handlers import DOC_TYPE_LABELS, HANDLERS
from core.automation_gate import AUTOMATION_GATE

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


class CreateJobBody(BaseModel):
    client_ids: list[str] = Field(default_factory=list)
    years: list[str] = Field(default_factory=list)
    doc_types: list[str] = Field(default_factory=list)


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


def _require_jobs(ctx: AppContext):
    jobs = getattr(ctx, "jobs", None)
    if jobs is None:
        raise HTTPException(status_code=503, detail="The download service is not available yet.")
    return jobs


def _output_dir(vault) -> str:
    configured = str(vault.get_setting("download_root_dir", "") or "").strip()
    return configured or _default_download_dir()


def _doc_type_options() -> list[dict[str, str]]:
    order = [
        "26as", "request_ais", "ais_tis", "filed_returns", "filed_forms",
        "challans", "tds_challans", "e_proceedings", "gst_proceedings",
    ]
    items = []
    seen = set()
    for key in order:
        label = DOC_TYPE_LABELS.get(key)
        if label:
            items.append({"id": key, "label": label})
            seen.add(key)
    for key, label in DOC_TYPE_LABELS.items():
        if key not in seen:
            items.append({"id": key, "label": label})
    return items


def _year_options() -> list[str]:
    entries = load_ay_list(ay_json_path(_app_dir(), _bundled_dir()))
    return [e["label"] for e in entries if e.get("enabled", True) and e.get("label")]


def _mask_pan(pan: str) -> str:
    pan = str(pan or "")
    return pan[:3] + "XXXXXXX" if len(pan) >= 3 else "UNKNOWN"


def _validate_job_request(ctx: AppContext, body: CreateJobBody) -> tuple[list[dict], list[str], list[dict]]:
    client_ids = [str(x).strip() for x in (body.client_ids or []) if str(x).strip()]
    year_labels = [str(x).strip() for x in (body.years or []) if str(x).strip()]
    doc_types = [str(x).strip() for x in (body.doc_types or []) if str(x).strip()]
    if not client_ids:
        raise HTTPException(status_code=400, detail="Select at least one client.")
    if not year_labels:
        raise HTTPException(status_code=400, detail="Select at least one year.")
    if not doc_types:
        raise HTTPException(status_code=400, detail="Select at least one document type.")

    known_clients = {str(c.get("id")): c for c in ctx.vault.get_all_assessees()}
    selected_clients = []
    for cid in client_ids:
        client = known_clients.get(cid)
        if client is None:
            raise HTTPException(status_code=400, detail="One of the selected clients could not be found.")
        selected_clients.append(client)

    valid_years = set(_year_options())
    for label in year_labels:
        if label not in valid_years:
            raise HTTPException(status_code=400, detail="One of the selected years is not available.")

    doc_type_options = {d["id"]: d for d in _doc_type_options()}
    selected_doc_types = []
    for key in doc_types:
        if key not in HANDLERS or key not in doc_type_options:
            raise HTTPException(status_code=400, detail="One of the selected document types is not available.")
        selected_doc_types.append(doc_type_options[key])

    selected_keys = [d["id"] for d in selected_doc_types]
    if "gst_proceedings" in selected_keys and len(selected_keys) > 1:
        raise HTTPException(
            status_code=400,
            detail="Download GST documents in a separate job from other document types.",
        )
    if selected_keys == ["gst_proceedings"]:
        for client in selected_clients:
            if "GST" not in ctx.vault.credential_sources(client):
                raise HTTPException(
                    status_code=400,
                    detail="Select clients with saved GST credentials for GST downloads.",
                )
    if selected_keys == ["tds_challans"]:
        for client in selected_clients:
            if "TDS" not in ctx.vault.credential_sources(client):
                raise HTTPException(
                    status_code=400,
                    detail="Select clients with saved TDS credentials for TDS downloads.",
                )

    return selected_clients, year_labels, selected_doc_types


@router.get("/options")
def job_options(request: Request, response: Response, _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    busy = AUTOMATION_GATE.busy
    return {
        "years": _year_options(),
        "doc_types": _doc_type_options(),
        "output_dir": _output_dir(ctx.vault),
        "gate_busy": busy,
        "gate_message": AUTOMATION_GATE.busy_message("web") if busy else "",
    }


@router.post("", status_code=201)
def create_job(body: CreateJobBody, request: Request, response: Response,
               _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    jobs = _require_jobs(ctx)
    clients, year_labels, selected_doc_types = _validate_job_request(ctx, body)

    rows = []
    for client in clients:
        cid = str(client.get("id") or "")
        name = str(client.get("name") or "")
        pan_masked = _mask_pan(str(client.get("pan") or ""))
        for year_label in year_labels:
            rows.append({
                "id": f"{cid}::{year_label}",
                "client_id": cid,
                "name": name,
                "pan_masked": pan_masked,
                "year_label": year_label,
                "status": "Waiting",
                "terminal": False,
            })

    job = jobs.submit(
        kind="download",
        params={
            "client_ids": [str(c.get("id") or "") for c in clients],
            "year_labels": list(year_labels),
            "doc_types": [d["id"] for d in selected_doc_types],
        },
        rows=rows,
        year_labels=list(year_labels),
        doc_types=selected_doc_types,
        output_dir=_output_dir(ctx.vault),
        message="Waiting to start.",
    )
    return {"job": job}


@router.get("")
def list_jobs(request: Request, response: Response, limit: int = 20,
              _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    jobs = _require_jobs(ctx)
    return {"jobs": jobs.list_jobs(limit=limit)}


@router.get("/{job_id}")
def get_job(job_id: str, request: Request, response: Response,
            _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    jobs = _require_jobs(ctx)
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return {"job": job}


@router.post("/{job_id}/stop")
def stop_job(job_id: str, request: Request, response: Response,
             _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    jobs = _require_jobs(ctx)
    job = jobs.stop(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return {"job": job}


def _sse_frame(data: dict[str, Any], event_id: int | None = None) -> str:
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"data: {json.dumps(data, separators=(',', ':'))}")
    return "\n".join(lines) + "\n\n"


@router.get("/{job_id}/events")
async def job_events(job_id: str, request: Request, response: Response,
                     since: int | None = None,
                     _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    jobs = _require_jobs(ctx)
    if jobs.get(job_id, include_logs=False) is None:
        raise HTTPException(status_code=404, detail="Job not found.")

    last_event_id = request.headers.get("last-event-id")
    cursor = since
    if cursor is None and last_event_id is not None:
        try:
            cursor = int(last_event_id)
        except ValueError:
            cursor = None

    async def stream():
        nonlocal cursor
        snapshot, events, terminal = jobs.replay(job_id, cursor)
        if snapshot is not None:
            seq = int(snapshot.get("seq") or 0)
            cursor = seq
            yield _sse_frame({"type": "snapshot", "seq": seq, "job": snapshot}, event_id=seq)
            terminal = str(snapshot.get("status")) in ("completed", "stopped", "failed")
        else:
            for event in events:
                seq = int(event.get("seq") or 0)
                cursor = max(cursor or 0, seq)
                yield _sse_frame(event, event_id=seq)
        while not terminal:
            if await request.is_disconnected():
                return
            events, stats = await asyncio.to_thread(jobs.wait_events, job_id, cursor or 0, 10.0)
            if not events:
                yield ": keep-alive\n\n"
                terminal = bool(stats.get("terminal"))
                continue
            for event in events:
                seq = int(event.get("seq") or 0)
                cursor = max(cursor or 0, seq)
                yield _sse_frame(event, event_id=seq)
            terminal = bool(stats.get("terminal"))
        # Final safety snapshot if disconnected check missed? no.

    headers = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(stream(), media_type="text/event-stream", headers=headers)
