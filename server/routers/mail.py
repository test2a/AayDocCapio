# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Mail documents API for the web interface (F-74 Phase 3)."""

from __future__ import annotations

import os
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

import config
from automation import emailer
from automation.doc_types import match_doc_type
from core.years import ay_json_path, load_ay_list
from server.auth import Session
from server.routers._deps import download_root, get_ctx, require_auth_dep

router = APIRouter(prefix="/api/mail", tags=["mail"])

DEFAULT_SUBJECT = "Your Tax Documents - {ay}"
DEFAULT_BODY = (
    "Dear {client_name},\n\n"
    "Please find attached your documents for {ay}.\n\n"
    "Regards,\n"
    "{firm_name}"
)


class ScanBody(BaseModel):
    year_label: str = ""


class ClientOverride(BaseModel):
    client_id: str = ""
    email: str | None = None
    cc: str | None = None


class SendBody(BaseModel):
    year_label: str = ""
    client_ids: list[str] = Field(default_factory=list)
    overrides: list[ClientOverride] = Field(default_factory=list)


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _year_options() -> list[str]:
    entries = load_ay_list(ay_json_path(config._app_dir(), config._bundled_dir()))
    return [e["label"] for e in entries if e.get("enabled", True) and e.get("label")]


def _require_year(year_label: str) -> str:
    label = str(year_label or "").strip()
    if not label or label not in _year_options():
        raise HTTPException(status_code=400, detail="Choose a year to scan.")
    return label


