# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Litigation drafting workspace API for the web interface (F-74)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from core.files import download_file, list_files, list_folders
from core.litigation.adapters import collect_all
from core.litigation.model import EVENT_KIND_LABELS, MODULE_LABELS
from core.litigation.store import LitigationStore
from server import ai_assistant
from server.auth import Session
from server.routers._deps import download_root, get_ctx, require_auth_dep

router = APIRouter(prefix="/api/drafting", tags=["drafting"])

SETTINGS_KEY = "web_drafting"
MAX_CONTENT = 500_000
MAX_TITLE = 200
MAX_DRAFTS = 200
MAX_SNAPSHOTS = 20
_TS_FMT = "%d-%b-%Y %H:%M"


# ---------------------------------------------------------------------------
# Built-in templates and standard clauses (synthetic, generic court language)
# ---------------------------------------------------------------------------

TEMPLATES: list[dict[str, Any]] = [
    {
        "code": "reply_scn",
        "title": "Reply to Show Cause Notice",
        "forum": "GST / Income Tax",
        "description": "Structured reply to a show cause notice with facts, submissions and prayer.",
        "fields": [
            "client_name", "pan", "ay", "case_title", "case_ref", "date",
            "authority", "firm_name",
        ],
        "body": (
            "# Reply to Show Cause Notice\n\n"
            "**Before:** {{authority}}\n\n"
            "**To:** The Adjudicating Authority / Assessing Officer\n\n"
            "**Name of Noticee / Assessee:** {{client_name}}  \n"
            "**PAN / GSTIN:** {{pan}}  \n"
            "**Assessment Year / Period:** {{ay}}  \n"
            "**Notice / Reference:** {{case_title}} ({{case_ref}})  \n"
            "**Date:** {{date}}\n\n"
            "## 1. Notice under reply\n\n"
            "The notice bearing reference {{case_ref}} dated [date] has been examined. "
            "The facts and documents on record are summarised below.\n\n"
            "## 2. Brief facts\n\n"
            "[Summarise the facts relevant to the notice and identify the annexures relied upon.]\n\n"
            "## 3. Submissions\n\n"
            "3.1 [Set out the legal and factual submissions, one issue per paragraph.]\n\n"
            "3.2 Without prejudice to the above, the notice does not establish the "
            "ingredients required for the proposed action.\n\n"
            "## 4. Prayer\n\n"
            "In view of the above, it is respectfully submitted that the notice may be "
            "dropped and no adverse order may be passed.\n\n"
            "**Filed by:** {{firm_name}}  \n"
            "**Date:** {{date}}\n"
        ),
    },
    {
        "code": "grounds_cit_a",
        "title": "Grounds of Appeal - CIT(A)",
        "forum": "CIT(A)",
        "description": "Memo of grounds before the Commissioner of Income Tax (Appeals).",
        "fields": [
            "client_name", "pan", "ay", "case_title", "case_ref", "date",
            "firm_name",
        ],
        "body": (
            "# Memo of Grounds of Appeal\n\n"
            "**Before:** The Commissioner of Income Tax (Appeals)\n\n"
            "**Appellant:** {{client_name}}  \n"
            "**PAN:** {{pan}}  \n"
            "**Assessment Year:** {{ay}}  \n"
            "**Appeal against:** {{case_title}} ({{case_ref}})  \n"
            "**Date:** {{date}}\n\n"
            "## Grounds\n\n"
            "1. That the learned Assessing Officer erred in law and on facts in "
            "passing the order under appeal without giving an adequate opportunity of hearing.\n\n"
            "2. That the learned Assessing Officer erred in making the additions/disallowances "
            "without bringing on record any material evidence.\n\n"
            "3. That the impugned order is cryptic and fails to deal with the submissions "
            "and documents filed by the Appellant.\n\n"
            "4. That the Appellant craves leave to add, alter, amend or withdraw any "
            "ground of appeal.\n\n"
            "## Prayer\n\n"
            "It is prayed that the order under appeal be quashed and the appeal be allowed.\n\n"
            "**Appellant / Authorised Representative:** {{firm_name}}\n"
        ),
    },
    {
        "code": "grounds_itat",
        "title": "Grounds of Appeal - ITAT",
        "forum": "ITAT",
        "description": "Memo of grounds before the Income Tax Appellate Tribunal.",
        "fields": [
            "client_name", "pan", "ay", "case_title", "case_ref", "date",
            "firm_name",
        ],
        "body": (
            "# Memo of Grounds before the Income Tax Appellate Tribunal\n\n"
            "**Before:** The Income Tax Appellate Tribunal\n\n"
            "**Appellant:** {{client_name}}  \n"
            "**PAN:** {{pan}}  \n"
            "**Assessment Year:** {{ay}}  \n"
            "**Appeal against:** {{case_title}} ({{case_ref}})  \n"
            "**Date:** {{date}}\n\n"
            "## Grounds\n\n"
            "1. That the learned Commissioner of Income Tax (Appeals) erred in confirming "
            "the addition/disallowance without appreciating the evidence on record.\n\n"
            "2. That the findings recorded in the impugned order are perverse and contrary "
            "to the material placed on record.\n\n"
            "3. That the learned CIT(A) erred in ignoring the binding judicial precedents "
            "cited by the Appellant.\n\n"
            "4. That the Appellant reserves the right to urge additional grounds at the time "
            "of hearing.\n\n"
            "## Prayer\n\n"
            "It is prayed that the impugned order be set aside and the grounds be allowed.\n\n"
            "**Appellant / Authorised Representative:** {{firm_name}}\n"
        ),
    },
    {
        "code": "stay_application",
        "title": "Stay Application",
        "forum": "Recovery / Stay",
        "description": "Application for stay of recovery of disputed demand.",
        "fields": [
            "client_name", "pan", "ay", "case_title", "case_ref", "date",
            "authority", "firm_name",
        ],
        "body": (
            "# Application for Stay of Recovery\n\n"
            "**Before:** {{authority}}\n\n"
            "**Applicant:** {{client_name}}  \n"
            "**PAN:** {{pan}}  \n"
            "**Assessment Year:** {{ay}}  \n"
            "**Case:** {{case_title}} ({{case_ref}})  \n"
            "**Date:** {{date}}\n\n"
            "## 1. Facts\n\n"
            "A demand has been raised against the Applicant and recovery proceedings have "
            "been initiated. The Applicant has challenged the demand in appeal.\n\n"
            "## 2. Grounds for stay\n\n"
            "2.1 The demand is disputed and the appeal raises substantial questions of law.\n\n"
            "2.2 The Applicant is financially sound and is willing to furnish appropriate "
            "security if directed.\n\n"
            "2.3 Balance of convenience is in favour of the Applicant.\n\n"
            "## 3. Prayer\n\n"
            "It is prayed that recovery of the disputed demand be stayed pending disposal "
            "of the appeal.\n\n"
            "**Applicant / Authorised Representative:** {{firm_name}}\n"
        ),
    },
    {
        "code": "written_submissions",
        "title": "Written Submissions",
        "forum": "Any",
        "description": "Written submissions for a hearing with facts, issue-wise submissions and prayer.",
        "fields": [
            "client_name", "pan", "ay", "case_title", "case_ref", "date",
            "authority", "firm_name",
        ],
        "body": (
            "# Written Submissions\n\n"
            "**Before:** {{authority}}\n\n"
            "**Matter:** {{case_title}}  \n"
            "**Client:** {{client_name}}  \n"
            "**PAN:** {{pan}}  \n"
            "**Assessment Year:** {{ay}}  \n"
            "**Date:** {{date}\n\n"
            "## 1. Facts\n\n"
            "[Summarise the background and the issue pending before this authority.]\n\n"
            "## 2. Issue-wise submissions\n\n"
            "### Issue 1: [Issue heading]\n\n"
            "Submissions on Issue 1 with reference to the record and applicable law.\n\n"
            "## 3. Conclusion and prayer\n\n"
            "It is respectfully submitted that the above submissions may be accepted and "
            "the relief prayed for may be granted.\n\n"
            "**Submitted by:** {{firm_name}}\n"
        ),
    },
    {
        "code": "synopsis_dates",
        "title": "Synopsis and List of Dates",
        "forum": "Any",
        "description": "Quick synopsis and chronological list of dates for a hearing bundle.",
        "fields": [
            "client_name", "pan", "ay", "case_title", "case_ref", "date",
            "firm_name",
        ],
        "body": (
            "# Synopsis and List of Dates\n\n"
            "**Client:** {{client_name}}  \n"
            "**PAN:** {{pan}}  \n"
            "**Assessment Year:** {{ay}}  \n"
            "**Case:** {{case_title}} ({{case_ref}})  \n"
            "**Date:** {{date}}\n\n"
            "## Synopsis\n\n"
            "[Provide a short summary of the matter and the relief sought.]\n\n"
            "## List of dates\n\n"
            "| Date | Event |\n"
            "| --- | --- |\n"
            "| [date] | Notice / order issued |\n"
            "| [date] | Reply / appeal filed |\n"
            "| [date] | Hearing |\n\n"
            "**Prepared by:** {{firm_name}}\n"
        ),
    },
    {
        "code": "condonation_delay",
        "title": "Condonation of Delay Application",
        "forum": "Any",
        "description": "Application explaining the delay in filing an appeal or reply.",
        "fields": [
            "client_name", "pan", "ay", "case_title", "case_ref", "date",
            "authority", "firm_name",
        ],
        "body": (
            "# Application for Condonation of Delay\n\n"
            "**Before:** {{authority}}\n\n"
            "**Applicant:** {{client_name}}  \n"
            "**PAN:** {{pan}}  \n"
            "**Assessment Year:** {{ay}}  \n"
            "**Case:** {{case_title}} ({{case_ref}})  \n"
            "**Date:** {{date}}\n\n"
            "## 1. Facts\n\n"
            "The Applicant was prevented by sufficient cause from filing the appeal/reply "
            "within the prescribed time.\n\n"
            "## 2. Reasons for delay\n\n"
            "2.1 [Explain the reason for the delay, supported by evidence.]\n\n"
            "2.2 The delay is bona fide, unintentional and not attributable to negligence "
            "or inaction on the part of the Applicant.\n\n"
            "## 3. Prayer\n\n"
            "It is prayed that the delay be condoned and the accompanying filing be taken "
            "on record.\n\n"
            "**Applicant / Authorised Representative:** {{firm_name}}\n"
        ),
    },
    {
        "code": "rectification",
        "title": "Rectification Application",
        "forum": "Income Tax / GST",
        "description": "Application seeking rectification of a mistake apparent from the record.",
        "fields": [
            "client_name", "pan", "ay", "case_title", "case_ref", "date",
            "authority", "firm_name",
        ],
        "body": (
            "# Rectification Application\n\n"
            "**Before:** {{authority}}\n\n"
            "**Applicant:** {{client_name}}  \n"
            "**PAN:** {{pan}}  \n"
            "**Assessment Year:** {{ay}}  \n"
            "**Order:** {{case_title}} ({{case_ref}})  \n"
            "**Date:** {{date}}\n\n"
            "## 1. Mistake apparent from the record\n\n"
            "The order under reference contains the following mistake apparent from the record:\n\n"
            "- [Describe the mistake precisely with reference to the record.]\n\n"
            "## 2. Submissions\n\n"
            "The mistake is evident from the material on record and requires rectification.\n\n"
            "## 3. Prayer\n\n"
            "It is prayed that the order be rectified and the mistake be corrected.\n\n"
            "**Applicant / Authorised Representative:** {{firm_name}}\n"
        ),
    },
]

