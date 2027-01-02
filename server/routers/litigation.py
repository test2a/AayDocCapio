# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Litigation & Drafting workspace API (F-74 Phase 3 and UX refresh)."""

from __future__ import annotations

import asyncio
import re
import uuid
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


class TribunalCaseInput(BaseModel):
    bench: str | None = None
    bench_label: str | None = None
    appeal_type: str | None = None
    appeal_type_label: str | None = None
    appeal_number: str | None = None
    appeal_number_raw: str | None = None
    year: str | None = None
    client_name: str | None = None
    notes: str | None = None
    case_type: str | None = None
    case_type_label: str | None = None
    search_type: str | None = None
    search_type_label: str | None = None
    search_value: str | None = None
    search_by: str | None = None
    search_by_label: str | None = None
    number: str | None = None


class HearingDeleteInput(BaseModel):
    case_uid: str = ""
    date_label: str = ""


TRIBUNAL_MODULES = ("itat", "gstat", "cestat")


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


# -- Tribunal case helpers (ITAT / GSTAT / CESTAT) -----------------------

_TRIBUNAL_FIELDS: dict[str, tuple[str, ...]] = {
    "itat": (
        "id", "appeal_number_raw", "appeal_number", "bench", "bench_label",
        "appeal_type", "appeal_type_label", "year", "assessment_year", "ay",
        "client_name", "notes", "case_status", "next_hearing", "parties_raw",
        "parties", "appellant", "respondent", "alpha_bench", "last_fetched",
        "details_url",
    ),
    "gstat": (
        "id", "bench", "bench_label", "case_type", "case_type_label",
        "search_type", "search_type_label", "search_value", "year",
        "assessment_year", "client_name", "notes", "name", "court",
        "filing_no", "filing_number", "case_no", "stage", "case_status",
        "next_hearing", "last_fetched",
    ),
    "cestat": (
        "id", "bench", "bench_label", "search_by", "search_by_label",
        "case_type", "case_type_label", "number", "year", "assessment_year",
        "client_name", "notes", "name", "respondent", "bench_type", "court",
        "case_status", "next_hearing", "diary_no", "case_no",
        "case_type_text", "case_year", "filed_on", "impugned_type",
        "impugned_no", "impugned_date", "petitioner_advocate",
        "respondent_advocate", "details_url", "last_fetched",
    ),
}

_BENCH_SHORT = {
    "Amritsar": "ASR", "Delhi": "DEL", "Mumbai": "MUM", "Chandigarh": "CHD",
    "Kolkata": "KOL", "Chennai": "CHE", "Ahmedabad": "AHD",
    "Bangalore": "BNG", "Hyderabad": "HYD", "Jaipur": "JPR",
    "Lucknow": "LKW", "Pune": "PUN",
}


def _mask_pan(value: Any) -> str:
    pan = str(value or "").strip().upper()
    return pan[:3] + "XXXXXXX" if len(pan) >= 3 else ""


