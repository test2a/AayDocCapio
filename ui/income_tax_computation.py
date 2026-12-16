"""Computation of Income dialog (F-147).

Picks a vault client and an assessment year, finds the ITR JSON, 26AS/168 and
AIS in the client's year folder, builds the computation and shows Parts A, B
and C. Excel export uses ``core.income_tax_computation.workbook``.
"""

from __future__ import annotations

import os
from decimal import Decimal

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from core.income_tax_computation.compute import build_computation
from core.income_tax_computation.discover import (
    describe_coverage,
    find_sources,
)
from core.income_tax_computation.model import (
    MATCHED,
    Computation,
)
from core.income_tax_computation.sources.ais_tis import parse_ais_json
from core.income_tax_computation.sources.form_26as import parse_statement
from core.income_tax_computation.sources.itr_json import parse_itr_json
from core.income_tax_computation.workbook import write_workbook
from ui._theme import _t
from ui.helpers import _btn, _lbl


def _name_safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in " _-" else "" for c in (name or ""))


def year_value(ay_entry: dict) -> tuple[str, str]:
    """('AY'|'TY', '2025-26') from one assessment_years.json entry."""
    year = (ay_entry or {}).get("year") or {}
    if year.get("AY"):
        return "AY", str(year["AY"])
    if year.get("TY"):
        return "TY", str(year["TY"])
    return "AY", ""


def client_year_dir(download_root: str, client: dict, ay_entry: dict) -> str:
    year_type, value = year_value(ay_entry)
    pan = str((client or {}).get("pan") or "")
    name = _name_safe(str((client or {}).get("name") or ""))
    return os.path.join(download_root, f"{pan}-{name}",
                        f"{year_type}_{value.replace('-', '_')}")


def _fmt_amount(value) -> str:
    if value is None:
        return ""
    amount = Decimal(str(value))
    return f"{amount:,.0f}"


def _cell(text, align_right=False) -> QTableWidgetItem:
    item = QTableWidgetItem("" if text is None else str(text))
    if align_right:
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return item


