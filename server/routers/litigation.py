# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Litigation & Drafting workspace API (F-74 Phase 3 and UX refresh)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from core.litigation.adapters import collect_all
from core.litigation.model import (
    EVENT_KIND_LABELS,
    FEE_KINDS,
    FEE_STATUSES,
    MODULE_LABELS,
    matter_totals,
)
from core.litigation.store import LitigationStore
from server.auth import Session
from server.routers._deps import download_root, get_ctx, require_auth_dep

router = APIRouter(prefix="/api/litigation", tags=["litigation"])


class MatterInput(BaseModel):
    client_pan: str = ""
    client_name: str = ""
    title: str = ""
    description: str = ""


class MatterUpdate(BaseModel):
    client_pan: str | None = None
    client_name: str | None = None
    title: str | None = None
    description: str | None = None


class HearingInput(BaseModel):
    case_uid: str = ""
    date_label: str = ""


class NoteInput(BaseModel):
    case_uid: str = ""
    note: str = ""


class CaseStateInput(BaseModel):
    case_uid: str = ""
    closed: bool | None = None
    ignored: bool | None = None


class CaseRepliedInput(BaseModel):
    case_uid: str = ""


class EventIgnoreInput(BaseModel):
    event_uid: str = ""
    ignored: bool = True


class CaseLinkInput(BaseModel):
    case_uid: str = ""
    matter_id: str = ""


class FeeInput(BaseModel):
    matter_id: str = ""
    kind: str = "fee"
    label: str = ""
    amount: float = 0.0
    status: str = "outstanding"
    date: str = ""
    note: str = ""


class FeeUpdate(BaseModel):
    kind: str | None = None
    label: str | None = None
    amount: float | None = None
    status: str | None = None
    date: str | None = None
    note: str | None = None


