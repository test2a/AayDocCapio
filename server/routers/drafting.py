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

from core.litigation.adapters import collect_all
from core.litigation.store import LitigationStore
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
    return {
        "templates": [dict(template) for template in TEMPLATES],
        "standards": [dict(standard) for standard in STANDARDS],
        "drafts": [_summary(draft) for draft in drafts_sorted],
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