STANDARDS: list[dict[str, str]] = [
    {
        "id": "prayer_quash",
        "title": "Prayer - quash order",
        "kind": "Prayer",
        "text": (
            "In view of the facts and submissions made above, it is respectfully prayed "
            "that the impugned order/notice be quashed and set aside."
        ),
    },
    {
        "id": "prayer_stay",
        "title": "Prayer - stay recovery",
        "kind": "Prayer",
        "text": (
            "It is prayed that recovery of the disputed demand may be stayed pending "
            "disposal of the appeal, subject to such conditions as this authority may impose."
        ),
    },
    {
        "id": "ground_natural_justice",
        "title": "Ground - opportunity of hearing",
        "kind": "Ground",
        "text": (
            "That the impugned order was passed in violation of the principles of natural "
            "justice as the assessee was not granted an adequate opportunity of being heard."
        ),
    },
    {
        "id": "ground_limitation",
        "title": "Ground - limitation / jurisdiction",
        "kind": "Ground",
        "text": (
            "That the proceedings/order are barred by limitation and without jurisdiction, "
            "and are therefore liable to be quashed."
        ),
    },
    {
        "id": "ground_no_incriminating_material",
        "title": "Ground - no material on record",
        "kind": "Ground",
        "text": (
            "That the addition/disallowance has been made on the basis of surmises and "
            "conjectures without any incriminating material found during the proceedings."
        ),
    },
    {
        "id": "submission_record",
        "title": "Submission - relied on record",
        "kind": "Submission",
        "text": (
            "The submissions are based entirely on the documents and records already "
            "available with the authority and no new material is being introduced."
        ),
    },
    {
        "id": "verification_it",
        "title": "Verification - Income Tax",
        "kind": "Verification",
        "text": (
            "I, the authorised representative of the assessee, verify that the facts stated "
            "above are true and correct to the best of my knowledge and belief."
        ),
    },
    {
        "id": "verification_gst",
        "title": "Verification - GST",
        "kind": "Verification",
        "text": (
            "I, the authorised representative of the noticee, verify that the facts and "
            "submissions made above are true and correct to the best of my knowledge and belief."
        ),
    },
]


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class DraftCreate(BaseModel):
    title: str = ""
    case_uid: str = ""
    matter_id: str = ""
    template_code: str = ""
    content: str = ""


