# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""GST workspace API for the web interface (F-74 Phase 3)."""

from __future__ import annotations

import mimetypes
import os
import shutil
import tempfile
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from core.batch_runner import mask_pan
from core.files import _is_link_like
from core.gst_reports import registry as gst_report_registry
from core.gst_reports import workbook as gst_workbook
from core.gst_reports.context import ReportContext
from core.gst_returns import query as gst_query
from core.gst_returns import registry as gst_returns_registry
from core.gst_returns import store as gst_store
from core.gst_returns.helpers import financial_year_choices
from core.gst_returns.model import (
    FiscalYear,
    LedgerWindow,
    Period,
    ReturnRecord,
    iter_periods,
    period_sort_key,
)
from server.auth import Session
from server.routers._deps import (
    download_root,
    get_ctx,
    require_auth_dep,
    require_client,
)

router = APIRouter(prefix="/api/gst", tags=["gst"])

_XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _basename(rel_path: str) -> str:
    return str(rel_path or "").replace("\\", "/").rsplit("/", 1)[-1]


def _report_title(code: str) -> str:
    try:
        return gst_returns_registry.get_report(code).display
    except Exception:
        return str(code or "")


def _file_entries(files) -> list[dict]:
    out: list[dict] = []
    for item in files or []:
        try:
            if isinstance(item, dict):
                rel_path = item.get("rel_path", "")
                fmt = item.get("format", "")
            else:
                rel_path = getattr(item, "rel_path", "")
                fmt = getattr(item, "format", "")
            rel_path = str(rel_path or "")
            if not rel_path:
                continue
            out.append({
                "name": _basename(rel_path),
                "rel_path": rel_path,
                "format": str(fmt or ""),
            })
        except Exception:
            continue
    return out


def _scan_returns(client_dir: str, *, fy: str | None = None,
                  period: str | None = None,
                  report_code: str | None = None) -> list[ReturnRecord]:
    """Read stored return metadata, skipping any malformed record."""
    root = gst_store.returns_root(client_dir)
    found: list[ReturnRecord] = []
    if not os.path.isdir(root):
        return found
    wanted_code = str(report_code or "").strip().upper()
    try:
        fy_names = sorted(os.listdir(root))
    except OSError:
        return found
    for fy_name in fy_names:
        fy_dir = os.path.join(root, fy_name)
        if not os.path.isdir(fy_dir):
            continue
        try:
            codes = sorted(os.listdir(fy_dir))
        except OSError:
            continue
        for code in codes:
            folder = os.path.join(fy_dir, code)
            if not os.path.isdir(folder):
                continue
            try:
                meta = gst_store.load_meta(folder)
            except Exception:
                continue
            payloads = meta.get("records", {})
            if not isinstance(payloads, dict):
                continue
            for payload in payloads.values():
                try:
                    record = ReturnRecord.from_dict(payload)
                except Exception:
                    continue
                if fy and record.fy_key != fy:
                    continue
                if period and record.period_key != period:
                    continue
                if wanted_code and str(record.report_code or "").upper() != wanted_code:
                    continue
                found.append(record)
    return found


def _safe_find_returns(client_dir: str, *, fy: str | None = None,
                       period: str | None = None,
                       report_code: str | None = None) -> list[ReturnRecord]:
    try:
        return gst_store.find_returns(
            client_dir, fy=fy, period=period, report_code=report_code)
    except Exception:
        return _scan_returns(
            client_dir, fy=fy, period=period, report_code=report_code)


def _scan_ledgers(client_dir: str) -> list[LedgerWindow]:
    root = gst_store.ledgers_root(client_dir)
    found: list[LedgerWindow] = []
    if not os.path.isdir(root):
        return found
    try:
        fy_names = sorted(os.listdir(root))
    except OSError:
        return found
    for fy_name in fy_names:
        fy_dir = os.path.join(root, fy_name)
        if not os.path.isdir(fy_dir):
            continue
        try:
            codes = sorted(os.listdir(fy_dir))
        except OSError:
            continue
        for code in codes:
            folder = os.path.join(fy_dir, code)
            if not os.path.isdir(folder):
                continue
            try:
                meta = gst_store.load_meta(folder)
            except Exception:
                continue
            payloads = meta.get("records", {})
            if not isinstance(payloads, dict):
                continue
            for payload in payloads.values():
                try:
                    found.append(LedgerWindow.from_dict(payload))
                except Exception:
                    continue
    return found