def _format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def _attachment_info(paths: list[str]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for path in paths or []:
        full = str(path or "")
        if not full:
            continue
        try:
            size = os.path.getsize(full)
        except OSError:
            size = 0
        items.append({
            "name": os.path.basename(full),
            "size_label": _format_size(size),
        })
    return items


def _valid_email(value: str) -> bool:
    text = str(value or "").strip()
    return bool(text) and len(text) <= 254 and bool(_EMAIL_RE.match(text))


def _split_cc(raw: str) -> list[str]:
    return [part.strip() for part in re.split(r"[;,]", str(raw or "")) if part.strip()]


def _template_docs(template: dict[str, Any]) -> dict[str, Any]:
    docs = template.get("docs")
    return docs if isinstance(docs, dict) else {}


def _filter_attachments(paths: list[str], docs: dict[str, Any]) -> list[str]:
    if not docs:
        return list(paths or [])
    kept: list[str] = []
    for path in paths or []:
        full = str(path or "")
        if not full:
            continue
        entry = match_doc_type(os.path.basename(full).upper())
        if entry and entry.get("template_key"):
            if not docs.get(entry["template_key"], True):
                continue
        kept.append(path)
    return kept


def _pan_id_map(assessees: list[dict[str, Any]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for client in assessees:
        pan = str(client.get("pan") or "").strip().upper()
        if pan and pan not in out:
            out[pan] = str(client.get("id") or "")
    return out


@router.get("/options")
def mail_options(request: Request, response: Response,
                 _session: Session = Depends(require_auth_dep)):
    ctx = get_ctx(request)
    cfg = ctx.vault.get_email_settings()
    templates = [
        {"name": str(t.get("name") or ""), "subject": str(t.get("subject") or "")}
        for t in ctx.vault.get_email_templates()
        if isinstance(t, dict)
    ]
    active = ctx.vault.get_active_template() or {}
    active_subject = (active.get("subject") or cfg.get("email_subject_tpl")
                      or DEFAULT_SUBJECT)
    active_body = (active.get("body") or cfg.get("email_body_tpl") or DEFAULT_BODY)
    return {
        "years": _year_options(),
        "templates": templates,
        "active_template": str(ctx.vault.get_active_template_name() or ""),
        "active_template_subject": str(active_subject),
        "active_template_body": str(active_body),
        "smtp_configured": bool(cfg.get("smtp_host") and cfg.get("smtp_user")),
        "firm_name": str(cfg.get("firm_name") or ""),
    }


@router.post("/scan")
def mail_scan(body: ScanBody, request: Request, response: Response,
              _session: Session = Depends(require_auth_dep)):
    ctx = get_ctx(request)
    year_label = _require_year(body.year_label)
    assessees = ctx.vault.get_all_assessees()
    pan_to_id = _pan_id_map(assessees)
    template = ctx.vault.get_active_template() or {}
    docs = _template_docs(template)
    scanned = emailer.scan_for_clients(
        download_root(ctx.vault), year_label, assessees) or []

    clients = []
    for item in scanned:
        pan = str(item.get("pan") or "").strip()
        email = str(item.get("email") or "")
        attachments = _filter_attachments(item.get("attachments") or [], docs)
        clients.append({
            "client_id": pan_to_id.get(pan.upper(), ""),
            "pan": pan,
            "name": str(item.get("name") or ""),
            "email": email,
            "cc": str(item.get("cc") or ""),
            "has_email": bool(email.strip()),
            "attachments": _attachment_info(attachments),
        })
    return {"year_label": year_label, "clients": clients}


@router.post("/send")
def mail_send(body: SendBody, request: Request, response: Response,
              _session: Session = Depends(require_auth_dep)):
    ctx = get_ctx(request)
    year_label = _require_year(body.year_label)

    client_ids: list[str] = []
    seen: set[str] = set()
    for raw in body.client_ids or []:
        cid = str(raw or "").strip()
        if cid and cid not in seen:
            seen.add(cid)
            client_ids.append(cid)
    if not client_ids:
        raise HTTPException(status_code=400, detail="Select at least one client to email.")

    overrides: dict[str, ClientOverride] = {}
    for raw in body.overrides or []:
        cid = str(raw.client_id or "").strip()
        if not cid or cid not in seen:
            raise HTTPException(
                status_code=400,
                detail="One of the selected clients could not be found.")
        overrides[cid] = raw

    assessees = ctx.vault.get_all_assessees()
    by_id = {str(c.get("id") or ""): c for c in assessees}
    selected_clients: list[dict[str, Any]] = []
    for cid in client_ids:
        client = by_id.get(cid)
        if client is None:
            raise HTTPException(
                status_code=400,
                detail="One of the selected clients could not be found.")
        selected_clients.append(client)

    template = ctx.vault.get_active_template() or {}
    docs = _template_docs(template)
    scanned = emailer.scan_for_clients(
        download_root(ctx.vault), year_label, assessees) or []
    scan_by_pan = {str(item.get("pan") or "").strip().upper(): item for item in scanned}

    pending_updates: list[tuple[str, str, str]] = []
    selected_payload = []
    for client in selected_clients:
        cid = str(client.get("id") or "")
        pan = str(client.get("pan") or "").strip().upper()
        entry = scan_by_pan.get(pan) or {}
        override = overrides.get(cid)
        email = str(entry.get("email") or client.get("email") or "").strip()
        cc_raw = str(entry.get("cc") or client.get("cc") or "")
        if override is not None:
            if override.email is not None:
                email = override.email.strip()
            if override.cc is not None:
                cc_raw = override.cc
        if not email:
            raise HTTPException(
                status_code=400,
                detail="One of the selected clients has no email address.")
        name = str(entry.get("name") or client.get("name") or "")
        label = name or "this client"
        if not _valid_email(email):
            raise HTTPException(
                status_code=400,
                detail=f"Enter a valid email address for {label}.")
        cc_parts = _split_cc(cc_raw)
        for address in cc_parts:
            if not _valid_email(address):
                raise HTTPException(
                    status_code=400,
                    detail=f"Enter a valid CC email address for {label}.")
        cc = "; ".join(cc_parts)
        if override is not None and (
                override.email is not None or override.cc is not None):
            pending_updates.append((str(client.get("pan") or ""), email, cc))
        selected_payload.append({
            "client_id": cid,
            "pan": str(client.get("pan") or "").strip(),
            "name": name,
            "email": email,
            "cc": cc,
            "attachments": _filter_attachments(entry.get("attachments") or [], docs),
            "ay_label": year_label,
        })

    cfg = ctx.vault.get_email_settings()
    if not cfg.get("smtp_host") or not cfg.get("smtp_user"):
        raise HTTPException(
            status_code=400,
            detail=("Email is not set up yet. Configure SMTP under Settings > Email."))

    for pan, email, cc in pending_updates:
        ctx.vault.update_assessee_email(pan, email, cc)

    subject = (template.get("subject") or cfg.get("email_subject_tpl")
               or DEFAULT_SUBJECT)
    body_tpl = (template.get("body") or cfg.get("email_body_tpl") or DEFAULT_BODY)

    to_send = [
        {k: item[k] for k in ("pan", "name", "email", "cc", "attachments", "ay_label")}
        for item in selected_payload
    ]
    try:
        raw_results = emailer.send_batch(
            cfg,
            to_send,
            subject_tpl=subject,
            body_tpl=body_tpl,
            bcc_addresses=cfg.get("bcc_addresses", ""),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=400, detail="Could not send the emails.") from exc
    results = raw_results if isinstance(raw_results, dict) else {}

    rows = []
    sent = 0
    failed = 0
    for item in selected_payload:
        value = results.get(item["pan"])
        if value is None:
            value = results.get(item["pan"].upper())
        if str(value or "").strip() == "ok":
            rows.append({
                "client_id": item["client_id"],
                "name": item["name"],
                "status": "sent",
                "message": "Sent",
            })
            sent += 1
        else:
            text = str(value or "").strip()
            if text.lower().startswith("error:"):
                text = text[len("error:"):].strip()
            rows.append({
                "client_id": item["client_id"],
                "name": item["name"],
                "status": "failed",
                "message": text or "Could not send.",
            })
            failed += 1
    return {"results": rows, "sent": sent, "failed": failed}
