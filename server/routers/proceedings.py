# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""e-Proceedings and GST proceedings API for the web interface (F-74)."""

from __future__ import annotations

import mimetypes
import os
from dataclasses import asdict
from datetime import date
from pathlib import Path, PureWindowsPath
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from config import _app_dir, _bundled_dir
from core.batch_runner import mask_pan
from core.files import _is_link_like
from core.litigation.store import LitigationStore
from core.years import ay_json_path, load_ay_list
from server.auth import Session
from server.proceedings_sync import (
    MODULE_GST,
    MODULE_IT,
    active_job_id,
    read_history,
)
from server.routers._deps import download_root, get_ctx, require_auth_dep
from ui.eproceedings_model import (
    build_cases as build_eproc_cases,
    compute_limitations as eproc_limitations,
    deadline_radar,
    derive_status as derive_eproc_status,
    kpis as eproc_kpis,
    related_proceedings,
    sections_in,
)
from ui.gst_bulk_actions import (
    ACTION_CLOSE,
    ACTION_REPLIED,
    ACTIONS,
    action_targets,
    summary_text,
)
from ui.gst_proceedings_model import (
    amount_value,
    build_cases as build_gst_cases,
    kpis as gst_kpis,
)

router = APIRouter(tags=["proceedings"])

_CASE_NOT_FOUND = "That case was not found."
_FILE_NOT_ALLOWED = "That file is not allowed."
_FILE_NOT_FOUND = "That file was not found."
_INVALID_ACTION = "Choose a valid action."
_NO_CASES_SELECTED = "Select at least one case."


class EprocCaseInput(BaseModel):
    case_id: str = ""
    closed: bool = True


class GstActionInput(BaseModel):
    action: str = ""
    case_ids: list[str] = Field(default_factory=list)


class ProceedingsSyncInput(BaseModel):
    client_ids: list[str] = Field(default_factory=list)
    year_label: str = ""


def _sync_year_options() -> list[str]:
    entries = load_ay_list(ay_json_path(_app_dir(), _bundled_dir()))
    return [e["label"] for e in entries if e.get("enabled", True) and e.get("label")]


def _submit_proceedings_sync(ctx, module: str, body: ProceedingsSyncInput) -> dict:
    jobs = getattr(ctx, "jobs", None)
    if jobs is None:
        raise HTTPException(
            status_code=503,
            detail="The job service is not available yet.",
        )
    is_it = module == MODULE_IT
    source = "Income Tax" if is_it else "GST"
    label = "e-Proceedings" if is_it else "GST proceedings"
    doc_id = "e_proceedings" if is_it else "gst_proceedings"

    years = _sync_year_options()
    if not years:
        raise HTTPException(
            status_code=400,
            detail="No enabled assessment or tax year is available.",
        )
    year_label = str(body.year_label or "").strip()
    if year_label:
        if year_label not in years:
            raise HTTPException(
                status_code=400,
                detail="Choose an available year for the sync.",
            )
    else:
        year_label = years[0]

    all_clients = ctx.vault.get_all_assessees() or []
    by_id = {str(c.get("id") or ""): c for c in all_clients}
    eligible = [
        c for c in all_clients if source in ctx.vault.credential_sources(c)
    ]
    raw_ids = [
        str(value or "").strip()
        for value in (body.client_ids or [])
        if str(value or "").strip()
    ]
    selected_ids: list[str] = []
    seen: set[str] = set()
    for cid in raw_ids:
        if cid not in by_id:
            raise HTTPException(
                status_code=400,
                detail="One of the selected clients could not be found.",
            )
        if source not in ctx.vault.credential_sources(by_id[cid]):
            detail = (
                "Select clients with saved Income Tax credentials for e-Proceedings sync."
                if is_it
                else "Select clients with saved GST credentials for GST proceedings sync."
            )
            raise HTTPException(status_code=400, detail=detail)
        if cid not in seen:
            seen.add(cid)
            selected_ids.append(cid)
    if not selected_ids:
        selected_ids = [str(c.get("id") or "") for c in eligible if str(c.get("id") or "")]
    if not selected_ids:
        detail = (
            "No clients with saved Income Tax credentials are available to sync."
            if is_it
            else "No clients with saved GST credentials are available to sync."
        )
        raise HTTPException(status_code=400, detail=detail)

    rows = []
    for cid in selected_ids:
        client = by_id[cid]
        rows.append({
            "id": f"{cid}::{year_label}",
            "client_id": cid,
            "name": str(client.get("name") or ""),
            "pan_masked": mask_pan(str(client.get("pan") or "")),
            "year_label": year_label,
            "status": "Waiting",
            "terminal": False,
        })
    job = jobs.submit(
        kind="proceedings_sync",
        params={
            "module": module,
            "client_ids": selected_ids,
            "year_label": year_label,
        },
        rows=rows,
        year_labels=[year_label],
        doc_types=[{"id": doc_id, "label": label}],
        output_dir="",
        message=f"Waiting to sync {label}.",
    )
    return {"job": job}