class DraftUpdate(BaseModel):
    title: str | None = None
    content: str | None = None
    case_uid: str | None = None
    matter_id: str | None = None
    template_code: str | None = None


class SnapshotInput(BaseModel):
    label: str = ""


class RestoreInput(BaseModel):
    snapshot_id: str = ""


class AssistInput(BaseModel):
    draft_id: str = ""
    title: str = ""
    content: str = ""
    case_uid: str = ""
    matter_id: str = ""
    question: str = ""
    selection: str = ""


# ---------------------------------------------------------------------------
# Storage helpers
# ---------------------------------------------------------------------------

def _now_label() -> str:
    return datetime.now().strftime(_TS_FMT)


def _word_count(content: str) -> int:
    return len([token for token in str(content or "").split() if token.strip()])


def _clean_content(value: str) -> str:
    text = str(value or "")
    if len(text) > MAX_CONTENT:
        raise HTTPException(status_code=400, detail="This draft is too large to save.")
    return text.replace("\x00", "")


def _load_drafts(ctx) -> list[dict[str, Any]]:
    try:
        raw = ctx.vault.get_setting(SETTINGS_KEY, {}) or {}
    except Exception:
        raw = {}
    if not isinstance(raw, dict):
        return []
    rows = raw.get("drafts")
    if not isinstance(rows, list):
        return []
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        draft_id = str(row.get("id") or "").strip()
        if not draft_id:
            continue
        snapshots = []
        for snap in row.get("snapshots") or []:
            if isinstance(snap, dict) and snap.get("id"):
                snapshots.append({
                    "id": str(snap.get("id")),
                    "label": str(snap.get("label") or ""),
                    "content": str(snap.get("content") or ""),
                    "created": str(snap.get("created") or ""),
                })
        out.append({
            "id": draft_id,
            "title": str(row.get("title") or "Untitled draft"),
            "case_uid": str(row.get("case_uid") or ""),
            "matter_id": str(row.get("matter_id") or ""),
            "template_code": str(row.get("template_code") or ""),
            "content": str(row.get("content") or ""),
            "created": str(row.get("created") or ""),
            "updated": str(row.get("updated") or ""),
            "snapshots": snapshots[-MAX_SNAPSHOTS:],
        })
    return out