def _iso(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return ""


def _collect(ctx):
    """Run every litigation adapter and return ``(cases, events)``."""
    store = LitigationStore(ctx.vault)
    try:
        cases, events = collect_all(
            download_root(ctx.vault),
            ctx.vault.get_all_assessees() or [],
            store,
            today=date.today(),
        )
    except Exception:
        cases, events = [], []
    return store, list(cases or []), list(events or [])


def _serialize_case(case) -> dict[str, Any]:
    is_open = (not bool(case.closed)) and case.status != "Closed"
    return {
        "uid": case.uid,
        "module": case.module,
        "module_label": MODULE_LABELS.get(case.module, case.module.upper()),
        "native_id": case.native_id,
        "client_pan": case.client_pan,
        "client_name": case.client_name,
        "title": case.title,
        "assessment_year": case.assessment_year,
        "status": case.status,
        "urgency": case.urgency,
        "case_type": case.case_type,
        "matter_id": case.matter_id,
        "closed": bool(case.closed),
        "replied": bool(case.replied),
        "ignored": bool(case.ignored),
        "issued": case.issued,
        "due": case.due,
        "issued_date": _iso(case.issued_date),
        "due_date": _iso(case.due_date),
        "limitation": case.limitation,
        "limitation_date": _iso(case.limitation_date),
        "has_limitation": bool(case.has_limitation),
        "is_open": is_open,
    }


def _serialize_event(event) -> dict[str, Any]:
    return {
        "eid": event.eid,
        "case_uid": event.case_uid,
        "module": event.module,
        "module_label": MODULE_LABELS.get(event.module, event.module.upper()),
        "kind": event.kind,
        "kind_label": EVENT_KIND_LABELS.get(event.kind, event.kind),
        "title": event.title,
        "date": _iso(event.date),
        "state": event.state,
        "urgency": event.urgency,
        "native_doc_id": event.native_doc_id,
        "visible": bool(event.visible),
    }


def _litigation_payload(ctx) -> dict[str, Any]:
    store, cases, events = _collect(ctx)
    matters = store.matters()
    fees = store.fees()
    serialized_cases = [_serialize_case(case) for case in cases]
    serialized_events = [_serialize_event(event) for event in events]

    today = date.today()
    horizon = today + timedelta(days=7)
    visible = [event for event in events if getattr(event, "visible", True)]
    dated = [event for event in visible if isinstance(event.date, date)]
    overdue = sum(1 for event in dated if event.date < today)
    due7 = sum(1 for event in dated if today <= event.date <= horizon)
    hearings = sum(
        1
        for event in dated
        if event.kind == "hearing" and event.date >= today
    )

    module_counts: dict[str, int] = {}
    for case in cases:
        module_counts[case.module] = module_counts.get(case.module, 0) + 1

    all_totals = matter_totals(fees)
    fee_totals: dict[str, dict[str, float]] = {}
    for matter in matters:
        fee_totals[matter.id] = matter_totals(
            [entry for entry in fees if entry.matter_id == matter.id]
        )

    kpis = {
        "total": len(cases),
        "open": sum(
            1 for case in cases
            if (not case.closed) and case.status != "Closed" and not case.ignored
        ),
        "overdue": overdue,
        "due7": due7,
        "hearing": hearings,
        "closed": sum(1 for case in cases if case.closed),
        "matters": len(matters),
        "linked_cases": sum(1 for case in cases if case.matter_id),
        "ignored": sum(1 for case in cases if case.ignored),
        "under_appeal": sum(1 for case in cases if case.case_type == "appeal"),
        "fee_outstanding": all_totals.get("outstanding", 0.0),
        "module_counts": module_counts,
    }
    breakdown = {
        "module_counts": module_counts,
        "under_appeal": kpis["under_appeal"],
        "matters": kpis["matters"],
        "ignored": kpis["ignored"],
        "linked_cases": kpis["linked_cases"],
    }
    return {
        "matters": [asdict(m) for m in matters],
        "fees": [asdict(f) for f in fees],
        "fee_totals": fee_totals,
        "all_fee_totals": all_totals,
        "hearings": store.all_hearings(),
        "history": store.all_history(),
        "itat_cases": store.itat_cases(),
        "gstat_cases": store.gstat_cases(),
        "cestat_cases": store.cestat_cases(),
        "case_matter_map": store.case_matter_map(),
        "case_overrides": store.case_close_overrides(),
        "doc_overrides": store.doc_overrides(),
        "cases": serialized_cases,
        "events": serialized_events,
        "kpis": kpis,
        "breakdown": breakdown,
        "module_labels": dict(MODULE_LABELS),
        "event_kind_labels": dict(EVENT_KIND_LABELS),
    }


def _require_case(cases, case_uid: str):
    for case in cases:
        if case.uid == case_uid:
            return case
    raise HTTPException(status_code=404, detail="That case was not found.")


@router.get("")
def litigation_overview(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    return _litigation_payload(ctx)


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


@router.put("/matters/{matter_id}")
def update_matter(
    matter_id: str,
    body: MatterUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    if store.matter(matter_id) is None:
        raise HTTPException(status_code=404, detail="That matter was not found.")
    fields: dict[str, Any] = {}
    if body.title is not None:
        title = body.title.strip()
        if not title:
            raise HTTPException(status_code=400, detail="Enter a matter title.")
        fields["title"] = title
    if body.client_pan is not None:
        fields["client_pan"] = body.client_pan.strip()
    if body.client_name is not None:
        fields["client_name"] = body.client_name.strip()
    if body.description is not None:
        fields["description"] = body.description
    if body.client_pan is not None or body.client_name is not None:
        merged_pan = fields.get("client_pan", store.matter(matter_id).client_pan)
        merged_name = fields.get("client_name", store.matter(matter_id).client_name)
        if not merged_pan and not merged_name:
            raise HTTPException(status_code=400, detail="Choose a client for this matter.")
    store.update_matter(matter_id, **fields)
    updated = store.matter(matter_id)
    return {"matter": asdict(updated) if updated is not None else None}


@router.delete("/matters/{matter_id}")
def delete_matter(
    matter_id: str,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    if store.matter(matter_id) is None:
        raise HTTPException(status_code=404, detail="That matter was not found.")
    store.delete_matter(matter_id)
    return {"ok": True}


@router.post("/fees", status_code=201)
def create_fee(
    body: FeeInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    matter_id = (body.matter_id or "").strip()
    if not matter_id or store.matter(matter_id) is None:
        raise HTTPException(status_code=404, detail="That matter was not found.")
    label = (body.label or "").strip()
    if not label:
        raise HTTPException(status_code=400, detail="Enter a fee description.")
    if body.kind not in FEE_KINDS:
        raise HTTPException(status_code=400, detail="Choose a valid fee kind.")
    if body.status not in FEE_STATUSES:
        raise HTTPException(status_code=400, detail="Choose a valid fee status.")
    try:
        amount = float(body.amount)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Enter a valid amount.") from None
    if amount < 0:
        raise HTTPException(status_code=400, detail="Enter a valid amount.")
    fee = store.add_fee(
        matter_id,
        body.kind,
        label,
        amount,
        body.status,
        date=(body.date or "").strip(),
        note=(body.note or "").strip(),
    )
    return {"fee": asdict(fee)}


@router.put("/fees/{fee_id}")
def update_fee(
    fee_id: str,
    body: FeeUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    if not any(fee.id == fee_id for fee in store.fees()):
        raise HTTPException(status_code=404, detail="That fee entry was not found.")
    fields: dict[str, Any] = {}
    if body.kind is not None:
        if body.kind not in FEE_KINDS:
            raise HTTPException(status_code=400, detail="Choose a valid fee kind.")
        fields["kind"] = body.kind
    if body.label is not None:
        label = body.label.strip()
        if not label:
            raise HTTPException(status_code=400, detail="Enter a fee description.")
        fields["label"] = label
    if body.amount is not None:
        try:
            amount = float(body.amount)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Enter a valid amount.") from None
        if amount < 0:
            raise HTTPException(status_code=400, detail="Enter a valid amount.")
        fields["amount"] = amount
    if body.status is not None:
        if body.status not in FEE_STATUSES:
            raise HTTPException(status_code=400, detail="Choose a valid fee status.")
        fields["status"] = body.status
    if body.date is not None:
        fields["date"] = body.date.strip()
    if body.note is not None:
        fields["note"] = body.note.strip()
    store.update_fee(fee_id, **fields)
    fee = next((entry for entry in store.fees() if entry.id == fee_id), None)
    return {"fee": asdict(fee) if fee is not None else None}


@router.delete("/fees/{fee_id}")
def delete_fee(
    fee_id: str,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    if not any(fee.id == fee_id for fee in store.fees()):
        raise HTTPException(status_code=404, detail="That fee entry was not found.")
    store.delete_fee(fee_id)
    return {"ok": True}


@router.post("/cases/state")
def set_case_state(
    body: CaseStateInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    case_uid = (body.case_uid or "").strip()
    if not case_uid:
        raise HTTPException(status_code=400, detail="Choose a case.")
    if body.closed is None and body.ignored is None:
        raise HTTPException(status_code=400, detail="Choose an action.")
    ctx = get_ctx(request)
    store, cases, _events = _collect(ctx)
    _require_case(cases, case_uid)
    if body.closed is not None:
        store.set_case_closed(case_uid, bool(body.closed))
    if body.ignored is not None:
        store.set_case_ignored(case_uid, bool(body.ignored))
    return {
        "ok": True,
        "case_uid": case_uid,
        "closed": store.case_closed(case_uid),
        "ignored": store.case_ignored(case_uid),
    }


@router.post("/cases/replied")
def mark_case_replied(
    body: CaseRepliedInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    case_uid = (body.case_uid or "").strip()
    if not case_uid:
        raise HTTPException(status_code=400, detail="Choose a case.")
    ctx = get_ctx(request)
    store, cases, events = _collect(ctx)
    _require_case(cases, case_uid)
    reply_events = [
        event for event in events
        if event.case_uid == case_uid
        and event.kind == "reply_due"
        and getattr(event, "visible", True)
        and event.native_doc_id
    ]
    if not reply_events:
        raise HTTPException(
            status_code=400,
            detail="There is no open reply deadline for this case.",
        )
    replied_by_uid = {
        f"{event.module}:{event.native_doc_id}": True
        for event in reply_events
    }
    changed = store.set_docs_replied(replied_by_uid)
    return {"ok": True, "case_uid": case_uid, "changed": int(changed or 0)}


@router.post("/events/ignore")
def ignore_event(
    body: EventIgnoreInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    event_uid = (body.event_uid or "").strip()
    if not event_uid:
        raise HTTPException(status_code=400, detail="Choose a deadline.")
    ctx = get_ctx(request)
    store, _cases, events = _collect(ctx)
    event = next((item for item in events if item.eid == event_uid), None)
    if event is None:
        raise HTTPException(status_code=404, detail="That deadline was not found.")
    case_uid, _, rest = event.eid.partition("|")
    kind, _, native_key = rest.partition("|")
    prefix = f"{case_uid.split(':', 1)[0]}:" if ":" in case_uid else ""
    if kind == "reply_due":
        store.set_doc_ignored(f"{prefix}{native_key}", bool(body.ignored))
    else:
        store.set_doc_ignored(event.eid, bool(body.ignored))
    return {"ok": True, "event_uid": event_uid, "ignored": bool(body.ignored)}


@router.post("/cases/link")
def link_case(
    body: CaseLinkInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    case_uid = (body.case_uid or "").strip()
    if not case_uid:
        raise HTTPException(status_code=400, detail="Choose a case.")
    ctx = get_ctx(request)
    store, cases, _events = _collect(ctx)
    _require_case(cases, case_uid)
    matter_id = (body.matter_id or "").strip()
    if matter_id and store.matter(matter_id) is None:
        raise HTTPException(status_code=404, detail="That matter was not found.")
    store.link_case(case_uid, matter_id)
    return {"ok": True, "case_uid": case_uid, "matter_id": store.case_matter_id(case_uid)}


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


def _ics_escape(value: str) -> str:
    text = str(value or "")
    text = text.replace("\\", "\\\\")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\n", "\\n")
    text = text.replace(";", "\\;").replace(",", "\\,")
    return text


def _fold_ics_line(line: str) -> str:
    if len(line.encode("utf-8")) <= 75:
        return line
    parts: list[str] = []
    current = ""
    for char in line:
        if len((current + char).encode("utf-8")) > 74:
            parts.append(current)
            current = " " + char
        else:
            current += char
    if current:
        parts.append(current)
    return "\r\n".join(parts)


@router.get("/calendar.ics")
def litigation_calendar_ics(
    request: Request,
    include_client: int = 0,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    _store, cases, events = _collect(ctx)
    case_map = {case.uid: case for case in cases}
    include_names = bool(include_client)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//AayDocCapio//Litigation Calendar//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:AayDocCapio Litigation",
    ]
    seen: set[str] = set()
    for event in events:
        if not getattr(event, "visible", True):
            continue
        when = event.date
        if isinstance(when, datetime):
            when = when.date()
        if not isinstance(when, date) or event.eid in seen:
            continue
        seen.add(event.eid)
        case = case_map.get(event.case_uid)
        summary = f"{EVENT_KIND_LABELS.get(event.kind, event.kind)} - {MODULE_LABELS.get(event.module, event.module.upper())}"
        description = event.title or ""
        if include_names and case is not None:
            client = case.client_name or case.client_pan
            if client:
                summary = f"{summary} - {client}"
                pan_part = f" ({case.client_pan})" if case.client_pan and case.client_name else ""
                description = f"{description} | {client}{pan_part}".strip(" |")
        uid = quote(event.eid, safe="@._-") + "@aaydoccapio"
        lines.extend([
            "BEGIN:VEVENT",
            _fold_ics_line(f"UID:{uid}"),
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{when.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(when + timedelta(days=1)).strftime('%Y%m%d')}",
            _fold_ics_line(f"SUMMARY:{_ics_escape(summary)}"),
            _fold_ics_line(f"DESCRIPTION:{_ics_escape(description)}"),
            "STATUS:CONFIRMED",
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    content = "\r\n".join(lines) + "\r\n"
    return Response(
        content=content,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="aaydoccapio-litigation.ics"',
            "Cache-Control": "no-store",
        },
    )