def _parse_relative_parts(value: Any) -> list[str] | None:
    """Validate a client-supplied relative path under a case folder."""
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


def _normalise_whitelist(entries) -> set[str]:
    allowed: set[str] = set()
    for entry in entries or []:
        parts = _parse_relative_parts(entry)
        if parts:
            allowed.add("/".join(parts))
    return allowed


def _resolve_case_file(base_dir: str, raw_path: str, allowed: set[str]) -> Path:
    """Resolve ``raw_path`` inside ``base_dir`` only when safe and whitelisted."""
    parts = _parse_relative_parts(raw_path)
    if parts is None:
        raise HTTPException(status_code=400, detail=_FILE_NOT_ALLOWED)

    base = Path(base_dir or "")
    try:
        if not base_dir or not base.is_dir():
            raise HTTPException(status_code=404, detail=_FILE_NOT_FOUND)
        if _is_link_like(base):
            raise HTTPException(status_code=400, detail=_FILE_NOT_ALLOWED)
        base_resolved = base.resolve()
        raw_target = base_resolved.joinpath(*parts)
        if not os.path.lexists(raw_target):
            raise HTTPException(status_code=404, detail=_FILE_NOT_FOUND)
        current = base_resolved
        for part in parts:
            current = current / part
            if not os.path.lexists(current):
                raise HTTPException(status_code=404, detail=_FILE_NOT_FOUND)
            if _is_link_like(current):
                raise HTTPException(status_code=400, detail=_FILE_NOT_ALLOWED)
        target = raw_target.resolve()
    except HTTPException:
        raise
    except OSError:
        raise HTTPException(status_code=404, detail=_FILE_NOT_FOUND) from None

    if target != base_resolved and base_resolved not in target.parents:
        raise HTTPException(status_code=400, detail=_FILE_NOT_ALLOWED)
    if not target.is_file():
        raise HTTPException(status_code=404, detail=_FILE_NOT_FOUND)
    if "/".join(parts) not in allowed:
        raise HTTPException(status_code=404, detail=_FILE_NOT_FOUND)
    return target


def _file_response(target: Path) -> FileResponse:
    media_type = (
        mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    )
    return FileResponse(
        target,
        filename=target.name,
        media_type=media_type,
        content_disposition_type="attachment",
    )


def _load_eproc_cases(ctx) -> list:
    root = download_root(ctx.vault)
    assessees = ctx.vault.get_all_assessees()
    state = ctx.vault.get_setting("eproc_case_state", {}) or {}
    overrides = LitigationStore(ctx.vault).doc_overrides()
    return build_eproc_cases(
        root, assessees, state, doc_overrides=overrides,
    )


def _eproc_case_dict(case, cases: list) -> dict[str, Any]:
    data = asdict(case)
    data.pop("proc_dir", None)

    for doc_data, doc in zip(data.get("docs") or [], case.docs or []):
        if not doc_data.get("status"):
            derived = derive_eproc_status(doc, case)
            if derived:
                doc_data["status"] = derived

    data["limitations"] = [
        asdict(row) for row in eproc_limitations(case)
    ]
    counts: dict[str, int] = {}
    for doc in case.docs or []:
        kind = doc.kind or ""
        counts[kind] = counts.get(kind, 0) + 1
    data["doc_counts"] = counts
    data["related_ids"] = [
        other.id for other in related_proceedings(case, cases)
    ]
    return data


def _load_gst_cases(ctx) -> list:
    root = download_root(ctx.vault)
    assessees = ctx.vault.get_all_assessees()
    state = ctx.vault.get_setting("gst_case_state", {}) or {}
    overrides = LitigationStore(ctx.vault).doc_overrides()
    return build_gst_cases(
        root, assessees, case_state=state, doc_overrides=overrides,
    )