def _save_drafts(ctx, drafts: list[dict[str, Any]]) -> None:
    ctx.vault.update_setting(
        SETTINGS_KEY,
        {"schema": 1, "drafts": [
            {
                "id": draft["id"],
                "title": draft["title"],
                "case_uid": draft["case_uid"],
                "matter_id": draft["matter_id"],
                "template_code": draft["template_code"],
                "content": draft["content"],
                "created": draft["created"],
                "updated": draft["updated"],
                "snapshots": [
                    {
                        "id": snap["id"],
                        "label": snap.get("label", ""),
                        "content": snap.get("content", ""),
                        "created": snap.get("created", ""),
                    }
                    for snap in (draft.get("snapshots") or [])[-MAX_SNAPSHOTS:]
                ],
            }
            for draft in drafts[:MAX_DRAFTS]
        ]},
    )


def _summary(draft: dict[str, Any]) -> dict[str, Any]:
    content = str(draft.get("content") or "")
    preview = " ".join(content.split())
    if len(preview) > 160:
        preview = preview[:157].rstrip() + "..."
    return {
        "id": draft["id"],
        "title": draft["title"],
        "case_uid": draft["case_uid"],
        "matter_id": draft["matter_id"],
        "template_code": draft["template_code"],
        "created": draft["created"],
        "updated": draft["updated"],
        "word_count": _word_count(content),
        "preview": preview,
    }


def _full(draft: dict[str, Any]) -> dict[str, Any]:
    content = str(draft.get("content") or "")
    return {
        "id": draft["id"],
        "title": draft["title"],
        "case_uid": draft["case_uid"],
        "matter_id": draft["matter_id"],
        "template_code": draft["template_code"],
        "content": content,
        "created": draft["created"],
        "updated": draft["updated"],
        "word_count": _word_count(content),
        "snapshots": [
            {
                "id": snap["id"],
                "label": snap.get("label", ""),
                "created": snap.get("created", ""),
            }
            for snap in (draft.get("snapshots") or [])
        ],
    }


def _template(code: str) -> dict[str, Any] | None:
    return next((item for item in TEMPLATES if item["code"] == code), None)