class ComputationDialog(QDialog):
    """Client + AY picker and the three computation tables."""

    def __init__(self, parent, clients, ay_entries, download_root: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Generate Computation of Income")
        self.resize(980, 640)
        self._clients = sorted(clients or [], key=lambda c: str(c.get("name", "")).lower())
        self._ay_entries = [e for e in (ay_entries or []) if e.get("enabled", True)]
        self._download_root = download_root
        self._computation: Computation | None = None
        self._coverage = None
        self._last_dir = ""

        t = _t()
        self.setStyleSheet(
            f"QDialog{{background:{t.bg_window};}}"
            f"QLabel{{color:{t.text_primary};background:transparent;}}"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(_lbl("Client", 11, bold=True))
        self.client_combo = QComboBox()
        self.client_combo.setMinimumWidth(280)
        for client in self._clients:
            self.client_combo.addItem(
                f"{client.get('name', '')}  ({client.get('pan', '')})", client)
        top.addWidget(self.client_combo)

        top.addWidget(_lbl("Year", 11, bold=True))
        self.year_combo = QComboBox()
        for entry in self._ay_entries:
            self.year_combo.addItem(entry.get("label", ""), entry)
        top.addWidget(self.year_combo)

        self.generate_btn = _btn("Generate", "primary", height=32)
        self.generate_btn.clicked.connect(self.generate)
        top.addWidget(self.generate_btn)
        top.addStretch(1)
        lay.addLayout(top)

        self.coverage_label = _lbl("", 11, color=t.text_muted)
        self.coverage_label.setWordWrap(True)
        lay.addWidget(self.coverage_label)

        self.tabs = QTabWidget()
        self.part_a = self._table()
        self.part_b = self._table()
        self.part_c = self._table()
        self.tabs.addTab(self.part_a, "Part A — Income")
        self.tabs.addTab(self.part_b, "Part B — Taxes")
        self.tabs.addTab(self.part_c, "Part C — Reconciliation")
        lay.addWidget(self.tabs, 1)

        self.notes_label = _lbl("", 10, color=t.text_muted)
        self.notes_label.setWordWrap(True)
        lay.addWidget(self.notes_label)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self.export_btn = _btn("Export Excel…", "secondary", height=32)
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self.export_excel)
        bottom.addWidget(self.export_btn)
        close_btn = _btn("Close", "secondary", height=32)
        close_btn.clicked.connect(self.accept)
        bottom.addWidget(close_btn)
        lay.addLayout(bottom)

    @staticmethod
    def _table() -> QTableWidget:
        table = QTableWidget(0, 4)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        table.horizontalHeader().setStretchLastSection(True)
        return table

    # ── generation ───────────────────────────────────────────────────────────

    def generate(self) -> bool:
        client = self.client_combo.currentData()
        entry = self.year_combo.currentData()
        if not client or not entry:
            self.coverage_label.setText("Pick a client and a year.")
            return False
        year_type, value = year_value(entry)
        if not value:
            self.coverage_label.setText("This year has no AY/TY value.")
            return False
        ay_dir = client_year_dir(self._download_root, client, entry)
        self._last_dir = ay_dir
        coverage = find_sources(ay_dir, value)
        self._coverage = coverage
        self.coverage_label.setText(describe_coverage(coverage))
        if not coverage.itr_json:
            self.coverage_label.setText(
                f"{describe_coverage(coverage)} — ITR JSON is required to build "
                "the computation.")
            return False

        try:
            return_data = parse_itr_json(coverage.itr_json)
        except Exception as exc:  # noqa: BLE001 — shown to the user
            self.coverage_label.setText(f"Could not read the ITR JSON: {exc}")
            return False

        statement = None
        if coverage.annual_statement:
            try:
                statement = parse_statement(
                    coverage.annual_statement,
                    kind=coverage.annual_statement_kind or "26AS")
            except Exception as exc:  # noqa: BLE001
                return_data.gaps.append(f"Could not read 26AS/168: {exc}")

        ais = None
        if coverage.ais:
            try:
                ais = parse_ais_json(
                    coverage.ais,
                    str(client.get("pan") or ""),
                    str(client.get("dob") or ""))
            except Exception as exc:  # noqa: BLE001
                return_data.gaps.append(f"Could not read AIS JSON: {exc}")

        computation = build_computation(
            str(client.get("pan") or ""),
            value,
            return_data,
            statement=statement,
            ais=ais,
            coverage=coverage,
        )
        self._computation = computation
        self._populate(computation)
        self.export_btn.setEnabled(True)
        self.notes_label.setText(" · ".join(computation.gaps))
        return True

    # ── tables ───────────────────────────────────────────────────────────────

    def _populate(self, comp: Computation) -> None:
        rows_a = []
        for section, figures in comp.income_sections:
            for fig in figures:
                rows_a.append((section, fig.label, _fmt_amount(fig.amount),
                               f"{fig.ref.document} / {fig.ref.location}" if fig.ref else ""))
        if comp.gti is not None:
            rows_a.append(("", comp.gti.label, _fmt_amount(comp.gti.amount), "ITR JSON"))
        for fig in comp.deductions:
            rows_a.append(("Chapter VI-A", fig.label, _fmt_amount(fig.amount),
                           f"{fig.ref.document} / {fig.ref.location}" if fig.ref else ""))
        if comp.total_income is not None:
            rows_a.append(("", comp.total_income.label,
                           _fmt_amount(comp.total_income.amount), "ITR JSON"))
        self._fill(self.part_a, ["Section", "Particulars", "Amount (Rs.)", "Source"], rows_a)

        rows_b = []
        for section, figures in comp.tax_sections:
            for fig in figures:
                rows_b.append((section, fig.label, _fmt_amount(fig.amount),
                               f"{fig.ref.document} / {fig.ref.location}" if fig.ref else ""))
        for fig in comp.taxes_paid:
            rows_b.append(("Taxes paid", fig.label, _fmt_amount(fig.amount),
                           f"{fig.ref.document} / {fig.ref.location}" if fig.ref else ""))
        if comp.refund_due is not None:
            rows_b.append(("Net position", "Refund due", _fmt_amount(comp.refund_due), ""))
        if comp.balance_payable is not None:
            rows_b.append(("Net position", "Balance tax payable",
                           _fmt_amount(comp.balance_payable), ""))
        self._fill(self.part_b, ["Section", "Particulars", "Amount (Rs.)", "Source"], rows_b)

        rows_c = []
        for flag in comp.reconciliation:
            rows_c.append((flag.kind, flag.key, flag.label,
                           _fmt_amount(flag.itr_amount),
                           _fmt_amount(flag.source_amount),
                           _fmt_amount(flag.difference), flag.state))
        self.part_c.setColumnCount(7)
        self._fill(self.part_c,
                   ["Kind", "Key", "Particulars", "Return / claimed", "Source / reported",
                    "Difference", "State"], rows_c)
        if comp.ais_items:
            self.notes_label.setText(
                (self.notes_label.text() + " · " if self.notes_label.text() else "")
                + f"{len(comp.ais_items)} AIS information items in the Excel export")

    @staticmethod
    def _fill(table: QTableWidget, headers: list[str], rows: list[tuple]) -> None:
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setRowCount(len(rows))
        right_headers = ("Amount", "claimed", "reported", "Difference")
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                right = any(word in headers[c] for word in right_headers)
                table.setItem(r, c, _cell(value, align_right=right))

    # ── export ───────────────────────────────────────────────────────────────

    def export_excel(self) -> None:
        if self._computation is None:
            return
        default_name = f"Computation_{self._computation.client_key}_{self._computation.ay}.xlsx"
        start_dir = self._last_dir if os.path.isdir(self._last_dir) else self._download_root
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Computation of Income", os.path.join(start_dir, default_name),
            "Excel Workbook (*.xlsx)")
        if not path:
            return
        try:
            written = write_workbook(self._computation, path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        QMessageBox.information(self, "Computation saved", f"Saved to:\n{written}")