def _safe_find_ledgers(client_dir: str) -> list[LedgerWindow]:
    try:
        return gst_store.find_ledger_windows(client_dir)
    except Exception:
        return _scan_ledgers(client_dir)


def _serialize_return(record: ReturnRecord) -> dict | None:
    try:
        code = str(record.report_code or "")
        period_key = str(record.period_key or "")
        try:
            label = Period.parse(period_key, kind="month").label
        except Exception:
            label = period_key
        return {
            "report_code": code,
            "report_title": _report_title(code),
            "gstin": str(record.gstin or ""),
            "fy_key": str(record.fy_key or ""),
            "period_key": period_key,
            "period_label": label,
            "status": str(record.status or ""),
            "arn": str(record.arn or ""),
            "filed_on": str(record.filed_on or ""),
            "fetched_at": str(record.fetched_at or ""),
            "files": _file_entries(record.files),
        }
    except Exception:
        return None


def _serialize_ledger(window: LedgerWindow) -> dict | None:
    try:
        code = str(window.ledger_code or "")
        return {
            "ledger_code": code,
            "ledger_title": _report_title(code),
            "gstin": str(window.gstin or ""),
            "start": str(window.start or ""),
            "end": str(window.end or ""),
            "status": str(window.status or ""),
            "fetched_at": str(window.fetched_at or ""),
            "files": _file_entries(window.files),
        }
    except Exception:
        return None


def _resolve_client_file(client_dir: str, rel_path: str) -> Path:
    if not rel_path or not isinstance(rel_path, str) or "\x00" in rel_path:
        raise HTTPException(status_code=400, detail="Choose a file.")
    normalized = rel_path.replace("\\", "/")
    rel = Path(normalized)
    if rel.is_absolute() or rel.drive or ".." in rel.parts:
        raise HTTPException(status_code=400, detail="That file is not allowed.")

    base = Path(client_dir)
    try:
        if not base.is_dir():
            raise HTTPException(status_code=404, detail="That file was not found.")
        if _is_link_like(base):
            raise HTTPException(status_code=400, detail="That file is not allowed.")
        base_resolved = base.resolve()
        raw_target = base_resolved / rel
        if not os.path.lexists(raw_target):
            raise HTTPException(status_code=404, detail="That file was not found.")
        current = base_resolved
        for part in rel.parts:
            current = current / part
            if _is_link_like(current):
                raise HTTPException(status_code=400, detail="That file is not allowed.")
        target = raw_target.resolve()
    except HTTPException:
        raise
    except OSError:
        raise HTTPException(status_code=404, detail="That file was not found.") from None

    if target != base_resolved and base_resolved not in target.parents:
        raise HTTPException(status_code=400, detail="That file is not allowed.")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="That file was not found.")
    return target


class _CleanupReport:
    """Delete the temporary workbook and its folder after the download."""

    def __init__(self, path: str, temp_root: str):
        self.path = path
        self.temp_root = temp_root

    async def __call__(self) -> None:
        try:
            target = Path(self.path).resolve()
            root = Path(self.temp_root).resolve()
            if target != root and root in target.parents and target.exists():
                try:
                    target.unlink()
                except OSError:
                    pass
        except OSError:
            pass
        try:
            shutil.rmtree(self.temp_root, ignore_errors=True)
        except OSError:
            pass