def _merge_context(ctx, case_uid: str, matter_id: str) -> dict[str, str]:
    store = LitigationStore(ctx.vault)
    matter = store.matter(matter_id) if matter_id else None
    case = None
    if case_uid:
        try:
            cases, _events = collect_all(
                download_root(ctx.vault),
                ctx.vault.get_all_assessees() or [],
                store,
                today=date.today(),
            )
        except Exception:
            cases = []
        case = next((item for item in cases if item.uid == case_uid), None)
        if case is not None and not matter_id and getattr(case, "matter_id", ""):
            matter = store.matter(case.matter_id)
    values = {
        "client_name": "",
        "pan": "",
        "ay": "",
        "case_title": "",
        "case_ref": "",
        "authority": "",
        "firm_name": "",
        "matter_title": "",
        "date": datetime.now().strftime("%d-%b-%Y"),
    }
    if matter is not None:
        values["client_name"] = matter.client_name or values["client_name"]
        values["pan"] = matter.client_pan or values["pan"]
        values["matter_title"] = matter.title or ""
    if case is not None:
        values["client_name"] = case.client_name or values["client_name"]
        values["pan"] = case.client_pan or values["pan"]
        values["ay"] = case.assessment_year or values["ay"]
        values["case_title"] = case.title or values["case_title"]
        values["case_ref"] = values["case_ref"] or case.native_id or ""
    # Firm name from the vault email settings, never secrets.
    try:
        cfg = ctx.vault.get_email_settings() or {}
        values["firm_name"] = str(cfg.get("firm_name") or "")
    except Exception:
        values["firm_name"] = ""
    return values


def _apply_merge_fields(body: str, values: dict[str, str]) -> str:
    text = str(body or "")
    for key, value in values.items():
        if value:
            text = text.replace("{{" + key + "}}", str(value))
    return text


def _date_text(value: Any) -> str:
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "")


def _serialize_case(case) -> dict[str, Any]:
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
        "limitation": case.limitation,
        "has_limitation": bool(case.has_limitation),
        "is_open": bool(case.is_open),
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
        "date": _date_text(event.date),
        "state": event.state,
        "urgency": event.urgency,
        "visible": bool(event.visible),
    }


def _matter_dict(matter) -> dict[str, Any]:
    return {
        "id": matter.id,
        "client_pan": matter.client_pan,
        "client_name": matter.client_name,
        "title": matter.title,
        "description": matter.description,
        "created": matter.created,
    }


def _client_for_pan(ctx, pan: str) -> dict[str, Any] | None:
    target = str(pan or "").strip().upper()
    if not target:
        return None
    for client in ctx.vault.get_all_assessees() or []:
        if str(client.get("pan") or "").strip().upper() == target:
            return client
    return None


def _linked_context(ctx, case_uid: str, matter_id: str) -> dict[str, Any]:
    """Case/matter details and the client's saved documents for drafting.

    Paths returned here are relative to a client folder; absolute server paths
    are never exposed.
    """
    case_uid = (case_uid or "").strip()
    matter_id = (matter_id or "").strip()
    store = LitigationStore(ctx.vault)
    matter = store.matter(matter_id) if matter_id else None
    case = None
    events: list[dict[str, Any]] = []
    if case_uid:
        try:
            cases, raw_events = collect_all(
                download_root(ctx.vault),
                ctx.vault.get_all_assessees() or [],
                store,
                today=date.today(),
            )
        except Exception:
            cases, raw_events = [], []
        case = next((item for item in cases if item.uid == case_uid), None)
        events = [
            _serialize_event(event)
            for event in raw_events
            if event.case_uid == case_uid and getattr(event, "visible", True)
        ]
        if case is not None and matter is None and getattr(case, "matter_id", ""):
            matter = store.matter(case.matter_id)

    history: list[dict[str, Any]] = []
    if case_uid:
        for key, entries in (store.all_history() or {}).items():
            if key != case_uid and not key.startswith(f"{case_uid}#"):
                continue
            for entry in entries or []:
                if isinstance(entry, dict):
                    history.append({
                        "ts": str(entry.get("ts") or ""),
                        "action": str(entry.get("action") or ""),
                        "label": str(entry.get("label") or ""),
                    })
        history = history[:100]
    hearings = store.hearings(case_uid) if case_uid else []

    pan = ""
    if case is not None:
        pan = getattr(case, "client_pan", "") or ""
    if not pan and matter is not None:
        pan = getattr(matter, "client_pan", "") or ""
    client = _client_for_pan(ctx, pan)
    documents: list[dict[str, Any]] = []
    if client is not None:
        root = download_root(ctx.vault)
        try:
            folders = list_folders(root, client) or []
        except Exception:
            folders = []
        for folder in folders[:40]:
            folder_id = str(folder.get("id") or "")
            if not folder_id:
                continue
            try:
                listing = list_files(root, client, folder_id) or {}
            except Exception:
                continue
            files: list[dict[str, Any]] = []
            for entry in (listing.get("files") or [])[:250]:
                files.append({
                    "name": str(entry.get("name") or ""),
                    "path": str(entry.get("relative_path") or ""),
                    "size_label": str(entry.get("size_label") or ""),
                    "ext": str(entry.get("ext") or ""),
                    "modified": str(entry.get("modified") or ""),
                })
            if files:
                documents.append({
                    "folder": folder_id,
                    "label": str(folder.get("label") or folder.get("folder_name") or "Files"),
                    "file_count": len(files),
                    "files": files,
                })

    return {
        "case": _serialize_case(case) if case is not None else None,
        "matter": _matter_dict(matter) if matter is not None else None,
        "events": events,
        "history": history,
        "hearings": [str(item) for item in hearings],
        "documents": documents,
        "document_count": sum(len(folder["files"]) for folder in documents),
        "client_id": str(client.get("id") or "") if client is not None else "",
        "client_name": str(client.get("name") or "") if client is not None else "",
    }


