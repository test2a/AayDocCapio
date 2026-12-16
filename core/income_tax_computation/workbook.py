"""Excel export for a Computation of Income (F-147).

Sheets: Cover, Part A (Income), Part B (Taxes), Part C (Reconciliation), ReadMe.
Styling follows core/gst_reports/workbook.py so a CA sees the same look.
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from core.income_tax_computation.model import (
    DIFFERS,
    IN_ITR_NOT_IN_SOURCE,
    IN_SOURCE_NOT_IN_ITR,
    MATCHED,
    Computation,
    Figure,
)

_HEADER_FILL = PatternFill("solid", fgColor="E8EEF7")
_TOTAL_FILL = PatternFill("solid", fgColor="F4F6FA")
_TITLE_FILL = PatternFill("solid", fgColor="DDE7F5")
_WARN_FILL = PatternFill("solid", fgColor="FFF7ED")
_BAD_FILL = PatternFill("solid", fgColor="FEF2F2")
_GOOD_FILL = PatternFill("solid", fgColor="F0FDF4")
_MONEY = "#,##0.00"
_BAD_SHEET = re.compile(r"[\\/*?:\[\]]")

_BOLD = Font(bold=True)
_TITLE_FONT = Font(bold=True, size=14)
_SMALL = Font(size=10)

_STATE_FILL = {
    MATCHED: _GOOD_FILL,
    DIFFERS: _BAD_FILL,
    IN_SOURCE_NOT_IN_ITR: _WARN_FILL,
    IN_ITR_NOT_IN_SOURCE: _WARN_FILL,
}

_STATE_LABEL = {
    MATCHED: "Matched",
    DIFFERS: "Differs",
    IN_SOURCE_NOT_IN_ITR: "In source, not in return",
    IN_ITR_NOT_IN_SOURCE: "In return, not in source",
}


def _sheet_title(name: str) -> str:
    return _BAD_SHEET.sub("-", name or "Sheet").strip()[:31] or "Sheet"


def _header(ws, row: int, headers: list[str]) -> int:
    for col, value in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=col, value=value)
        cell.fill = _HEADER_FILL
        cell.font = _BOLD
    return row + 1


def _money_cell(ws, row: int, col: int, value) -> None:
    cell = ws.cell(row=row, column=col, value=float(value) if value is not None else None)
    cell.number_format = _MONEY


def _write_figure(ws, row: int, figure: Figure, section: str = "") -> int:
    ws.cell(row=row, column=1, value=section)
    ws.cell(row=row, column=2, value=figure.label)
    _money_cell(ws, row, 3, figure.amount)
    ref = figure.ref
    ws.cell(row=row, column=4,
            value=f"{ref.document} / {ref.location}" if ref else "")
    if figure.kind == "total":
        for col in range(1, 5):
            ws.cell(row=row, column=col).fill = _TOTAL_FILL
            ws.cell(row=row, column=col).font = _BOLD
    return row + 1


def _autosize(ws, widths: dict[int, int]) -> None:
    for col, width in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = width


def _cover_sheet(wb: Workbook, comp: Computation) -> None:
    ws = wb.active
    ws.title = "Cover"
    ws["A1"] = "Computation of Income"
    ws["A1"].font = _TITLE_FONT
    ws["A2"] = "Prepared locally from the ITR JSON, 26AS/168 and AIS on disk"
    ws["A2"].font = _SMALL

    meta = comp.meta
    rows = [
        ("Client", meta.get("name") or comp.client_key),
        ("PAN", meta.get("pan") or ""),
        ("Assessment Year", comp.ay),
        ("ITR Form", meta.get("form") or ""),
        ("Regime", meta.get("regime") or ""),
        ("Filing Section", meta.get("filing_section") or ""),
        ("Statement", meta.get("statement_kind") or "Not available"),
        ("Generated", datetime.now().strftime("%d-%b-%Y %H:%M")),
    ]
    row = 4
    for label, value in rows:
        ws.cell(row=row, column=1, value=label).font = _BOLD
        ws.cell(row=row, column=2, value=value)
        row += 1

    row += 1
    ws.cell(row=row, column=1, value="Sources").font = _BOLD
    row += 1
    coverage = comp.coverage
    for label, value in (
        ("ITR JSON", coverage.itr_json or "Missing"),
        ("26AS / 168", coverage.annual_statement or "Missing"),
        ("AIS", coverage.ais or "Missing"),
        ("TIS", coverage.tis or "Not available"),
    ):
        ws.cell(row=row, column=1, value=label)
        ws.cell(row=row, column=2, value=value)
        row += 1

    if comp.gaps:
        row += 1
        ws.cell(row=row, column=1, value="Notes / gaps").font = _BOLD
        row += 1
        for note in comp.gaps:
            ws.cell(row=row, column=1, value=note)
            row += 1

    row += 2
    ws.cell(row=row, column=1,
            value="This presents the filed return and reconciles it with the "
                  "credit statements. It is not a re-assessment.")
    _autosize(ws, {1: 28, 2: 90})


def _part_a_sheet(wb: Workbook, comp: Computation) -> None:
    ws = wb.create_sheet("Part A - Income")
    ws.freeze_panes = "A3"
    row = _header(ws, 1, ["Section", "Particulars", "Amount (Rs.)", "Source"])
    for section, figures in comp.income_sections:
        for figure in figures:
            row = _write_figure(ws, row, figure, section)
    if comp.gti is not None:
        row = _write_figure(ws, row, comp.gti)
    for figure in comp.deductions:
        row = _write_figure(ws, row, figure, "Chapter VI-A deductions")
    if comp.total_income is not None:
        row = _write_figure(ws, row, comp.total_income)
    _autosize(ws, {1: 34, 2: 46, 3: 18, 4: 34})


def _part_b_sheet(wb: Workbook, comp: Computation) -> None:
    ws = wb.create_sheet("Part B - Taxes")
    ws.freeze_panes = "A3"
    row = _header(ws, 1, ["Section", "Particulars", "Amount (Rs.)", "Source"])
    for section, figures in comp.tax_sections:
        for figure in figures:
            row = _write_figure(ws, row, figure, section)
    row += 1
    for figure in comp.taxes_paid:
        row = _write_figure(ws, row, figure, "Taxes paid")
    if comp.refund_due is not None:
        ws.cell(row=row, column=2, value="Refund due").font = _BOLD
        _money_cell(ws, row, 3, comp.refund_due)
        ws.cell(row=row, column=1, value="Net position")
        row += 1
    if comp.balance_payable is not None:
        ws.cell(row=row, column=2, value="Balance tax payable").font = _BOLD
        _money_cell(ws, row, 3, comp.balance_payable)
        ws.cell(row=row, column=1, value="Net position")
        row += 1
    _autosize(ws, {1: 34, 2: 46, 3: 18, 4: 34})


def _part_c_sheet(wb: Workbook, comp: Computation) -> None:
    ws = wb.create_sheet("Part C - Reconciliation")
    ws.freeze_panes = "A3"
    row = _header(ws, 1, ["Kind", "Key", "Particulars", "Return / claimed (Rs.)",
                          "Source / reported (Rs.)", "Difference (Rs.)", "State"])
    for flag in comp.reconciliation:
        ws.cell(row=row, column=1, value=flag.kind)
        ws.cell(row=row, column=2, value=flag.key)
        ws.cell(row=row, column=3, value=flag.label)
        _money_cell(ws, row, 4, flag.itr_amount)
        _money_cell(ws, row, 5, flag.source_amount)
        _money_cell(ws, row, 6, flag.difference)
        ws.cell(row=row, column=7, value=_STATE_LABEL.get(flag.state, flag.state))
        fill = _STATE_FILL.get(flag.state)
        if fill is not None:
            ws.cell(row=row, column=7).fill = fill
        row += 1
    if not comp.reconciliation:
        ws.cell(row=row, column=1, value="No credits to reconcile")
        row += 1

    if comp.ais_items:
        row += 2
        ws.cell(row=row, column=1, value="AIS information summary").font = _BOLD
        row += 1
        row = _header(ws, row, ["Info code / item", "Amount (Rs.)", "Source"])
        for figure in comp.ais_items:
            ws.cell(row=row, column=1, value=figure.label)
            _money_cell(ws, row, 2, figure.amount)
            ws.cell(row=row, column=3,
                    value=f"{figure.ref.document} / {figure.ref.location}"
                    if figure.ref else "")
            row += 1
    _autosize(ws, {1: 12, 2: 22, 3: 42, 4: 20, 5: 22, 6: 16, 7: 26})


def _readme_sheet(wb: Workbook, comp: Computation) -> None:
    ws = wb.create_sheet("ReadMe")
    lines = [
        ("Computation of Income — ReadMe", ""),
        ("Part A — Income", "Income by head exactly as reported in the ITR JSON "
                            "(Schedule S, HP, BP, CG, OS), then Chapter VI-A and "
                            "Total Income. The Source column names the schedule."),
        ("Part B — Taxes", "Tax on total income as computed in the return, interest "
                           "and fee under 234A/B/C/234F, taxes paid, and the net "
                           "refund or balance payable."),
        ("Part C — Reconciliation", "TDS/TCS claimed in the return compared with "
                                    "26AS/168 (or AIS if 26AS is missing) per TAN and "
                                    "section. 'Differs' is a real difference beyond "
                                    "rounding; 'In source, not in return' is a credit "
                                    "the return did not claim; 'In return, not in "
                                    "source' is a claim the statement does not support."),
        ("AIS information summary", "Information-code totals from the AIS export, "
                                    "listed for review — not a re-assessment."),
        ("Caveat", "This workbook presents the filed return and reconciles it with "
                   "the downloaded statements. It is not a re-assessment and does "
                   "not guarantee the absence of a notice."),
        ("Sources", f"ITR JSON: {comp.coverage.itr_json or 'missing'} | "
                    f"26AS/168: {comp.coverage.annual_statement or 'missing'} | "
                    f"AIS: {comp.coverage.ais or 'missing'}"),
    ]
    for row, (label, text) in enumerate(lines, start=1):
        ws.cell(row=row, column=1, value=label).font = _BOLD if row == 1 else _BOLD
        ws.cell(row=row, column=2, value=text).alignment = Alignment(wrap_text=True)
    _autosize(ws, {1: 28, 2: 100})


def write_workbook(comp: Computation, path: str) -> str:
    """Write the computation to an xlsx file; returns the path written."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    wb = Workbook()
    _cover_sheet(wb, comp)
    _part_a_sheet(wb, comp)
    _part_b_sheet(wb, comp)
    _part_c_sheet(wb, comp)
    _readme_sheet(wb, comp)
    wb.save(path)
    return path