class GstFetchBody(BaseModel):
    client_id: str = ""
    fy: str = ""
    report_codes: list[str] = Field(default_factory=list)
    period_keys: list[str] = Field(default_factory=list)
    full_year: bool = False


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/overview")
def gst_overview(request: Request, client_id: str = "", fy: str = "",
                 _session: Session = Depends(require_auth_dep)):
    ctx = get_ctx(request)
    client = require_client(ctx.vault, client_id)
    root = download_root(ctx.vault)
    client_dir = gst_query.client_folder(root, client)

    query_fy = str(fy or "").strip()
    fy_choices = financial_year_choices(date.today().year)

    records = _safe_find_returns(client_dir, fy=query_fy or None)
    return_rows: list[tuple[tuple[int, int], dict]] = []
    for record in records:
        data = _serialize_return(record)
        if data is None:
            continue
        return_rows.append((period_sort_key(record.period_key), data))
    return_rows.sort(key=lambda item: item[0], reverse=True)

    windows = _safe_find_ledgers(client_dir)
    ledgers = [item for item in (_serialize_ledger(window) for window in windows)
               if item is not None]
    ledgers.sort(key=lambda item: (item["start"], item["end"], item["ledger_code"]),
                 reverse=True)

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

    return {
        "client_id": str(client.get("id") or ""),
        "fy": query_fy,
        "fy_choices": fy_choices,
        "gstins": gstins,
        "returns": [data for _key, data in return_rows],
        "ledgers": ledgers,
        "reports": reports,
    }


@router.get("/returns/preview")
def gst_return_preview(request: Request, client_id: str = "",
                       report_code: str = "", period: str = "",
                       gstin: str = "", fy: str = "",
                       _session: Session = Depends(require_auth_dep)):
    ctx = get_ctx(request)
    client = require_client(ctx.vault, client_id)
    root = download_root(ctx.vault)
    client_dir = gst_query.client_folder(root, client)

    wanted_fy = str(fy or "").strip() or None
    wanted_period = str(period or "").strip() or None
    wanted_code = str(report_code or "").strip() or None
    try:
        matches = gst_query.records_for(
            client_dir, fy=wanted_fy, period=wanted_period,
            report_code=wanted_code)
    except Exception:
        matches = _scan_returns(
            client_dir, fy=wanted_fy, period=wanted_period,
            report_code=wanted_code)

    wanted_gstin = str(gstin or "").strip()
    if wanted_gstin:
        matches = [record for record in matches if record.gstin == wanted_gstin]
    if not matches:
        raise HTTPException(
            status_code=404,
            detail="That return was not found on the server.",
        )

    record = matches[0]
    try:
        tables = gst_query.preview_tables(client_dir, record)
        payload = [table.to_dict() for table in tables]
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="This return could not be previewed.",
        ) from None
    return {"tables": payload}


@router.get("/returns/preview-year")
def gst_return_preview_year(request: Request, client_id: str = "",
                            report_code: str = "", fy: str = "",
                            gstin: str = "",
                            _session: Session = Depends(require_auth_dep)):
    ctx = get_ctx(request)
    client = require_client(ctx.vault, client_id)
    root = download_root(ctx.vault)
    client_dir = gst_query.client_folder(root, client)

    try:
        fiscal = FiscalYear.parse(fy)
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Choose a valid financial year."
        ) from None

    try:
        definition = gst_returns_registry.get_report(report_code)
    except KeyError:
        raise HTTPException(status_code=404, detail="Report not found.") from None
    if definition.is_ledger:
        raise HTTPException(
            status_code=400, detail="Choose a GST return to preview.")

    records = _safe_find_returns(
        client_dir, fy=fiscal.key, report_code=definition.code)
    wanted_gstin = str(gstin or "").strip()
    if wanted_gstin:
        records = [record for record in records if record.gstin == wanted_gstin]
    if not records:
        raise HTTPException(
            status_code=404,
            detail="That return was not found on the server.",
        )

    def _period_label(period_key: str) -> str:
        try:
            return Period.parse(period_key, kind="month").label
        except ValueError:
            return period_key

    try:
        tables = gst_query.preview_tables_for_year(
            client_dir, records, period_label=_period_label)
        payload = [table.to_dict() for table in tables]
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="This return could not be previewed.",
        ) from None
    return {"tables": payload}


@router.get("/file")
def gst_file(request: Request, client_id: str = "", rel_path: str = "",
             _session: Session = Depends(require_auth_dep)):
    ctx = get_ctx(request)
    client = require_client(ctx.vault, client_id)
    root = download_root(ctx.vault)
    client_dir = gst_query.client_folder(root, client)
    target = _resolve_client_file(client_dir, rel_path)
    media_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    return FileResponse(target, filename=target.name, media_type=media_type)