def _document_excerpts(
    ctx,
    linked: dict[str, Any],
    *,
    max_chars: int = 7000,
) -> str:
    """Read short plain-text excerpts from linked client documents for the AI."""
    client = None
    client_id = str(linked.get("client_id") or "")
    if client_id:
        for item in ctx.vault.get_all_assessees() or []:
            if str(item.get("id") or "") == client_id:
                client = item
                break
    if client is None:
        return ""
    root = download_root(ctx.vault)
    text_exts = {"txt", "json", "csv", "md"}
    parts: list[str] = []
    total = 0
    for folder in linked.get("documents") or []:
        folder_id = str(folder.get("folder") or "")
        if not folder_id:
            continue
        for entry in folder.get("files") or []:
            ext = str(entry.get("ext") or "").lower()
            if ext not in text_exts:
                continue
            if total >= max_chars:
                return "\n\n".join(parts)
            try:
                target = download_file(root, client, folder_id, str(entry.get("path") or ""))
                raw = target.read_bytes()[:3000]
                text = raw.decode("utf-8-sig", errors="replace").strip()
            except Exception:
                continue
            if not text:
                continue
            remaining = max_chars - total
            snippet = text[: min(1500, remaining)].strip()
            if not snippet:
                continue
            block = f"[{folder.get('label', 'Files')} / {entry.get('name', 'Document')}]\n{snippet}"
            parts.append(block)
            total += len(block)
    return "\n\n".join(parts)


def _build_assist_messages(
    ctx,
    *,
    config: dict[str, Any],
    title: str,
    content: str,
    question: str,
    selection: str,
    linked: dict[str, Any],
) -> list[dict[str, str]]:
    system = (
        "You are the drafting helper inside AayDocCapio, a tax and litigation "
        "practice workspace. Help the user draft, revise and check legal documents "
        "using only the supplied draft, case context and documents. Never invent "
        "facts, dates, section numbers, citations or case law. If something is "
        "missing, write [verify: ...] or ask a short question. Keep the user's "
        "structure and wording unless asked to rewrite. When the user asks for "
        "revised text, return only the text to insert unless they ask for an "
        "explanation. Do not claim to give legal advice."
    )
    instructions = str(config.get("instructions") or "").strip()
    if instructions:
        system += "\n\nFirm standing instructions:\n" + instructions

    context_lines: list[str] = []
    case = linked.get("case")
    matter = linked.get("matter")
    if case:
        context_lines.append(
            "Linked case: "
            + "; ".join(
                f"{label}: {value}"
                for label, value in (
                    ("title", case.get("title")),
                    ("module", case.get("module_label")),
                    ("client", case.get("client_name")),
                    ("PAN/ID", case.get("client_pan")),
                    ("assessment year/period", case.get("assessment_year")),
                    ("status", case.get("status")),
                    ("urgency", case.get("urgency")),
                    ("issued", case.get("issued")),
                    ("due", case.get("due")),
                    ("limitation", case.get("limitation")),
                )
                if value
            )
        )
        if linked.get("events"):
            event_lines = [
                f"- {item.get('date') or 'Date not set'} - {item.get('kind_label') or item.get('kind')}: {item.get('title')}"
                for item in linked["events"][:25]
            ]
            context_lines.append("Case events:\n" + "\n".join(event_lines))
        if linked.get("hearings"):
            context_lines.append("Hearings: " + ", ".join(linked["hearings"][:15]))
        if linked.get("history"):
            history_lines = [
                f"- {item.get('ts') or 'Time not set'} - {item.get('action')}: {item.get('label')}"
                for item in linked["history"][:25]
            ]
            context_lines.append("Case history:\n" + "\n".join(history_lines))
    if matter and not case:
        context_lines.append(
            "Linked matter: "
            + "; ".join(
                f"{label}: {value}"
                for label, value in (
                    ("title", matter.get("title")),
                    ("client", matter.get("client_name")),
                    ("description", matter.get("description")),
                )
                if value
            )
        )
    document_names: list[str] = []
    for folder in linked.get("documents") or []:
        names = [
            str(item.get("name") or "")
            for item in folder.get("files") or []
            if item.get("name")
        ]
        if names:
            document_names.append(f"- {folder.get('label', 'Files')}: " + ", ".join(names[:60]))
    if document_names:
        context_lines.append("Linked documents:\n" + "\n".join(document_names))
    excerpts = _document_excerpts(ctx, linked)
    if excerpts:
        context_lines.append(
            "Excerpts from text documents (read-only, may be incomplete):\n" + excerpts
        )

    draft = str(content or "")
    if len(draft) > 18000:
        draft = draft[:18000] + "\n\n[Draft truncated for this request]"
    parts = [f"Task:\n{question}"]
    if context_lines:
        parts.append("Case context:\n" + "\n\n".join(context_lines))
    parts.append(f"Draft title: {title or 'Untitled draft'}")
    parts.append("Draft:\n" + (draft if draft.strip() else "(empty draft)"))
    if selection.strip():
        selection_text = selection.strip()
        if len(selection_text) > 10000:
            selection_text = selection_text[:10000] + "\n[Selection truncated]"
        parts.append("Selected text:\n" + selection_text)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