def _gst_brief(case) -> dict[str, Any]:
    return {
        "id": str(getattr(case, "id", "") or ""),
        "title": str(getattr(case, "title", "") or ""),
        "reference": str(getattr(case, "reference", "") or ""),
        "status": str(getattr(case, "status", "") or ""),
        "is_order": bool(getattr(case, "is_order", False)),
        "issued": str(getattr(case, "display_issued", "") or ""),
        "case_open": bool(getattr(case, "case_open", False)),
    }


def _gst_case_dict(case) -> dict[str, Any]:
    linked = case.linked_order
    return {
        "id": case.id,
        "client_key": case.client_key,
        "client_name": case.client_name,
        "gstin": case.gstin,
        "trade_name": case.trade_name,
        "notice_type": case.notice_type,
        "title": case.title,
        "reference": case.reference,
        "description": case.description,
        "section": case.section,
        "issued": case.display_issued,
        "issued_raw": case.issued_raw,
        "due": case.display_due,
        "due_raw": case.due_raw,
        "raw_status": case.raw_status,
        "status": case.status,
        "responded": bool(case.responded),
        "is_order": bool(case.is_order),
        "amount": case.amount,
        "amount_value": float(amount_value(case)),
        "doc_id": case.doc_id,
        "app_def_id": case.app_def_id,
        "case_id": case.case_id,
        "order_id": case.order_id,
        "reply_id": case.reply_id,
        "detail_url": case.detail_url,
        "arn": case.arn,
        "appln_cd": case.appln_cd,
        "case_source": case.case_source,
        "downloaded_at": case.downloaded_at,
        "legacy_ref_id": bool(case.legacy_ref_id),
        "case_open": bool(case.case_open),
        "remanded": bool(case.remanded),
        "portal_closed": bool(case.portal_closed),
        "chain_key": case.chain_key,
        "detail_kind": case.detail_kind,
        "hearing_date": case.hearing_date,
        "reply_due_date": case.reply_due_date,
        "payment_due_date": case.payment_due_date,
        "order_date": case.order_date,
        "period_from": case.period_from,
        "period_to": case.period_to,
        "case_tpe_cd": case.case_tpe_cd,
        "case_type_name": case.case_type_name,
        "has_appeal_order": bool(case.has_appeal_order),
        "has_appeal": bool(case.has_appeal),
        "linked_case_ref": case.linked_case_ref,
        "linked_order": _gst_brief(linked) if linked is not None else None,
        "chains": [_gst_brief(item) for item in case.chains or []],
        "docs": [asdict(doc) for doc in case.docs or []],
        "history": [asdict(row) for row in case.history or []],
        "limitations": [asdict(row) for row in case.limitations or []],
    }


def _eproc_whitelist(case) -> set[str]:
    entries: list[str] = []
    for doc in case.docs or []:
        entries.extend(doc.files or [])
    for hearing in case.hearings or []:
        entries.extend(hearing.files or [])
    return _normalise_whitelist(entries)


def _gst_whitelist(case) -> set[str]:
    entries: list[str] = []
    for doc in case.docs or []:
        entries.extend(doc.files or [])
    for row in case.history or []:
        entries.extend(getattr(row, "files", None) or [])
    return _normalise_whitelist(entries)


# ---------------------------------------------------------------------------
# Income Tax e-Proceedings endpoints
# ---------------------------------------------------------------------------

