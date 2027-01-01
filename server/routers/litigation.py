# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Litigation & Drafting workspace API (F-74 Phase 3)."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from core.litigation.store import LitigationStore
from server.auth import Session
from server.routers._deps import get_ctx, require_auth_dep

router = APIRouter(prefix="/api/litigation", tags=["litigation"])


class MatterInput(BaseModel):
    client_pan: str = ""
    client_name: str = ""
    title: str = ""
    description: str = ""


class HearingInput(BaseModel):
    case_uid: str = ""
    date_label: str = ""


class NoteInput(BaseModel):
    case_uid: str = ""
    note: str = ""


@router.get("")
def litigation_overview(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    return {
        "matters": [asdict(m) for m in store.matters()],
        "fees": [asdict(f) for f in store.fees()],
        "hearings": store.all_hearings(),
        "history": store.all_history(),
        "itat_cases": store.itat_cases(),
        "gstat_cases": store.gstat_cases(),
        "cestat_cases": store.cestat_cases(),
        "case_matter_map": store.case_matter_map(),
        "case_overrides": store.case_close_overrides(),
        "doc_overrides": store.doc_overrides(),
    }


@router.post("/matters", status_code=201)
def create_matter(
    body: MatterInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    title = (body.title or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="Enter a matter title.")
    client_name = (body.client_name or "").strip()
    client_pan = (body.client_pan or "").strip()
    if not client_name and not client_pan:
        raise HTTPException(status_code=400, detail="Choose a client for this matter.")
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    matter = store.add_matter(
        client_pan,
        client_name,
        title,
        description=body.description or "",
    )
    return {"matter": asdict(matter)}


@router.post("/hearings")
def add_hearing(
    body: HearingInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    case_uid = (body.case_uid or "").strip()
    date_label = (body.date_label or "").strip()
    if not case_uid or not date_label:
        raise HTTPException(status_code=400, detail="Enter a case and hearing date.")
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    store.add_hearing(case_uid, date_label)
    return {"hearings": store.hearings(case_uid)}


@router.post("/notes")
def add_note(
    body: NoteInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    case_uid = (body.case_uid or "").strip()
    note = (body.note or "").strip()
    if not case_uid or not note:
        raise HTTPException(status_code=400, detail="Enter a case and a note.")
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    store.add_history(case_uid, "note", note)
    return {"history": store.history(case_uid)}