def _find_draft(drafts: list[dict[str, Any]], draft_id: str) -> dict[str, Any]:
    for draft in drafts:
        if draft["id"] == draft_id:
            return draft
    raise HTTPException(status_code=404, detail="That draft was not found.")


def _clean_title(value: str, *, fallback: str = "") -> str:
    title = str(value or "").strip()
    if not title:
        title = fallback
    if not title:
        return "Untitled draft"
    if len(title) > MAX_TITLE:
        raise HTTPException(status_code=400, detail="Keep the draft title shorter.")
    return title


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/overview")
def drafting_overview(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    drafts = _load_drafts(ctx)
    drafts_sorted = sorted(
        drafts, key=lambda item: (item.get("updated") or "", item["id"]), reverse=True
    )
    ai_config = ai_assistant.get_ai_config(ctx)
    return {
        "templates": [dict(template) for template in TEMPLATES],
        "standards": [dict(standard) for standard in STANDARDS],
        "drafts": [_summary(draft) for draft in drafts_sorted],
        "ai": {
            "enabled": bool(ai_config.get("enabled")),
            "ready": ai_assistant.is_ready(ai_config),
            "model": str(ai_config.get("model") or ""),
        },
    }


@router.get("/context")
def drafting_context(
    request: Request,
    case_uid: str = "",
    matter_id: str = "",
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    return _linked_context(ctx, case_uid, matter_id)


@router.post("/assist")
def assist_drafting(
    body: AssistInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    config = ai_assistant.get_ai_config(ctx)
    if not ai_assistant.is_ready(config):
        raise HTTPException(
            status_code=400,
            detail=(
                "The AI drafting helper is not configured. Open Settings, then "
                "AI helper, to connect an agent."
            ),
        )
    question = str(body.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="Ask the AI helper what you want it to do.")
    if len(question) > 4000:
        raise HTTPException(status_code=400, detail="Keep the request shorter than 4000 characters.")
    draft_id = (body.draft_id or "").strip()
    saved_draft = None
    if draft_id:
        try:
            saved_draft = next(
                (item for item in _load_drafts(ctx) if item["id"] == draft_id),
                None,
            )
        except Exception:
            saved_draft = None
    title = (body.title or "").strip() or (saved_draft or {}).get("title", "")
    if body.content is not None and body.content != "":
        content = _clean_content(body.content)
    else:
        content = str((saved_draft or {}).get("content") or "")
    case_uid = (body.case_uid or "").strip() or str((saved_draft or {}).get("case_uid") or "")
    matter_id = (body.matter_id or "").strip() or str((saved_draft or {}).get("matter_id") or "")
    selection = str(body.selection or "")[:10000]
    linked = _linked_context(ctx, case_uid, matter_id)
    messages = _build_assist_messages(
        ctx,
        config=config,
        title=title,
        content=content,
        question=question,
        selection=selection,
        linked=linked,
    )
    try:
        reply = ai_assistant.chat_completion(config, messages)
    except ai_assistant.AIHelperError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {
        "reply": reply,
        "model": str(config.get("model") or ""),
        "used_context": {
            "draft": bool(content.strip()),
            "case": bool(linked.get("case")),
            "matter": bool(linked.get("matter")),
            "documents": int(linked.get("document_count") or 0),
        },
    }


@router.get("/drafts/{draft_id}")
def get_draft(
    draft_id: str,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    drafts = _load_drafts(ctx)
    return {"draft": _full(_find_draft(drafts, draft_id))}


@router.post("/drafts", status_code=201)
def create_draft(
    body: DraftCreate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    drafts = _load_drafts(ctx)
    if len(drafts) >= MAX_DRAFTS:
        raise HTTPException(
            status_code=400,
            detail="Too many saved drafts. Delete an old draft first.",
        )
    template_code = (body.template_code or "").strip()
    template = _template(template_code) if template_code else None
    if template_code and template is None:
        raise HTTPException(status_code=400, detail="Choose a valid template.")
    content = _clean_content(body.content)
    case_uid = (body.case_uid or "").strip()
    matter_id = (body.matter_id or "").strip()
    if template is not None and not content:
        values = _merge_context(ctx, case_uid, matter_id)
        content = _clean_content(_apply_merge_fields(template["body"], values))
    title = _clean_title(
        body.title,
        fallback=(template["title"] if template is not None else "Untitled draft"),
    )
    stamp = _now_label()
    draft = {
        "id": f"d_{uuid.uuid4().hex[:10]}",
        "title": title,
        "case_uid": case_uid,
        "matter_id": matter_id,
        "template_code": template["code"] if template is not None else "",
        "content": content,
        "created": stamp,
        "updated": stamp,
        "snapshots": [],
    }
    drafts.insert(0, draft)
    _save_drafts(ctx, drafts)
    return {"draft": _full(draft)}


@router.put("/drafts/{draft_id}")
def update_draft(
    draft_id: str,
    body: DraftUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    drafts = _load_drafts(ctx)
    draft = _find_draft(drafts, draft_id)
    if body.title is not None:
        title = body.title.strip()
        if not title:
            raise HTTPException(status_code=400, detail="Enter a draft title.")
        draft["title"] = _clean_title(title)
    if body.content is not None:
        draft["content"] = _clean_content(body.content)
    if body.case_uid is not None:
        draft["case_uid"] = body.case_uid.strip()
    if body.matter_id is not None:
        draft["matter_id"] = body.matter_id.strip()
    if body.template_code is not None:
        code = body.template_code.strip()
        if code and _template(code) is None:
            raise HTTPException(status_code=400, detail="Choose a valid template.")
        draft["template_code"] = code
    draft["updated"] = _now_label()
    _save_drafts(ctx, drafts)
    return {"draft": _full(draft)}


@router.delete("/drafts/{draft_id}")
def delete_draft(
    draft_id: str,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    drafts = _load_drafts(ctx)
    _find_draft(drafts, draft_id)
    _save_drafts(ctx, [draft for draft in drafts if draft["id"] != draft_id])
    return {"ok": True}


@router.post("/drafts/{draft_id}/duplicate", status_code=201)
def duplicate_draft(
    draft_id: str,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    drafts = _load_drafts(ctx)
    source = _find_draft(drafts, draft_id)
    if len(drafts) >= MAX_DRAFTS:
        raise HTTPException(
            status_code=400,
            detail="Too many saved drafts. Delete an old draft first.",
        )
    stamp = _now_label()
    copy = {
        **source,
        "id": f"d_{uuid.uuid4().hex[:10]}",
        "title": _clean_title(f"{source['title']} (copy)"),
        "created": stamp,
        "updated": stamp,
        "snapshots": [],
    }
    drafts.insert(0, copy)
    _save_drafts(ctx, drafts)
    return {"draft": _full(copy)}


@router.post("/drafts/{draft_id}/snapshots")
def create_snapshot(
    draft_id: str,
    body: SnapshotInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    drafts = _load_drafts(ctx)
    draft = _find_draft(drafts, draft_id)
    stamp = _now_label()
    label = (body.label or "").strip()[:120] or f"Snapshot {stamp}"
    snapshots = list(draft.get("snapshots") or [])
    snapshots.append({
        "id": f"s_{uuid.uuid4().hex[:10]}",
        "label": label,
        "content": draft["content"],
        "created": stamp,
    })
    draft["snapshots"] = snapshots[-MAX_SNAPSHOTS:]
    draft["updated"] = stamp
    _save_drafts(ctx, drafts)
    return {"draft": _full(draft)}


@router.post("/drafts/{draft_id}/restore")
def restore_snapshot(
    draft_id: str,
    body: RestoreInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    drafts = _load_drafts(ctx)
    draft = _find_draft(drafts, draft_id)
    snapshot_id = (body.snapshot_id or "").strip()
    if not snapshot_id:
        raise HTTPException(status_code=400, detail="Choose a snapshot to restore.")
    snapshot = next(
        (item for item in (draft.get("snapshots") or []) if item.get("id") == snapshot_id),
        None,
    )
    if snapshot is None:
        raise HTTPException(status_code=404, detail="That snapshot was not found.")
    draft["content"] = _clean_content(snapshot.get("content") or "")
    draft["updated"] = _now_label()
    _save_drafts(ctx, drafts)
    return {"draft": _full(draft)}