def _safe_url(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("https://") or text.startswith("http://"):
        return text
    return ""


def _serialize_tribunal_row(module: str, row: dict) -> dict[str, Any]:
    """Whitelisted tribunal row for API/UI; never exposes stored PAN or raw fetch payloads."""
    fields = _TRIBUNAL_FIELDS.get(module, ())
    out: dict[str, Any] = {}
    for key in fields:
        value = row.get(key, "")
        if key == "details_url":
            out[key] = _safe_url(value)
        elif isinstance(value, (str, int, float)) or value is None:
            out[key] = str(value or "").strip()
    out["id"] = str(row.get("id") or "").strip()
    out["client_pan_masked"] = _mask_pan(row.get("client_pan"))
    return out


def _tribunal_rows(store, module: str) -> list[dict]:
    if module == "itat":
        return store.itat_cases()
    if module == "gstat":
        return store.gstat_cases()
    if module == "cestat":
        return store.cestat_cases()
    return []


def _find_tribunal_row(store, module: str, case_id: str) -> dict | None:
    for row in _tribunal_rows(store, module):
        if str(row.get("id") or "") == str(case_id or ""):
            return row
    return None


def _option_pairs(options: Any) -> list[list[str]]:
    out: list[list[str]] = []
    for item in options or []:
        if isinstance(item, (list, tuple)) and len(item) == 2:
            label = str(item[0] or "").strip()
            value = str(item[1] or "").strip()
            if value:
                out.append([label or value, value])
    return out


def _bundled_tribunal_options() -> dict[str, dict[str, list[list[str]]]]:
    out: dict[str, dict[str, list[list[str]]]] = {
        "itat": {"bench": [], "appeal_type": []},
        "gstat": {"bench": [], "case_type": [], "search_type": []},
        "cestat": {"bench": [], "search_by": [], "case_type": []},
    }
    try:
        from automation.itat_case_status import BENCH_OPTIONS, TYPE_OPTIONS
        out["itat"]["bench"] = _option_pairs(BENCH_OPTIONS)
        out["itat"]["appeal_type"] = _option_pairs(TYPE_OPTIONS)
    except Exception:
        pass
    try:
        from automation.gstat_case_status import (
            CASE_TYPE_OPTIONS,
            LOCATION_OPTIONS,
            SEARCH_TYPE_OPTIONS,
        )
        out["gstat"]["bench"] = _option_pairs(LOCATION_OPTIONS)
        out["gstat"]["case_type"] = _option_pairs(CASE_TYPE_OPTIONS)
        out["gstat"]["search_type"] = _option_pairs(SEARCH_TYPE_OPTIONS)
    except Exception:
        pass
    try:
        from automation.cestat_case_status import (
            BENCH_OPTIONS,
            CASE_TYPE_OPTIONS,
            SEARCH_OPTIONS,
        )
        out["cestat"]["bench"] = _option_pairs(BENCH_OPTIONS)
        out["cestat"]["search_by"] = _option_pairs(
            [item for item in SEARCH_OPTIONS if item[1] in ("dno", "cno")]
        ) or [["Diary No", "dno"], ["Case No", "cno"]]
        out["cestat"]["case_type"] = _option_pairs(CASE_TYPE_OPTIONS)
    except Exception:
        pass
    return out


def _tribunal_options_payload(store) -> dict[str, Any]:
    bundled = _bundled_tribunal_options()
    cached = store.gstat_form_options()
    gstat = {}
    for key in ("bench", "case_type", "search_type"):
        cached_pairs = _option_pairs(cached.get(key) or [])
        gstat[key] = cached_pairs or bundled["gstat"][key]
    gstat["fetched"] = str(cached.get("fetched") or "")
    return {
        "itat": bundled["itat"],
        "gstat": gstat,
        "cestat": bundled["cestat"],
    }


def _match_option(options: list[list[str]], value: Any) -> tuple[str, str]:
    text = str(value or "").strip()
    if not text:
        return "", ""
    for label, val in options:
        if val == text or label.lower() == text.lower():
            return str(label), str(val)
    norm = re.sub(r"[^a-z0-9]", "", text.lower())
    if not norm:
        return "", ""
    for label, val in options:
        if re.sub(r"[^a-z0-9]", "", str(label).lower()) == norm:
            return str(label), str(val)
    for label, val in options:
        if norm in re.sub(r"[^a-z0-9]", "", str(label).lower()):
            return str(label), str(val)
    return "", ""


def _resolve_required_option(
    options: list[list[str]], value: Any, error: str
) -> tuple[str, str]:
    text = str(value or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail=error)
    if not options:
        return text, text
    label, val = _match_option(options, text)
    if not val:
        raise HTTPException(status_code=400, detail=error)
    return label, val


def _input_value(body: TribunalCaseInput, name: str, fallback: Any = "") -> str:
    value = getattr(body, name, None)
    if value is None:
        return str(fallback or "").strip()
    return str(value).strip()


def _normalise_tribunal_input(
    module: str, body: TribunalCaseInput, existing: dict | None = None
) -> dict[str, str]:
    """Validate one tribunal form and return the fields to store."""
    existing = existing or {}
    options = _bundled_tribunal_options()[module]
    client_name = _input_value(body, "client_name", existing.get("client_name"))
    notes = _input_value(body, "notes", existing.get("notes"))

    if module == "itat":
        bench_raw = _input_value(body, "bench", existing.get("bench"))
        bench_label, bench = _resolve_required_option(
            options["bench"], bench_raw, "Choose a valid ITAT bench."
        )
        type_raw = _input_value(body, "appeal_type", existing.get("appeal_type"))
        type_label, appeal_type = _resolve_required_option(
            options["appeal_type"], type_raw, "Choose a valid appeal type."
        )
        if body.appeal_number_raw is not None:
            raw_number = str(body.appeal_number_raw).strip()
        elif body.appeal_number is not None:
            raw_number = str(body.appeal_number).strip()
        else:
            raw_number = str(
                existing.get("appeal_number_raw")
                or existing.get("appeal_number")
                or ""
            ).strip()
        raw_number = re.sub(r"\s+", " ", raw_number).strip()
        if not raw_number:
            raise HTTPException(status_code=400, detail="Enter the appeal number.")
        year = _input_value(body, "year", existing.get("year"))
        if not year:
            raise HTTPException(status_code=400, detail="Enter the year.")
        short = _BENCH_SHORT.get(bench_label, (bench_label or bench)[:3].upper())
        return {
            "bench": bench,
            "bench_label": bench_label,
            "appeal_type": appeal_type,
            "appeal_type_label": type_label,
            "appeal_number_raw": raw_number,
            "appeal_number": f"{appeal_type} {raw_number}/{short}/{year}",
            "year": year,
            "client_name": client_name,
            "notes": notes,
        }

    if module == "gstat":
        bench_raw = _input_value(body, "bench", existing.get("bench"))
        if not bench_raw:
            raise HTTPException(status_code=400, detail="Choose a valid GSTAT bench.")
        if options["bench"]:
            bench_label, bench = _match_option(options["bench"], bench_raw)
            if not bench:
                # The desktop dialog allows a bench typed by name; the fetcher
                # resolves it against the live portal form.
                bench_label, bench = bench_raw, bench_raw
        else:
            bench_label, bench = bench_raw, bench_raw
        ctype_raw = _input_value(body, "case_type", existing.get("case_type"))
        ctype_label, case_type = _resolve_required_option(
            options["case_type"], ctype_raw, "Choose a valid case type."
        )
        stype_raw = _input_value(body, "search_type", existing.get("search_type"))
        stype_label, search_type = _resolve_required_option(
            options["search_type"], stype_raw, "Choose a valid search type."
        )
        search_value = _input_value(
            body, "search_value", existing.get("search_value")
        )
        if not search_value:
            raise HTTPException(status_code=400, detail="Enter the search value.")
        year = _input_value(body, "year", existing.get("year"))
        if not year:
            raise HTTPException(status_code=400, detail="Enter the year.")
        return {
            "bench": bench,
            "bench_label": bench_label,
            "case_type": case_type,
            "case_type_label": ctype_label,
            "search_type": search_type,
            "search_type_label": stype_label,
            "search_value": search_value,
            "year": year,
            "client_name": client_name,
            "notes": notes,
        }

    if module == "cestat":
        bench_raw = _input_value(body, "bench", existing.get("bench"))
        bench_label, bench = _resolve_required_option(
            options["bench"], bench_raw, "Choose a valid CESTAT bench."
        )
        search_raw = _input_value(body, "search_by", existing.get("search_by"))
        search_label, search_by = _resolve_required_option(
            options["search_by"], search_raw, "Choose Diary No or Case No."
        )
        number = _input_value(body, "number", existing.get("number"))
        number = re.sub(r"\s+", "", number)
        if not number.isdigit() or len(number) > 6:
            raise HTTPException(status_code=400, detail="Number must be 1 to 6 digits.")
        year = _input_value(body, "year", existing.get("year"))
        if len(year) != 4 or not year.isdigit():
            raise HTTPException(status_code=400, detail="Year must be 4 digits.")
        ctype_raw = _input_value(body, "case_type", existing.get("case_type"))
        if not ctype_raw and search_by != "cno":
            ctype_raw = "Customs"
        if not ctype_raw:
            raise HTTPException(status_code=400, detail="Choose a valid case type.")
        ctype_label, case_type = _resolve_required_option(
            options["case_type"], ctype_raw, "Choose a valid case type."
        )
        return {
            "bench": bench,
            "bench_label": bench_label,
            "search_by": search_by,
            "search_by_label": search_label,
            "case_type": case_type,
            "case_type_label": ctype_label,
            "number": number,
            "year": year,
            "client_name": client_name,
            "notes": notes,
        }

    raise HTTPException(status_code=404, detail="That tribunal forum was not found.")


def _create_tribunal_case(store, module: str, fields: dict[str, str]) -> dict:
    case_id = f"{module}_{uuid.uuid4().hex[:10]}"
    row: dict[str, Any] = {
        "id": case_id,
        **fields,
        "case_status": "Not fetched",
        "next_hearing": "",
        "last_fetched": "",
    }
    if module == "itat":
        row.setdefault("parties_raw", "")
        return store.add_itat_case(row)
    if module == "gstat":
        row.setdefault("name", "")
        row.setdefault("court", "")
        row.setdefault("filing_no", "")
        return store.add_gstat_case(row)
    row.setdefault("diary_no", "")
    row.setdefault("case_no", "")
    row.setdefault("case_type_text", "")
    row.setdefault("name", "")
    row.setdefault("respondent", "")
    row.setdefault("bench_type", "")
    row.setdefault("court", "")
    row.setdefault("details_url", "")
    return store.add_cestat_case(row)


def _update_tribunal_case(
    store, module: str, case_id: str, fields: dict[str, str]
) -> bool:
    if module == "itat":
        return store.update_itat_case(case_id, **fields)
    if module == "gstat":
        return store.update_gstat_case(case_id, **fields)
    return store.update_cestat_case(case_id, **fields)


def _delete_tribunal_case(store, module: str, case_id: str) -> bool:
    if module == "itat":
        return store.delete_itat_case(case_id)
    if module == "gstat":
        return store.delete_gstat_case(case_id)
    return store.delete_cestat_case(case_id)


def _tribunal_fetch_params(module: str, row: dict) -> dict[str, Any]:
    if module == "itat":
        number = row.get("appeal_number_raw") or row.get("appeal_number") or ""
        return {
            "bench": str(row.get("bench") or "209"),
            "appeal_type": str(row.get("appeal_type") or "ITA"),
            "appeal_number": str(number),
            "year": str(row.get("year") or ""),
            "max_attempts": 6,
            "pace_ms": 4000,
            "wait_ms": 3500,
            "wall_limit_s": 300,
            "headless": True,
        }
    if module == "gstat":
        return {
            "bench": str(row.get("bench") or ""),
            "case_type": str(row.get("case_type") or "1"),
            "year": str(row.get("year") or ""),
            "search_type": str(row.get("search_type") or "1"),
            "search_value": str(row.get("search_value") or ""),
            "max_attempts": 6,
            "pace_ms": 3000,
            "wall_limit_s": 240,
            "headless": True,
        }
    number = str(row.get("number") or "")
    year = str(row.get("year") or "")
    try:
        from automation.eproc_scheduler import cestat_search_params
        params = cestat_search_params(row, number, year)
    except Exception:
        params = {
            "bench": str(row.get("bench") or ""),
            "search_by": str(row.get("search_by") or "dno"),
            "number": number,
            "year": year,
            "case_type": row.get("case_type") or None,
        }
    params.update({
        "max_attempts": 6,
        "pace_ms": 3500,
        "wall_limit_s": 240,
        "headless": True,
    })
    return params


def _run_tribunal_fetch(module: str, params: dict[str, Any]) -> dict:
    """Run one Qt-free tribunal fetcher; monkeypatched in tests (never live)."""
    if module == "itat":
        from automation.itat_case_status import fetch_itat_case_status as fetcher
    elif module == "gstat":
        from automation.gstat_case_status import fetch_gstat_case_status as fetcher
    elif module == "cestat":
        from automation.cestat_case_status import fetch_cestat_case_status as fetcher
    else:
        raise ValueError("unknown tribunal forum")

    async def _invoke() -> dict:
        try:
            res = fetcher(log=lambda _m: None, **params)
        except TypeError:
            res = fetcher(**params)
        if hasattr(res, "__await__"):
            res = await res
        return res if isinstance(res, dict) else {"ok": False, "rows": []}

    return asyncio.run(_invoke())


_BAD_INPUT_TEXT = {
    "bench": "The bench saved for this case is not one the CESTAT portal accepts. Edit the case and pick the bench again.",
    "search_by": "This case's search type is not one the CESTAT portal accepts. Edit the case and pick it again.",
    "number": "The case or diary number must be 1 to 6 digits. Edit the case and correct the number.",
    "year": "The year must be four digits. Edit the case and correct the year.",
    "case_type": "The case type saved for this case is not one the CESTAT portal accepts. Edit the case and pick a case type again.",
}

_FETCH_FAILURE_TEXT = {
    "captcha_failed": "The portal kept refusing the security code. Please fetch again in a few minutes.",
    "portal_error": "The portal did not answer as expected. Please fetch again later.",
    "detail_missing": "A matching case was found but its detail page could not be read. Please fetch again later.",
    "wall-limit": "The fetch took too long and was stopped. Please try again later.",
    "exhausted": "The portal kept refusing the security code. Please fetch again in a few minutes.",
}


def _tribunal_failure_message(result: dict) -> str:
    reason = str(result.get("reason") or "").strip()
    if reason == "bad_input":
        fields = [f for f in (result.get("fields") or []) if f in _BAD_INPUT_TEXT]
        if fields:
            return " ".join(_BAD_INPUT_TEXT[f] for f in fields)
        return (
            "Some details of this case are not what the portal expects. "
            "Edit the case and check the bench, number and year."
        )
    if reason in _FETCH_FAILURE_TEXT:
        return _FETCH_FAILURE_TEXT[reason]
    if reason.startswith("unavailable:"):
        return "The tribunal fetch module is not available in this build."
    if reason.startswith("missing-"):
        return (
            "Some details of this case are missing or not accepted by the "
            "portal. Edit the case and check the bench, case type and year."
        )
    return "The fetch did not complete. Please check the case details and try again."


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
        "itat_cases": [
            _serialize_tribunal_row("itat", row) for row in store.itat_cases()
        ],
        "gstat_cases": [
            _serialize_tribunal_row("gstat", row) for row in store.gstat_cases()
        ],
        "cestat_cases": [
            _serialize_tribunal_row("cestat", row) for row in store.cestat_cases()
        ],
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


@router.get("/tribunals/options")
def tribunal_options(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    return _tribunal_options_payload(store)


@router.post("/tribunals/{module}", status_code=201)
def create_tribunal_case(
    module: str,
    body: TribunalCaseInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    module = (module or "").strip().lower()
    if module not in TRIBUNAL_MODULES:
        raise HTTPException(status_code=404, detail="That tribunal forum was not found.")
    fields = _normalise_tribunal_input(module, body)
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    row = _create_tribunal_case(store, module, fields)
    return {"case": _serialize_tribunal_row(module, row)}


@router.put("/tribunals/{module}/{case_id}")
def update_tribunal_case(
    module: str,
    case_id: str,
    body: TribunalCaseInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    module = (module or "").strip().lower()
    if module not in TRIBUNAL_MODULES:
        raise HTTPException(status_code=404, detail="That tribunal forum was not found.")
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    existing = _find_tribunal_row(store, module, case_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="That tribunal case was not found.")
    fields = _normalise_tribunal_input(module, body, existing=existing)
    if not _update_tribunal_case(store, module, case_id, fields):
        raise HTTPException(status_code=404, detail="That tribunal case was not found.")
    updated = _find_tribunal_row(store, module, case_id)
    return {
        "case": _serialize_tribunal_row(module, updated) if updated is not None else None
    }


@router.delete("/tribunals/{module}/{case_id}")
def delete_tribunal_case(
    module: str,
    case_id: str,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    module = (module or "").strip().lower()
    if module not in TRIBUNAL_MODULES:
        raise HTTPException(status_code=404, detail="That tribunal forum was not found.")
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    if not _delete_tribunal_case(store, module, case_id):
        raise HTTPException(status_code=404, detail="That tribunal case was not found.")
    return {"ok": True}


@router.post("/tribunals/{module}/{case_id}/fetch")
def fetch_tribunal_case(
    module: str,
    case_id: str,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    module = (module or "").strip().lower()
    if module not in TRIBUNAL_MODULES:
        raise HTTPException(status_code=404, detail="That tribunal forum was not found.")
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    row = _find_tribunal_row(store, module, case_id)
    if row is None:
        raise HTTPException(status_code=404, detail="That tribunal case was not found.")

    params = _tribunal_fetch_params(module, row)
    try:
        result = _run_tribunal_fetch(module, params)
    except Exception as exc:
        result = {
            "ok": False,
            "reason": f"error:{exc.__class__.__name__}",
            "rows": [],
        }
    if not isinstance(result, dict):
        result = {"ok": False, "reason": "error:invalid-result", "rows": []}

    if not result.get("ok"):
        return {
            "ok": False,
            "module": module,
            "case_id": case_id,
            "reason": str(result.get("reason") or "failed"),
            "fields": list(result.get("fields") or []),
            "message": _tribunal_failure_message(result),
        }

    if module == "gstat":
        options = result.get("options")
        if isinstance(options, dict) and options.get("bench"):
            try:
                store.save_gstat_form_options(options)
            except Exception:
                pass

    rows = [r for r in (result.get("rows") or []) if isinstance(r, dict)]
    if rows:
        next_hearing = str(rows[0].get("next_hearing") or "").strip()
        previous = str(row.get("next_hearing") or "")
        try:
            store.record_hearing_change(
                f"{module}:{case_id}", previous, next_hearing
            )
        except Exception:
            pass

    try:
        from automation.eproc_scheduler import apply_litigation_fetch
        changed = apply_litigation_fetch(store, module, case_id, result)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="The fetched case details could not be saved.",
        ) from None
    updated = _find_tribunal_row(store, module, case_id)
    next_hearing = str(rows[0].get("next_hearing") or "").strip() if rows else ""
    if rows:
        message = (
            f"Case status refreshed. Next hearing: {next_hearing}."
            if next_hearing
            else "Case status refreshed."
        )
    else:
        message = "No record was found for this case. The case status was updated."
    return {
        "ok": True,
        "changed": bool(changed),
        "module": module,
        "case_id": case_id,
        "reason": str(result.get("reason") or ""),
        "message": message,
        "case": _serialize_tribunal_row(module, updated) if updated is not None else None,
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


@router.delete("/hearings")
def remove_hearing(
    body: HearingDeleteInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    case_uid = (body.case_uid or "").strip()
    date_label = (body.date_label or "").strip()
    if not case_uid or not date_label:
        raise HTTPException(status_code=400, detail="Choose a case and hearing date.")
    ctx = get_ctx(request)
    store = LitigationStore(ctx.vault)
    if date_label not in store.hearings(case_uid):
        raise HTTPException(status_code=404, detail="That hearing date was not found.")
    store.remove_hearing(case_uid, date_label)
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