@router.get("/api/income-tax/proceedings")
def income_tax_proceedings(
    request: Request,
    _session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    cases = _load_eproc_cases(ctx)
    return {
        "cases": [_eproc_case_dict(case, cases) for case in cases],
        "kpis": eproc_kpis(cases),
        "radar": deadline_radar(cases),
        "sections": sections_in(cases),
    }


@router.get("/api/income-tax/proceedings/file")
def income_tax_proceedings_file(
    request: Request,
    case_id: str = "",
    path: str = "",
    _session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    cases = _load_eproc_cases(ctx)
    case = next((item for item in cases if item.id == case_id), None)
    if case is None:
        raise HTTPException(status_code=404, detail=_CASE_NOT_FOUND)
    target = _resolve_case_file(case.proc_dir, path, _eproc_whitelist(case))
    return _file_response(target)


@router.post("/api/income-tax/proceedings/case")
def income_tax_proceedings_case(
    body: EprocCaseInput,
    request: Request,
    _session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    case_id = str(body.case_id or "").strip()
    cases = _load_eproc_cases(ctx)
    if not case_id or not any(item.id == case_id for item in cases):
        raise HTTPException(status_code=404, detail=_CASE_NOT_FOUND)
    closed = bool(body.closed)
    LitigationStore(ctx.vault).set_case_closed(f"it:{case_id}", closed)
    return {"ok": True, "case_id": case_id, "closed": closed}


@router.post("/api/income-tax/proceedings/sync", status_code=201)
def income_tax_proceedings_sync(
    body: ProceedingsSyncInput,
    request: Request,
    _session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    return _submit_proceedings_sync(ctx, MODULE_IT, body)


@router.get("/api/income-tax/proceedings/sync/history")
def income_tax_proceedings_sync_history(
    request: Request,
    _session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    return {
        "runs": read_history(ctx.vault, MODULE_IT),
        "active_job_id": active_job_id(getattr(ctx, "jobs", None), MODULE_IT),
    }


# ---------------------------------------------------------------------------
# GST proceedings endpoints
# ---------------------------------------------------------------------------

@router.get("/api/gst/proceedings")
def gst_proceedings(
    request: Request,
    _session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    cases = _load_gst_cases(ctx)
    notice_types = sorted({
        (case.notice_type or "").strip()
        for case in cases
        if (case.notice_type or "").strip()
    })
    return {
        "cases": [_gst_case_dict(case) for case in cases],
        "kpis": gst_kpis(cases),
        "notice_types": notice_types,
    }


@router.get("/api/gst/proceedings/file")
def gst_proceedings_file(
    request: Request,
    case_id: str = "",
    path: str = "",
    _session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    cases = _load_gst_cases(ctx)
    case = next((item for item in cases if item.id == case_id), None)
    if case is None:
        raise HTTPException(status_code=404, detail=_CASE_NOT_FOUND)
    target = _resolve_case_file(case.root, path, _gst_whitelist(case))
    return _file_response(target)


@router.post("/api/gst/proceedings/action")
def gst_proceedings_action(
    body: GstActionInput,
    request: Request,
    _session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    action = str(body.action or "").strip()
    if action not in ACTIONS:
        raise HTTPException(status_code=400, detail=_INVALID_ACTION)
    selected = [
        str(case_id or "").strip()
        for case_id in (body.case_ids or [])
        if str(case_id or "").strip()
    ]
    if not selected:
        raise HTTPException(status_code=400, detail=_NO_CASES_SELECTED)

    cases = _load_gst_cases(ctx)
    targets = action_targets(cases, selected, action)
    store = LitigationStore(ctx.vault)
    changed = 0

    if action == ACTION_REPLIED:
        changed = int(store.set_docs_replied({
            f"gst:{case_id}": True for case_id in targets
        }) or 0)
    else:
        closed = action == ACTION_CLOSE
        if targets:
            state = ctx.vault.get_setting("gst_case_state", {}) or {}
            state = dict(state) if isinstance(state, dict) else {}
            stamp = date.today().strftime("%d-%b-%Y")
            by_id = {case.id: case for case in cases}
            for case_id in targets:
                entry = state.get(case_id)
                entry = dict(entry) if isinstance(entry, dict) else {}
                entry["closed"] = closed
                entry["updated"] = stamp
                case = by_id.get(case_id)
                if case is not None:
                    entry["ref_id"] = case.ref_id or entry.get("ref_id", "")
                state[case_id] = entry
            ctx.vault.update_setting("gst_case_state", state)
        changed = int(store.set_cases_closed({
            f"gst:{case_id}": closed for case_id in targets
        }) or 0)

    return {
        "action": action,
        "changed": changed,
        "message": summary_text(action, changed),
    }


@router.post("/api/gst/proceedings/sync", status_code=201)
def gst_proceedings_sync(
    body: ProceedingsSyncInput,
    request: Request,
    _session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    return _submit_proceedings_sync(ctx, MODULE_GST, body)


@router.get("/api/gst/proceedings/sync/history")
def gst_proceedings_sync_history(
    request: Request,
    _session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    return {
        "runs": read_history(ctx.vault, MODULE_GST),
        "active_job_id": active_job_id(getattr(ctx, "jobs", None), MODULE_GST),
    }