@router.get("/reconciliation/download")
def gst_reconciliation_download(request: Request, client_id: str = "",
                                fy: str = "", report_code: str = "",
                                gstin: str = "",
                                _session: Session = Depends(require_auth_dep)):
    ctx = get_ctx(request)
    client = require_client(ctx.vault, client_id)

    try:
        fiscal = FiscalYear.parse(fy)
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Choose a valid financial year."
        ) from None

    try:
        spec = gst_report_registry.get_report(report_code)
    except KeyError:
        raise HTTPException(status_code=404, detail="Report not found.") from None

    root = download_root(ctx.vault)
    client_dir = gst_query.client_folder(root, client)

    records = _safe_find_returns(client_dir, fy=fiscal.key)
    gstins = sorted({
        str(record.gstin or "").strip()
        for record in records
        if str(record.gstin or "").strip()
    })
    if not gstins:
        raise HTTPException(
            status_code=400,
            detail="No GST returns are stored for this client and year.",
        )

    chosen = str(gstin or "").strip()
    if chosen:
        if chosen not in gstins:
            raise HTTPException(
                status_code=400,
                detail="No stored returns were found for that GSTIN.",
            )
    else:
        chosen = gstins[0]

    context = ReportContext(
        client_dir, chosen, fiscal.key,
        client_name=str(client.get("name") or ""),
    )

    temp_root = ""
    path = ""
    try:
        result = spec.build(context)
        temp_root = tempfile.mkdtemp(prefix="gst-recon-")
        path = gst_workbook.save_report_workbook(
            temp_root, result,
            client=str(client.get("name") or ""),
            gstin=chosen,
            fy=fiscal.key,
        )
    except ValueError as exc:
        if temp_root:
            shutil.rmtree(temp_root, ignore_errors=True)
        detail = str(exc).strip() or "The report could not be generated."
        raise HTTPException(status_code=400, detail=detail) from None
    except Exception:
        if temp_root:
            shutil.rmtree(temp_root, ignore_errors=True)
        raise HTTPException(
            status_code=400,
            detail=("The report could not be generated. Make sure the "
                    "needed GST returns are downloaded."),
        ) from None

    if not path or not os.path.isfile(path):
        if temp_root:
            shutil.rmtree(temp_root, ignore_errors=True)
        raise HTTPException(
            status_code=400,
            detail=("The report could not be generated. Make sure the "
                    "needed GST returns are downloaded."),
        )

    return FileResponse(
        path,
        filename=f"GST-Reconciliation-{spec.code}-{fiscal.key}.xlsx",
        media_type=_XLSX_MEDIA_TYPE,
        background=BackgroundTask(_CleanupReport(path, temp_root)),
    )


@router.get("/fetch-options")
def gst_fetch_options(request: Request, client_id: str = "", fy: str = "",
                      _session: Session = Depends(require_auth_dep)):
    """Choices for the GST portal fetch panel (no secrets or paths)."""
    ctx = get_ctx(request)
    client = require_client(ctx.vault, client_id)
    fy_choices = financial_year_choices(date.today().year)
    chosen_fy = str(fy or "").strip()
    if chosen_fy:
        try:
            fiscal = FiscalYear.parse(chosen_fy)
        except ValueError:
            raise HTTPException(
                status_code=400, detail="Choose a valid financial year."
            ) from None
        if fiscal.key not in fy_choices:
            raise HTTPException(
                status_code=400, detail="Choose an available financial year."
            ) from None
        chosen_fy = fiscal.key
    else:
        chosen_fy = fy_choices[0] if fy_choices else ""

    periods: list[dict] = []
    if chosen_fy:
        try:
            periods = [
                {"key": period.key, "label": period.label}
                for period in iter_periods([chosen_fy], kind="month")
            ]
        except ValueError:
            periods = []

    def _option(definition) -> dict:
        return {
            "code": definition.code,
            "display": definition.display,
            "group": definition.group,
            "requires_filing": bool(definition.requires_filing),
        }

    return {
        "client_id": str(client.get("id") or ""),
        "gst_ready": "GST" in ctx.vault.credential_sources(client),
        "fy": chosen_fy,
        "fy_choices": fy_choices,
        "returns": [_option(item) for item in gst_returns_registry.returns()],
        "ledgers": [_option(item) for item in gst_returns_registry.ledgers()],
        "periods": periods,
        "full_year": {"key": "full", "label": "Full year (all periods)"},
    }


