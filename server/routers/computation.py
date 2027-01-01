# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Computation of Income API for the web interface (F-74 Phase 3)."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

import config
from core.income_tax_computation.compute import build_computation
from core.income_tax_computation.discover import describe_coverage, find_sources
from core.income_tax_computation.model import Computation, Coverage
from core.income_tax_computation.sources.ais_tis import parse_ais_json
from core.income_tax_computation.sources.form_26as import parse_statement
from core.income_tax_computation.sources.itr_json import parse_itr_json
from core.income_tax_computation.workbook import write_workbook
from core.years import ay_json_path, load_ay_list
from server.auth import Session
from server.routers._deps import (
    download_root,
    get_ctx,
    require_auth_dep,
    require_client,
)

router = APIRouter(prefix="/api/income-tax/computation", tags=["computation"])

_XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_BAD_FILENAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _name_safe(name: str) -> str:
    return "".join(ch for ch in (name or "") if ch.isalnum() or ch in " _-")


def _enabled_year_options() -> list[dict[str, str]]:
    """Enabled AY/TY choices from assessment_years.json, AY before TY."""
    entries = load_ay_list(ay_json_path(config._app_dir(), config._bundled_dir()))
    options: list[dict[str, str]] = []
    for entry in entries:
        if not entry.get("enabled", True):
            continue
        year = entry.get("year")
        if not isinstance(year, dict):
            continue
        if year.get("AY"):
            year_type, value = "AY", str(year["AY"])
        elif year.get("TY"):
            year_type, value = "TY", str(year["TY"])
        else:
            continue
        if not value:
            continue
        options.append({
            "label": str(entry.get("label") or ""),
            "year_type": year_type,
            "value": value,
        })
    return options


def _select_year(year_type: str, value: str) -> dict[str, str]:
    kind = str(year_type or "").strip()
    chosen = str(value or "").strip()
    if kind not in ("AY", "TY") or not chosen:
        raise HTTPException(status_code=400, detail="Choose a valid year.")
    for option in _enabled_year_options():
        if option["year_type"] == kind and option["value"] == chosen:
            return option
    raise HTTPException(status_code=400, detail="Choose a valid year.")


def _year_dir(root: str, client: dict, year_type: str, value: str) -> str:
    pan = str(client.get("pan") or "")
    name = _name_safe(str(client.get("name") or ""))
    year_folder = f"{year_type}_{value.replace('-', '_')}"
    return os.path.join(root, f"{pan}-{name}", year_folder)


def _coverage_payload(coverage: Coverage) -> dict:
    return {
        "itr_found": bool(coverage.itr_json),
        "itr_filings": list(coverage.itr_filings or []),
        "statement_found": bool(coverage.annual_statement),
        "statement_kind": str(coverage.annual_statement_kind or ""),
        "ais_found": bool(coverage.ais),
        "tis_found": bool(coverage.tis),
        "gaps": list(coverage.gaps or []),
        "description": describe_coverage(coverage),
    }


def _download_url(client_id: str, year_type: str, value: str) -> str:
    query = urlencode({
        "client_id": client_id,
        "year_type": year_type,
        "value": value,
    })
    return f"/api/income-tax/computation/download?{query}"


def _source(fig) -> str:
    if fig.ref is None:
        return ""
    return f"{fig.ref.document} / {fig.ref.location}"


def _row(section: str, label: str, amount, source: str) -> dict:
    return {
        "section": section,
        "label": str(label or ""),
        "amount": float(amount),
        "source": source,
    }


def _serialize_rows_a(comp: Computation) -> list[dict]:
    rows: list[dict] = []
    for section, figures in comp.income_sections:
        for fig in figures:
            rows.append(_row(section, fig.label, fig.amount, _source(fig)))
    if comp.gti is not None:
        rows.append(_row("", comp.gti.label, comp.gti.amount, "ITR JSON"))
    for fig in comp.deductions:
        rows.append(_row("Chapter VI-A", fig.label, fig.amount, _source(fig)))
    if comp.total_income is not None:
        rows.append(_row("", comp.total_income.label,
                         comp.total_income.amount, "ITR JSON"))
    return rows


def _serialize_rows_b(comp: Computation) -> list[dict]:
    rows: list[dict] = []
    for section, figures in comp.tax_sections:
        for fig in figures:
            rows.append(_row(section, fig.label, fig.amount, _source(fig)))
    for fig in comp.taxes_paid:
        rows.append(_row("Taxes paid", fig.label, fig.amount, _source(fig)))
    if comp.refund_due is not None:
        rows.append(_row("Net position", "Refund due", comp.refund_due, ""))
    if comp.balance_payable is not None:
        rows.append(_row("Net position", "Balance tax payable",
                         comp.balance_payable, ""))
    return rows


