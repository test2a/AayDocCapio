# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read-only workspace tools for GST, litigation, computation and tax (F-75).

These tools reuse the Qt-free helper functions behind the web workspace API.
They never write files, never launch a browser and never return raw portal
responses or local absolute paths.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, timedelta
from typing import Any

from core.gst_reports import registry as gst_report_registry
from core.gst_reports.context import ReportContext
from core.gst_returns import query as gst_query
from core.gst_returns.helpers import financial_year_choices
from core.gst_returns.model import FiscalYear, period_sort_key
from server.routers import computation as computation_router
from server.routers import gst as gst_router
from server.routers import litigation as litigation_router
from server.routers import proceedings as proceedings_router
from server.routers import tax as tax_router
from server.routers._deps import client_display_map, download_root

from .redaction import PROCEEDING_SECRET_KEYS
from .registry import (
    INVALID_ARGUMENTS,
    NOT_FOUND,
    ToolError,
    ToolRegistry,
    ToolSpec,
    object_schema,
)
from .tools_clients import _call, _from_http, require_client

_EXTRA_STRIP_KEYS = PROCEEDING_SECRET_KEYS | frozenset({
    "detail_url",
    "portal_url",
    "proc_dir",
    "raw_json",
    "raw_html",
})


def _strip_keys(value: Any, keys: frozenset[str] | set[str], *, _depth: int = 0) -> Any:
    if _depth > 20:
        return None
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if str(key) in keys:
                continue
            out[key] = _strip_keys(item, keys, _depth=_depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [_strip_keys(item, keys, _depth=_depth + 1) for item in value]
    return value


# ---------------------------------------------------------------------------
# GST
# ---------------------------------------------------------------------------

def tool_gst_overview(ctx, args: dict[str, Any]) -> dict[str, Any]:
    client = require_client(ctx.vault, args.get("client_id", ""))
    root = download_root(ctx.vault)
    client_dir = gst_query.client_folder(root, client)
    query_fy = str(args.get("fy") or "").strip()
    fy_choices = financial_year_choices(date.today().year)

    records = _call(gst_router._safe_find_returns, client_dir, fy=query_fy or None)
    return_rows: list[tuple[tuple[int, int], dict]] = []
    for record in records:
        data = gst_router._serialize_return(record)
        if data is None:
            continue
        return_rows.append((period_sort_key(record.period_key), data))
    return_rows.sort(key=lambda item: item[0], reverse=True)

    windows = _call(gst_router._safe_find_ledgers, client_dir)
    ledgers = [
        item for item in (gst_router._serialize_ledger(w) for w in windows)
        if item is not None
    ]
    ledgers.sort(
        key=lambda item: (item["start"], item["end"], item["ledger_code"]),
        reverse=True,
    )

    reports = [
        {
            "code": spec.code,
            "title": spec.title,
            "description": spec.description,
            "needs": list(spec.needs),
            "grain": spec.grain,
        }
        for spec in gst_report_registry.reports()
    ]
    gstins = sorted({
        str(record.gstin or "").strip()
        for record in records
        if str(record.gstin or "").strip()
    } | {
        str(window.gstin or "").strip()
        for window in windows
        if str(window.gstin or "").strip()
    })
    returns = [data for _key, data in return_rows]
    payload = {
        "client_id": str(client.get("id") or ""),
        "fy": query_fy,
        "fy_choices": fy_choices,
        "gstins": gstins,
        "returns": returns,
        "ledgers": ledgers,
        "reports": reports,
        "counts": {"returns": len(returns), "ledgers": len(ledgers)},
    }
    if ctx.full_data_enabled:
        payload["client_dir"] = client_dir
    return payload


def tool_gst_return_preview(ctx, args: dict[str, Any]) -> dict[str, Any]:
    client = require_client(ctx.vault, args.get("client_id", ""))
    root = download_root(ctx.vault)
    client_dir = gst_query.client_folder(root, client)

    wanted_fy = str(args.get("fy") or "").strip() or None
    wanted_period = str(args.get("period") or "").strip() or None
    wanted_code = str(args.get("report_code") or "").strip() or None
    try:
        matches = gst_query.records_for(
            client_dir,
            fy=wanted_fy,
            period=wanted_period,
            report_code=wanted_code,
        )
    except Exception:
        matches = gst_router._scan_returns(
            client_dir,
            fy=wanted_fy,
            period=wanted_period,
            report_code=wanted_code,
        )
    wanted_gstin = str(args.get("gstin") or "").strip()
    if wanted_gstin:
        matches = [record for record in matches if record.gstin == wanted_gstin]
    if not matches:
        raise ToolError(NOT_FOUND, "That return was not found on the server.")
    record = matches[0]
    meta = gst_router._serialize_return(record) or {}
    try:
        tables = gst_query.preview_tables(client_dir, record)
        payload = [table.to_dict() for table in tables]
    except Exception:
        raise ToolError(
            INVALID_ARGUMENTS, "This return could not be previewed."
        ) from None
    return {
        "return": meta,
        "tables": payload,
        "count": len(payload),
    }


def _serialize_report_result(result) -> dict[str, Any]:
    return {
        "code": str(result.code or ""),
        "title": str(result.title or ""),
        "subtitle": str(result.subtitle or ""),
        "complete": bool(result.complete),
        "kpis": [asdict(kpi) for kpi in result.kpis],
        "findings": [asdict(finding) for finding in result.findings],
        "sections": [section.to_dict() for section in result.sections],
        "coverage": [cell.to_dict() for cell in result.coverage],
        "gaps": [cell.to_dict() for cell in result.gaps],
        "readme": [
            {"column": str(a), "meaning": str(b), "reference": str(c)}
            for a, b, c in (result.readme or [])
        ],
    }


def tool_gst_report(ctx, args: dict[str, Any]) -> dict[str, Any]:
    client = require_client(ctx.vault, args.get("client_id", ""))
    fy = str(args.get("fy") or "").strip()
    try:
        fiscal = FiscalYear.parse(fy)
    except ValueError:
        raise ToolError(INVALID_ARGUMENTS, "Choose a valid financial year.") from None
    report_code = str(args.get("report_code") or "").strip()
    try:
        spec = gst_report_registry.get_report(report_code)
    except KeyError:
        raise ToolError(NOT_FOUND, "Report not found.") from None

    root = download_root(ctx.vault)
    client_dir = gst_query.client_folder(root, client)
    records = _call(gst_router._safe_find_returns, client_dir, fy=fiscal.key)
    gstins = sorted({
        str(record.gstin or "").strip()
        for record in records
        if str(record.gstin or "").strip()
    })
    if not gstins:
        raise ToolError(
            INVALID_ARGUMENTS,
            "No GST returns are stored for this client and year.",
        )
    chosen = str(args.get("gstin") or "").strip()
    if chosen:
        if chosen not in gstins:
            raise ToolError(
                INVALID_ARGUMENTS,
                "No stored returns were found for that GSTIN.",
            )
    else:
        chosen = gstins[0]

    context = ReportContext(
        client_dir,
        chosen,
        fiscal.key,
        client_name=str(client.get("name") or ""),
    )
    try:
        result = spec.build(context)
    except ValueError as exc:
        detail = str(exc).strip() or "The report could not be generated."
        raise ToolError(INVALID_ARGUMENTS, detail) from None
    except Exception:
        raise ToolError(
            INVALID_ARGUMENTS,
            "The report could not be generated. Make sure the needed "
            "GST returns are downloaded.",
        ) from None
    data = _serialize_report_result(result)
    data["fy"] = fiscal.key
    data["gstin"] = chosen
    data["client_id"] = str(client.get("id") or "")
    if ctx.full_data_enabled:
        data["client_dir"] = client_dir
    return {"report": data}


# ---------------------------------------------------------------------------
# Litigation and proceedings
# ---------------------------------------------------------------------------

def tool_litigation_overview(ctx, args: dict[str, Any]) -> dict[str, Any]:
    payload = _call(litigation_router._litigation_payload, ctx)
    cases = list(payload.get("cases") or [])
    events = list(payload.get("events") or [])
    matters = list(payload.get("matters") or [])
    return {
        "kpis": payload.get("kpis") or {},
        "breakdown": payload.get("breakdown") or {},
        "cases": cases,
        "events": events,
        "matters": matters,
        "fee_totals": payload.get("fee_totals") or {},
        "all_fee_totals": payload.get("all_fee_totals") or {},
        "module_labels": payload.get("module_labels") or {},
        "event_kind_labels": payload.get("event_kind_labels") or {},
        "counts": {
            "cases": len(cases),
            "events": len(events),
            "matters": len(matters),
        },
    }


def tool_litigation_matters(ctx, args: dict[str, Any]) -> dict[str, Any]:
    payload = _call(litigation_router._litigation_payload, ctx)
    matters = list(payload.get("matters") or [])
    fees = list(payload.get("fees") or [])
    query = str(args.get("query") or "").strip().lower()
    client_id = str(args.get("client_id") or "").strip()
    pan_filter = ""
    if client_id:
        client = require_client(ctx.vault, client_id)
        pan_filter = str(client.get("pan") or "").strip().upper()
    if query or pan_filter:
        filtered = []
        for matter in matters:
            if pan_filter and str(matter.get("client_pan") or "").upper() != pan_filter:
                continue
            if query:
                haystack = " ".join([
                    str(matter.get("title") or ""),
                    str(matter.get("client_name") or ""),
                    str(matter.get("description") or ""),
                    str(matter.get("id") or ""),
                ]).lower()
                if query not in haystack:
                    continue
            filtered.append(matter)
        matters = filtered
    limit = int(args.get("limit") or 100)
    limit = max(1, min(limit, 500))
    matter_ids = {str(m.get("id") or "") for m in matters}
    fees = [fee for fee in fees if str(fee.get("matter_id") or "") in matter_ids]
    matter_ids = {str(m.get("id") or "") for m in payload.get("matters") or []}
    all_fee_totals = payload.get("all_fee_totals") or {}
    fee_totals = {
        mid: total
        for mid, total in (payload.get("fee_totals") or {}).items()
        if mid in matter_ids or mid in {str(m.get("id") or "") for m in matters}
    }
    total = len(matters)
    return {
        "matters": matters[:limit],
        "fees": fees,
        "fee_totals": fee_totals,
        "all_fee_totals": all_fee_totals,
        "count": min(total, limit),
        "total": total,
    }


def tool_computation_get(ctx, args: dict[str, Any]) -> dict[str, Any]:
    client = require_client(ctx.vault, args.get("client_id", ""))
    option = _call(
        computation_router._select_year,
        str(args.get("year_type") or ""),
        str(args.get("value") or ""),
    )
    chosen_type = option["year_type"]
    chosen_value = option["value"]
    root = download_root(ctx.vault)
    ay_dir = computation_router._year_dir(root, client, chosen_type, chosen_value)
    coverage = computation_router.find_sources(ay_dir, chosen_value)
    coverage_data = _call(computation_router._coverage_payload, coverage)
    base = {
        "client_id": str(client.get("id") or ""),
        "client_name": str(client.get("name") or ""),
        "year_type": chosen_type,
        "value": chosen_value,
        "label": option["label"],
        "coverage": coverage_data,
    }
    if ctx.full_data_enabled:
        base["ay_dir"] = ay_dir
    if not coverage.itr_json:
        return {
            **base,
            "available": False,
            "message": "ITR JSON is required to build the computation.",
            "rows_a": [],
            "rows_b": [],
            "reconciliation": [],
            "ais_item_count": 0,
            "gaps": list(coverage.gaps or []),
        }
    comp = _call(computation_router._build_from_sources, client, chosen_value, coverage)
    return {
        **base,
        "available": True,
        "message": computation_router.describe_coverage(coverage),
        "rows_a": computation_router._serialize_rows_a(comp),
        "rows_b": computation_router._serialize_rows_b(comp),
        "reconciliation": computation_router._serialize_reconciliation(comp),
        "ais_item_count": len(comp.ais_items),
        "gaps": list(comp.gaps),
    }


# ---------------------------------------------------------------------------
# Income tax status and challans
# ---------------------------------------------------------------------------

def tool_income_tax_return_status(ctx, args: dict[str, Any]) -> dict[str, Any]:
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
        pan_key = tax_router._text(client.get("pan")).strip().upper()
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
                "client_id": tax_router._text(client.get("id")) if client else "",
                "name": tax_router._text(client.get("name")) if client else "",
                "year": ay_label,
                "status": tax_router._text(entry.get("status")),
                "status_date": tax_router._text(entry.get("status_date")),
                "filing_date": tax_router._text(entry.get("filing_date")),
                "ack_no": tax_router._text(entry.get("ack_no")),
                "section": tax_router._text(entry.get("section")),
                "revised_section": tax_router._text(entry.get("revised_section")),
                "refund_status": tax_router._text(entry.get("refund_status")),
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
    year_filter = str(args.get("year") or "").strip()
    client_filter = str(args.get("client_id") or "").strip()
    rows = all_rows
    if year_filter:
        rows = [row for row in rows if row["year"] == year_filter]
    if client_filter:
        rows = [row for row in rows if row["client_id"] == client_filter]
    rows.sort(key=lambda row: (row["year"], row["pan"]), reverse=True)
    return {
        "years": sorted_years,
        "year_options": tax_router._return_status_year_options(),
        "rows": rows,
        "count": len(rows),
    }


def tool_challans_list(ctx, args: dict[str, Any]) -> dict[str, Any]:
    kind = str(args.get("kind") or "income_tax").strip().lower()
    doc_type = {"income_tax": "Income Tax", "tds": "TDS/TCS"}.get(kind)
    if doc_type is None:
        raise ToolError(INVALID_ARGUMENTS, "Choose kind 'income_tax' or 'tds'.")

    root = download_root(ctx.vault)
    if not root or not __import__("os").path.isdir(root):
        return {"challans": [], "count": 0}
    try:
        from automation.challan_index import (
            format_size,
            format_timestamp,
            scan_saved_challans,
        )
    except Exception:
        raise ToolError(NOT_FOUND, "The challan index is not available.") from None

    records = scan_saved_challans(root, ctx.vault.get_all_assessees())
    display_map = client_display_map(ctx.vault)
    year_filter = str(args.get("year") or "").strip()
    client_filter = str(args.get("client_id") or "").strip()
    limit = int(args.get("limit") or 100)
    limit = max(1, min(limit, 500))

    challans: list[dict[str, Any]] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        if tax_router._text(record.get("doc_type")) != doc_type:
            continue
        rel = tax_router._safe_relative_path(root, tax_router._text(record.get("path")))
        if rel is None:
            continue
        identity = tax_router._text(record.get("client_id")).strip().upper()
        vault_client = display_map.get(identity) if identity else None
        if isinstance(vault_client, dict):
            mapped_id = tax_router._text(vault_client.get("id"))
            mapped_name = tax_router._text(vault_client.get("name"))
        else:
            mapped_id = ""
            mapped_name = ""
        if client_filter and mapped_id != client_filter:
            continue
        rec_year = tax_router._text(record.get("year"))
        if year_filter and rec_year != year_filter:
            continue
        filename = tax_router._text(record.get("filename")) or rel.rsplit("/", 1)[-1]
        client_name = mapped_name or tax_router._text(record.get("client_name"))
        row = {
            "rel_path": rel,
            "filename": filename,
            "client_id": mapped_id,
            "client_label": tax_router._text(record.get("client_label")),
            "client_name": client_name,
            "year": rec_year,
            "status": tax_router._text(record.get("status")),
            "doc_type": tax_router._text(record.get("doc_type")),
            "payment_type": tax_router._text(record.get("payment_type")),
            "size_label": format_size(record.get("size", 0)),
            "modified": format_timestamp(record.get("mtime")),
        }
        if ctx.full_data_enabled:
            row["path"] = tax_router._text(record.get("path"))
        challans.append(row)
        if len(challans) >= limit:
            break
    return {"challans": challans, "count": len(challans)}


def tool_proceedings_list(ctx, args: dict[str, Any]) -> dict[str, Any]:
    module = str(args.get("module") or "all").strip().lower()
    if module not in ("all", "income_tax", "gst"):
        raise ToolError(
            INVALID_ARGUMENTS, "Choose module 'all', 'income_tax' or 'gst'."
        )
    query = str(args.get("query") or "").strip().lower()
    limit = int(args.get("limit") or 100)
    limit = max(1, min(limit, 500))

    full = bool(ctx.full_data_enabled)
    out: list[dict[str, Any]] = []
    if module in ("all", "income_tax"):
        eproc_cases = _call(proceedings_router._load_eproc_cases, ctx)
        for case in eproc_cases:
            item = proceedings_router._eproc_case_dict(case, eproc_cases)
            if full:
                item["proc_dir"] = str(getattr(case, "proc_dir", "") or "")
            else:
                item = _strip_keys(item, _EXTRA_STRIP_KEYS)
            item = {"module": "income_tax", **item}
            out.append(item)
    if module in ("all", "gst"):
        gst_cases = _call(proceedings_router._load_gst_cases, ctx)
        for case in gst_cases:
            item = proceedings_router._gst_case_dict(case)
            if not full:
                item = _strip_keys(item, _EXTRA_STRIP_KEYS)
            item = {"module": "gst", **item}
            out.append(item)

    if query:
        filtered = []
        for item in out:
            haystack = " ".join(
                str(item.get(key) or "")
                for key in (
                    "id", "case_id", "title", "client_name", "reference",
                    "notice_type", "gstin", "client_key", "section",
                )
            ).lower()
            if query in haystack:
                filtered.append(item)
        out = filtered
    total = len(out)
    out = out[:limit]
    return {"cases": out, "count": len(out), "total": total}


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

def register_workspace_tools(registry: ToolRegistry) -> None:
    client_id_prop = {
        "type": "string",
        "minLength": 1,
        "maxLength": 120,
        "description": "Client id from clients_list.",
    }
    registry.register(ToolSpec(
        name="gst_overview",
        title="GST overview",
        description=(
            "List stored GST returns and ledger windows for a client, with the "
            "available GST reconciliation report types. Identifiers are masked "
            "unless trusted-agent full data access is enabled."
        ),
        tier="read",
        input_schema=object_schema({
            "client_id": client_id_prop,
            "fy": {
                "type": "string",
                "maxLength": 16,
                "description": "Optional financial year filter, for example '2024-25'.",
            },
        }, required=["client_id"]),
        handler=tool_gst_overview,
    ))
    registry.register(ToolSpec(
        name="gst_return_preview",
        title="Preview GST return",
        description=(
            "Preview parsed tables of one stored GST return. Choose the return with "
            "fy, period (YYYY-MM), report_code and/or gstin; the newest match is used."
        ),
        tier="read",
        input_schema=object_schema({
            "client_id": client_id_prop,
            "fy": {"type": "string", "maxLength": 16},
            "period": {"type": "string", "maxLength": 16,
                       "description": "Return period key, for example '2025-03'."},
            "report_code": {"type": "string", "maxLength": 20,
                            "description": "Return type code, for example GSTR1 or GSTR3B."},
            "gstin": {"type": "string", "maxLength": 20},
        }, required=["client_id"]),
        handler=tool_gst_return_preview,
    ))
    registry.register(ToolSpec(
        name="gst_report",
        title="Build GST reconciliation report",
        description=(
            "Build one GST reconciliation report from stored returns and return its "
            "tables, KPIs and coverage. No workbook is written. Report codes come "
            "from gst_overview."
        ),
        tier="read",
        input_schema=object_schema({
            "client_id": client_id_prop,
            "fy": {"type": "string", "minLength": 1, "maxLength": 16,
                   "description": "Financial year, for example '2024-25'."},
            "report_code": {"type": "string", "minLength": 1, "maxLength": 40,
                            "description": "Report code from gst_overview."},
            "gstin": {"type": "string", "maxLength": 20,
                      "description": "Optional GSTIN; defaults to the first stored one."},
        }, required=["client_id", "fy", "report_code"]),
        handler=tool_gst_report,
    ))
    registry.register(ToolSpec(
        name="litigation_overview",
        title="Litigation overview",
        description=(
            "Return litigation KPIs, cases, events and matters collected from "
            "downloaded documents and the litigation store."
        ),
        tier="read",
        input_schema=object_schema({}),
        handler=tool_litigation_overview,
    ))
    registry.register(ToolSpec(
        name="litigation_matters",
        title="Litigation matters",
        description="List litigation matters and their fees, optionally filtered.",
        tier="read",
        input_schema=object_schema({
            "client_id": {
                "type": "string",
                "maxLength": 120,
                "description": "Optional client id to filter by PAN.",
            },
            "query": {"type": "string", "maxLength": 200,
                      "description": "Optional text to search in matter title or client."},
            "limit": {"type": "integer", "minimum": 1, "maximum": 500},
        }),
        handler=tool_litigation_matters,
    ))
    registry.register(ToolSpec(
        name="computation_get",
        title="Income tax computation",
        description=(
            "Build the income tax computation for a client and assessment/tax year "
            "from downloaded ITR JSON, 26AS and AIS. No workbook is written."
        ),
        tier="read",
        input_schema=object_schema({
            "client_id": client_id_prop,
            "year_type": {
                "type": "string",
                "enum": ["AY", "TY"],
                "description": "Assessment year or tax year.",
            },
            "value": {
                "type": "string",
                "minLength": 1,
                "maxLength": 16,
                "description": "Year value, for example '2025-26'.",
            },
        }, required=["client_id", "year_type", "value"]),
        handler=tool_computation_get,
    ))
    registry.register(ToolSpec(
        name="income_tax_return_status",
        title="Income tax return status",
        description=(
            "Return saved income tax return filing status rows, optionally filtered "
            "by assessment year or client. PAN is masked unless trusted-agent "
            "full data access is enabled."
        ),
        tier="read",
        input_schema=object_schema({
            "year": {"type": "string", "maxLength": 16,
                     "description": "Optional assessment year filter."},
            "client_id": {"type": "string", "maxLength": 120,
                          "description": "Optional client id filter."},
        }),
        handler=tool_income_tax_return_status,
    ))
    registry.register(ToolSpec(
        name="challans_list",
        title="List saved challans",
        description=(
            "List saved Income Tax or TDS/TCS challan files with relative paths only."
        ),
        tier="read",
        input_schema=object_schema({
            "kind": {
                "type": "string",
                "enum": ["income_tax", "tds"],
                "description": "Which challan folder to list.",
            },
            "year": {"type": "string", "maxLength": 16,
                     "description": "Optional year filter."},
            "client_id": {"type": "string", "maxLength": 120,
                          "description": "Optional client id filter."},
            "limit": {"type": "integer", "minimum": 1, "maximum": 500},
        }, required=["kind"]),
        handler=tool_challans_list,
    ))
    registry.register(ToolSpec(
        name="proceedings_list",
        title="List proceedings",
        description=(
            "List saved Income Tax e-proceedings and GST proceedings cases. Portal "
            "links, passwords and recordings are removed unless trusted-agent "
            "full data access is enabled."
        ),
        tier="read",
        input_schema=object_schema({
            "module": {
                "type": "string",
                "enum": ["all", "income_tax", "gst"],
                "description": "Which proceeding type to list.",
            },
            "query": {"type": "string", "maxLength": 200,
                      "description": "Optional text to search in case fields."},
            "limit": {"type": "integer", "minimum": 1, "maximum": 500},
        }),
        handler=tool_proceedings_list,
    ))


__all__ = ["register_workspace_tools"]