@router.post("/fetch", status_code=201)
def gst_fetch(body: GstFetchBody, request: Request,
              _session: Session = Depends(require_auth_dep)):
    """Queue a GST portal fetch job into the client folder."""
    ctx = get_ctx(request)
    jobs = getattr(ctx, "jobs", None)
    if jobs is None:
        raise HTTPException(
            status_code=503,
            detail="The job service is not available yet.",
        )

    client = require_client(ctx.vault, body.client_id)
    if "GST" not in ctx.vault.credential_sources(client):
        raise HTTPException(
            status_code=400,
            detail="Choose a client with saved GST credentials.",
        )

    fy = str(body.fy or "").strip()
    try:
        fiscal = FiscalYear.parse(fy)
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Choose a valid financial year."
        ) from None
    fy_choices = set(financial_year_choices(date.today().year))
    if fiscal.key not in fy_choices:
        raise HTTPException(
            status_code=400, detail="Choose an available financial year."
        )
    fy = fiscal.key

    raw_codes = [str(code or "").strip().upper()
                 for code in (body.report_codes or [])]
    raw_codes = [code for code in raw_codes if code]
    if not raw_codes:
        raise HTTPException(
            status_code=400, detail="Select at least one GST report."
        )
    if len(raw_codes) > 50:
        raise HTTPException(
            status_code=400, detail="Too many reports were selected."
        )
    codes: list[str] = []
    for code in raw_codes:
        if code in codes:
            continue
        try:
            definition = gst_returns_registry.get_report(code)
        except KeyError:
            raise HTTPException(
                status_code=400,
                detail="One of the selected reports is not available.",
            ) from None
        codes.append(definition.code)
    if len(codes) > 20:
        raise HTTPException(
            status_code=400, detail="Too many reports were selected."
        )

    month_periods = iter_periods([fy], kind="month")
    month_keys = {period.key for period in month_periods}
    full_year = bool(body.full_year)
    if full_year:
        period_keys = [period.key for period in month_periods]
    else:
        raw_periods = [str(key or "").strip()
                       for key in (body.period_keys or [])]
        raw_periods = [key for key in raw_periods if key]
        if not raw_periods:
            raise HTTPException(
                status_code=400, detail="Select at least one period."
            )
        if len(raw_periods) > 24:
            raise HTTPException(
                status_code=400, detail="Too many periods were selected."
            )
        period_keys = []
        for key in raw_periods:
            if key not in month_keys:
                raise HTTPException(
                    status_code=400,
                    detail="Choose a period inside the selected financial year.",
                )
            if key not in period_keys:
                period_keys.append(key)
        if len(period_keys) > 12:
            raise HTTPException(
                status_code=400, detail="Too many periods were selected."
            )

    from server.gst_fetch import download_plan

    plan = download_plan(codes, period_keys, full_year=full_year, fy=fy)
    if not plan:
        raise HTTPException(
            status_code=400,
            detail="Select at least one report and period.",
        )

    cid = str(client.get("id") or "")
    name = str(client.get("name") or "")
    pan_masked = mask_pan(str(client.get("pan") or ""))
    rows = []
    for task in plan:
        definition = task["definition"]
        rows.append({
            "id": (
                f"{cid}::gst::{task['code']}::"
                f"{task['start'].isoformat()}::{task['until'].isoformat()}"
            ),
            "client_id": cid,
            "name": name,
            "pan_masked": pan_masked,
            "year_label": f"{definition.display} - {task['label']}",
            "status": "Waiting",
            "terminal": False,
        })
    doc_types = []
    for code in codes:
        definition = gst_returns_registry.get_report(code)
        doc_types.append({"id": definition.code, "label": definition.display})

    job = jobs.submit(
        kind="gst_fetch",
        params={
            "client_id": cid,
            "fy": fy,
            "report_codes": codes,
            "period_keys": period_keys,
            "full_year": full_year,
        },
        rows=rows,
        year_labels=[fy],
        doc_types=doc_types,
        message="Waiting to fetch GST reports.",
    )
    return {"job": job}