def _serialize_reconciliation(comp: Computation) -> list[dict]:
    return [
        {
            "kind": str(flag.kind or ""),
            "key": str(flag.key or ""),
            "label": str(flag.label or ""),
            "itr_amount": (float(flag.itr_amount)
                           if flag.itr_amount is not None else None),
            "source_amount": (float(flag.source_amount)
                              if flag.source_amount is not None else None),
            "difference": float(flag.difference),
            "state": str(flag.state or ""),
        }
        for flag in comp.reconciliation
    ]


def _build_from_sources(client: dict, value: str, coverage: Coverage) -> Computation:
    try:
        return_data = parse_itr_json(coverage.itr_json)
    except Exception:
        raise HTTPException(
            status_code=400, detail="Could not read the ITR JSON.") from None

    statement = None
    if coverage.annual_statement:
        try:
            statement = parse_statement(
                coverage.annual_statement,
                kind=coverage.annual_statement_kind or "26AS",
            )
        except Exception:
            return_data.gaps.append("Could not read 26AS/168.")

    ais = None
    if coverage.ais:
        try:
            ais = parse_ais_json(
                coverage.ais,
                str(client.get("pan") or ""),
                str(client.get("dob") or ""),
            )
        except Exception:
            return_data.gaps.append("Could not read AIS JSON.")

    try:
        return build_computation(
            str(client.get("pan") or ""),
            value,
            return_data,
            statement=statement,
            ais=ais,
            coverage=coverage,
        )
    except Exception:
        raise HTTPException(
            status_code=400, detail="The computation could not be built.") from None


class _Cleanup:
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


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/options")
def computation_options(request: Request,
                        _session: Session = Depends(require_auth_dep)):
    return {"years": _enabled_year_options()}


@router.get("")
def computation_view(request: Request, client_id: str = "",
                     year_type: str = "", value: str = "",
                     _session: Session = Depends(require_auth_dep)):
    ctx = get_ctx(request)
    client = require_client(ctx.vault, client_id)
    option = _select_year(year_type, value)
    chosen_type = option["year_type"]
    chosen_value = option["value"]

    root = download_root(ctx.vault)
    ay_dir = _year_dir(root, client, chosen_type, chosen_value)
    coverage = find_sources(ay_dir, chosen_value)

    display_id = str(client.get("id") or client_id)
    display_name = str(client.get("name") or "")
    download_url = _download_url(display_id, chosen_type, chosen_value)
    coverage_data = _coverage_payload(coverage)

    if not coverage.itr_json:
        return {
            "available": False,
            "client_id": display_id,
            "client_name": display_name,
            "year_type": chosen_type,
            "value": chosen_value,
            "label": option["label"],
            "coverage": coverage_data,
            "message": "ITR JSON is required to build the computation.",
            "rows_a": [],
            "rows_b": [],
            "reconciliation": [],
            "ais_item_count": 0,
            "gaps": list(coverage.gaps or []),
            "download_url": download_url,
        }

    comp = _build_from_sources(client, chosen_value, coverage)
    return {
        "available": True,
        "client_id": display_id,
        "client_name": display_name,
        "year_type": chosen_type,
        "value": chosen_value,
        "label": option["label"],
        "coverage": coverage_data,
        "message": describe_coverage(coverage),
        "rows_a": _serialize_rows_a(comp),
        "rows_b": _serialize_rows_b(comp),
        "reconciliation": _serialize_reconciliation(comp),
        "ais_item_count": len(comp.ais_items),
        "gaps": list(comp.gaps),
        "download_url": download_url,
    }


@router.get("/download")
def computation_download(request: Request, client_id: str = "",
                         year_type: str = "", value: str = "",
                         _session: Session = Depends(require_auth_dep)):
    ctx = get_ctx(request)
    client = require_client(ctx.vault, client_id)
    option = _select_year(year_type, value)
    chosen_type = option["year_type"]
    chosen_value = option["value"]

    root = download_root(ctx.vault)
    ay_dir = _year_dir(root, client, chosen_type, chosen_value)
    coverage = find_sources(ay_dir, chosen_value)
    if not coverage.itr_json:
        raise HTTPException(
            status_code=400,
            detail="ITR JSON is required to build the computation.",
        )

    comp = _build_from_sources(client, chosen_value, coverage)
    filename = _BAD_FILENAME.sub(
        "_", f"Computation_{comp.client_key}_{comp.ay}.xlsx").strip()
    if not filename.lower().endswith(".xlsx"):
        filename += ".xlsx"

    temp_dir = tempfile.mkdtemp(prefix="computation-")
    path = os.path.join(temp_dir, filename)
    try:
        write_workbook(comp, path)
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise HTTPException(
            status_code=400,
            detail="The computation could not be exported.",
        ) from None

    if not os.path.isfile(path):
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise HTTPException(
            status_code=400,
            detail="The computation could not be exported.",
        )

    return FileResponse(
        path,
        filename=filename,
        media_type=_XLSX_MEDIA_TYPE,
        background=BackgroundTask(_Cleanup(path, temp_dir)),
    )
