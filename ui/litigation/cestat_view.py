"""ui/litigation/cestat_view.py — CESTAT cases tab for Litigation hub.

Mirrors the GSTAT tab. The bench and case-type lists are fixed (the CESTAT
portal keeps them stable, unlike GSTAT's), so there is no "Load from
portal" button. The portal automation module
(``automation.cestat_case_status``) is imported lazily inside the fetch
worker only, so app startup stays safe while that module is still being
built.
"""

from __future__ import annotations

import asyncio
import threading
import uuid
from datetime import datetime

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView, QDialog, QFormLayout,
    QLineEdit, QComboBox, QMessageBox, QDialogButtonBox,
)
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QColor

from ui._theme import _t
from ui.table_sort import HeaderSorter, text_key
from ui.helpers import _lbl, _btn
from core.litigation.model import MODULE_CESTAT, case_uid
from ui.litigation.gstat_view import (
    _date_field_key, _now_label, _row_key, _table_qss,
)

# Fixed portal values: schema_type (bench) and case_type on the Case-No form.
_BENCH_OPTIONS = [
    ("Delhi", "delhi"),
    ("Chandigarh", "chandigarh"),
    ("Mumbai", "mumbai"),
    ("Ahmedabad", "ahmedabad"),
    ("Bangalore", "bangalore"),
    ("Allahabad", "allahabad"),
    ("Kolkata", "kolkata"),
    ("Chennai", "chennai"),
    ("Hyderabad", "hyderabad"),
]
_SEARCH_BY_OPTIONS = [
    ("Diary No", "dno"),
    ("Case No", "cno"),
]
_CASE_TYPE_OPTIONS = [
    ("Customs", "1"),
    ("Excise", "2"),
    ("Service Tax", "3"),
    ("Anti-dumping", "4"),
    ("Central Sale Tax", "5"),
]

_COLS = ("Applicant Name", "Respondent", "Case No", "Bench", "Status",
         "Next Hearing", "State")

_SORT_KEYS = {
    0: _row_key("name", "client_name"),
    1: _row_key("respondent"),
    2: _row_key("case_no", "diary_no", "number"),
    3: _row_key("bench_label", "bench"),
    4: _row_key("case_status", "status"),
    5: _date_field_key("next_hearing"),
    6: None,      # bound to the store in _build
}


def _bench_label(value) -> str:
    """Display label for a stored bench value (portal slug or label)."""
    raw = str(value or "").strip()
    for label, slug in _BENCH_OPTIONS:
        if raw.lower() in (slug, label.lower()):
            return label
    return raw


# What each refused search input means, in the words a user can act on.
_BAD_INPUT_TEXT = {
    "bench": "The bench saved for this case is not one the CESTAT portal "
             "accepts. Edit the case and pick the bench again.",
    "search_by": "This case's search type (Diary No / Case No) is not one the "
                 "CESTAT portal accepts. Edit the case and pick it again.",
    "number": "The case/diary number must be 1 to 6 digits. Edit the case and "
              "correct the number.",
    "year": "The year must be four digits. Edit the case and correct the year.",
    "case_type": "The case type saved for this case is not one the CESTAT "
                 "portal accepts (Customs, Excise, Service Tax, Anti-dumping "
                 "or Central Sale Tax). Edit the case and pick a case type again.",
}
_FAILURE_TEXT = {
    "captcha_failed": "The CESTAT portal kept refusing the security code. "
                      "Please fetch again in a few minutes.",
    "portal_error": "The CESTAT portal did not answer as expected. Please "
                    "fetch again later.",
    "detail_missing": "A matching case was found but its detail page could not "
                      "be read. Please fetch again later.",
}


def _failure_message(res) -> str:
    """One plain-English sentence for a failed fetch."""
    reason = str(res.get("reason") or "").strip()
    if reason == "bad_input":
        fields = [f for f in (res.get("fields") or []) if f in _BAD_INPUT_TEXT]
        if fields:
            return " ".join(_BAD_INPUT_TEXT[f] for f in fields)
        return ("Some details of this case are not what the CESTAT portal "
                "expects. Edit the case and check the bench, number and year.")
    if reason in _FAILURE_TEXT:
        return _FAILURE_TEXT[reason]
    if reason.startswith("unavailable:"):
        return ("The CESTAT fetch module is not available in this build. "
                "Please reinstall the app.")
    return f"The fetch did not complete ({reason}). Please try again."


class _FetchWorker(QObject):
    finished = pyqtSignal(dict)
    log = pyqtSignal(str)

    def __init__(self, params):
        super().__init__()
        self.params = params

    def run(self):
        # Lazy import: the automation module must never load at app startup.
        try:
            from automation.cestat_case_status import fetch_cestat_case_status
        except Exception as e:
            self.finished.emit(
                {"ok": False, "reason": f"unavailable:{e.__class__.__name__}:{e}",
                 "rows": []})
            return
        try:
            res = asyncio.run(fetch_cestat_case_status(**self.params,
                                                       log=self.log.emit))
        except TypeError:
            # Retry once in case the worker signature has no ``log``.
            try:
                res = asyncio.run(fetch_cestat_case_status(**self.params))
            except Exception as e:
                res = {"ok": False,
                       "reason": f"error:{e.__class__.__name__}:{e}", "rows": []}
        except Exception as e:
            res = {"ok": False, "reason": f"error:{e.__class__.__name__}:{e}",
                   "rows": []}
        self.finished.emit(res)


class CESTATCaseDialog(QDialog):
    def __init__(self, parent=None, case=None):
        super().__init__(parent)
        self.setWindowTitle("Add CESTAT Case" if case is None else "Edit CESTAT Case")
        self.setMinimumWidth(520)
        t = _t()
        self.setStyleSheet(f"QDialog {{ background:{t.bg_panel}; color:{t.text_primary}; }}")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(8)

        self.bench = QComboBox()
        for label, value in _BENCH_OPTIONS:
            self.bench.addItem(label, value)
        self.search_by = QComboBox()
        for label, value in _SEARCH_BY_OPTIONS:
            self.search_by.addItem(label, value)
        self.case_type = QComboBox()
        for label, value in _CASE_TYPE_OPTIONS:
            self.case_type.addItem(label, value)
        self.number = QLineEdit()
        self.number.setPlaceholderText("e.g. 12345")
        self.year = QLineEdit()
        self.year.setPlaceholderText("e.g. 2026")
        self.year.setText(str(datetime.now().year))
        self.client_name = QLineEdit()
        self.client_name.setPlaceholderText("Optional applicant name label")

        form.addRow("Bench *", self.bench)
        form.addRow("Search By *", self.search_by)
        form.addRow("Case Type *", self.case_type)
        form.addRow("Number *", self.number)
        form.addRow("Year *", self.year)
        form.addRow("Applicant Name", self.client_name)
        lay.addLayout(form)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save)
        btns.accepted.connect(self._on_accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        # Case Type only exists on the portal's Case-No form; clear a stored
        # type when the search switches to Diary No so no stale type is saved.
        self.search_by.currentIndexChanged.connect(self._sync_case_type)
        self._sync_case_type()

        if case:
            self._load(case)

    def _select(self, combo, value):
        for i in range(combo.count()):
            if combo.itemData(i) == value:
                combo.setCurrentIndex(i)
                return

    def _sync_case_type(self):
        self.case_type.setEnabled(self.search_by.currentData() == "cno")

    def _load(self, case):
        # A damaged record (an earlier fetch wrote the portal's bench name or
        # case-type text into a search field) opens on the values it was added
        # with, so a save repairs it.
        from automation.eproc_scheduler import cestat_search_params
        search = cestat_search_params(
            case, str(case.get("number") or ""), str(case.get("year") or ""))
        self._select(self.bench, str(search.get("bench") or "").lower())
        self._select(self.search_by, str(search.get("search_by") or "dno"))
        self._select(self.case_type, str(search.get("case_type") or "1"))
        self._sync_case_type()
        self.number.setText(str(case.get("number")
                                or case.get("diary_no") or ""))
        self.year.setText(str(case.get("year") or ""))
        self.client_name.setText(str(case.get("client_name") or ""))

    def _on_accept(self):
        number = self.number.text().strip()
        year = self.year.text().strip()
        if not number.isdigit():
            QMessageBox.warning(self, "CESTAT", "Number must be numeric.")
            return
        if len(number) > 6:
            QMessageBox.warning(self, "CESTAT", "Number must be 1 to 6 digits.")
            return
        if len(year) != 4 or not year.isdigit():
            QMessageBox.warning(self, "CESTAT", "Year must be 4 digits.")
            return
        self.accept()

    def value(self) -> dict:
        search_by = self.search_by.currentData()
        return {
            "bench": self.bench.currentData(),
            "bench_label": self.bench.currentText(),
            "search_by": search_by,
            "search_by_label": self.search_by.currentText(),
            # Kept even for a Diary No search: Auto-Fetch can later switch the
            # case to Case No, and a blank value would then need editing again.
            "case_type": self.case_type.currentData(),
            "case_type_label": self.case_type.currentText(),
            "number": self.number.text().strip(),
            "year": self.year.text().strip(),
            "client_name": self.client_name.text().strip(),
        }


class CESTATCasesView(QWidget):
    def __init__(self, store, handlers, parent=None):
        super().__init__(parent)
        self._store = store
        self._h = handlers
        self._rows = []
        self._worker_thread = None
        self._worker = None
        self._build()
        self.reload()

    def _build(self):
        t = _t()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 12, 24, 16)
        outer.setSpacing(10)

        hdr = QHBoxLayout()
        hdr.addWidget(_lbl("CESTAT Cases", 14, bold=True))
        hdr.addStretch(1)
        self.btn_add = _btn("Add CESTAT Case", "primary", height=32)
        self.btn_add.clicked.connect(self.add_case)
        hdr.addWidget(self.btn_add)
        self.btn_draft = _btn("AI Draft", "secondary", height=32)
        self.btn_draft.setToolTip(
            "Open the selected case in Litigation Drafting with its related "
            "notices, replies and orders")
        self.btn_draft.clicked.connect(self.draft_selected)
        hdr.addWidget(self.btn_draft)
        self.btn_fetch = _btn("Fetch / Refresh", "secondary", height=32)
        self.btn_fetch.clicked.connect(self.fetch_selected)
        hdr.addWidget(self.btn_fetch)
        self.btn_edit = _btn("Edit", "secondary", height=32)
        self.btn_edit.clicked.connect(self.edit_selected)
        hdr.addWidget(self.btn_edit)
        self.btn_delete = _btn("Remove", "secondary", height=32)
        self.btn_delete.clicked.connect(self.remove_selected)
        hdr.addWidget(self.btn_delete)
        self.btn_state = _btn("Close Case", "secondary", height=32)
        self.btn_state.clicked.connect(self.toggle_selected_state)
        hdr.addWidget(self.btn_state)
        outer.addLayout(hdr)

        info = _lbl("Add bench, search by (Diary No or Case No) and number with year, "
                    "then Fetch / Refresh. Fetch reads the applicant, bench, status "
                    "and next hearing from the CESTAT portal and saves them. Next "
                    "hearing appears in Calendar.", 10, color=t.text_muted)
        info.setWordWrap(True)
        outer.addWidget(info)

        self.table = QTableWidget(0, len(_COLS))
        self.table.setHorizontalHeaderLabels(list(_COLS))
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet(_table_qss(t))
        hdrv = self.table.horizontalHeader()
        hdrv.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for i, w in enumerate([240, 200, 150, 120, 140, 120, 80]):
            self.table.setColumnWidth(i, w)
        hdrv.setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._sync_state_button)
        # F-47: sortable headers; the store order stays until a header click.
        keys = dict(_SORT_KEYS)
        keys[6] = lambda case: 1 if self._store.case_closed(
            case_uid(MODULE_CESTAT, case.get("id"))) else 0
        self._sorter = HeaderSorter(
            self.table, keys, on_change=self._on_sort_changed)
        outer.addWidget(self.table, 1)

        self.status_lbl = _lbl("", 10, color=t.text_muted)
        outer.addWidget(self.status_lbl)

    def reload(self):
        self._rows = self._store.cestat_cases()
        self._render()
        self._sync_state_button()

    def _sort_rows(self, rows):
        """Apply the chosen header sort to the working rows."""
        if not getattr(self, "_sorter", None) or not self._sorter.state.active:
            return list(rows)
        return self._sorter.sort(rows)

    def _on_sort_changed(self, *_):
        self._render()
        self._sync_state_button()

    def _render(self):
        t = _t()
        selected = self._selected_case()
        selected_id = selected.get("id") if selected else None
        self._rows = self._sort_rows(self._rows)
        self.table.setRowCount(len(self._rows))
        for r, case in enumerate(self._rows):
            closed = self._store.case_closed(case_uid("cestat", case["id"]))
            vals = [
                case.get("name") or case.get("client_name") or "",
                case.get("respondent") or "",
                case.get("case_no") or case.get("diary_no") or case.get("number") or "",
                _bench_label(case.get("bench_label") or case.get("bench")),
                case.get("case_status") or case.get("status") or "",
                case.get("next_hearing") or "",
                "Closed" if closed else "Open",
            ]
            for c, val in enumerate(vals):
                item = QTableWidgetItem(str(val))
                item.setForeground(QColor(t.text_primary))
                if c == 6:
                    item.setForeground(QColor(t.text_muted if closed else t.text_primary))
                if c == 5 and not str(val).strip():
                    item.setText("Not listed yet")
                    item.setForeground(QColor(t.text_muted))
                elif c in (0, 1, 2) and not str(val).strip():
                    item.setText("—")
                    item.setForeground(QColor(t.text_muted))
                self.table.setItem(r, c, item)
        if selected_id is not None:
            for r, case in enumerate(self._rows):
                if case.get("id") == selected_id:
                    self.table.blockSignals(True)
                    self.table.selectRow(r)
                    self.table.blockSignals(False)
                    break
        self.table.resizeRowsToContents()

    def _selected_case(self):
        row = self.table.currentRow()
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def _case_row(self, case_id):
        for case in self._rows:
            if case.get("id") == case_id:
                return case
        return None

    def _sync_state_button(self):
        case = self._selected_case()
        if not case:
            self.btn_state.setText("Close Case")
            self.btn_state.setEnabled(False)
            self.btn_draft.setEnabled(False)
            return
        closed = self._store.case_closed(case_uid("cestat", case["id"]))
        self.btn_state.setText("Reopen Case" if closed else "Close Case")
        self.btn_state.setEnabled(True)
        self.btn_draft.setEnabled(True)

    def draft_selected(self):
        case = self._selected_case()
        handler = getattr(self._h, "draft_case", None)
        if case and callable(handler):
            handler(case_uid("cestat", case["id"]))

    def toggle_selected_state(self):
        case = self._selected_case()
        if not case:
            return
        uid = case_uid("cestat", case["id"])
        closed = self._store.case_closed(uid)
        self._store.set_case_closed(uid, not closed)
        self.status_lbl.setText("Case reopened" if closed else "Case closed")
        self._h.on_changed()
        self.reload()
        self._sync_state_button()

    def add_case(self):
        dlg = CESTATCaseDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        v = dlg.value()
        case = {
            "id": f"cestat_{uuid.uuid4().hex[:10]}",
            "bench": v["bench"], "bench_label": v["bench_label"],
            "search_by": v["search_by"], "search_by_label": v["search_by_label"],
            "case_type": v["case_type"], "case_type_label": v["case_type_label"],
            "number": v["number"],
            "year": v["year"],
            "client_name": v["client_name"],
            "diary_no": "", "case_no": "",
            "case_type_text": "",
            "name": "", "respondent": "",
            "bench_type": "", "court": "",
            "case_status": "Not fetched",
            "next_hearing": "",
            "details_url": "",
            "last_fetched": "",
        }
        self._store.add_cestat_case(case)
        self.status_lbl.setText(f"Added {v['number']}. Click Fetch / Refresh to pull status.")
        self._h.on_changed()
        self.reload()

    def edit_selected(self):
        case = self._selected_case()
        if not case:
            return
        dlg = CESTATCaseDialog(self, case=case)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        v = dlg.value()
        self._store.update_cestat_case(case["id"], **v)
        self._h.on_changed(); self.reload()

    def remove_selected(self):
        case = self._selected_case()
        if not case:
            return
        label = (case.get("case_no") or case.get("diary_no")
                 or case.get("number") or "case")
        if QMessageBox.question(self, "Remove CESTAT case",
                                f"Remove {label}?") \
                != QMessageBox.StandardButton.Yes:
            return
        self._store.delete_cestat_case(case["id"])
        self._h.on_changed(); self.reload()

    def fetch_selected(self):
        case = self._selected_case()
        if not case:
            QMessageBox.information(self, "CESTAT", "Select a case to fetch.")
            return
        if self._worker_thread and self._worker_thread.is_alive():
            QMessageBox.information(self, "CESTAT", "A fetch is already running.")
            return
        # A saved result from an earlier fetch may have put the portal's printed
        # bench name or case type into a field the next search submits;
        # cestat_search_params falls back to the values the case was added with.
        from automation.eproc_scheduler import cestat_search_params
        try:
            params = cestat_search_params(
                case, str(case.get("number") or ""), str(case.get("year") or ""))
        except Exception:
            params = dict(bench=case.get("bench") or "",
                          search_by=case.get("search_by") or "dno",
                          number=case.get("number") or "",
                          year=case.get("year") or "",
                          case_type=case.get("case_type") or None)
        params.update(
            # Same polite attempt cap and pacing as the ITAT / GSTAT tabs.
            max_attempts=6, pace_ms=3500, wall_limit_s=240, headless=True,
        )
        self.status_lbl.setText(f"Fetching {case.get('number') or ''}...")
        self.btn_fetch.setEnabled(False)
        self._worker = _FetchWorker(params)
        self._worker_thread = threading.Thread(target=self._worker.run, daemon=True)
        self._worker.log.connect(lambda m: self.status_lbl.setText(m))
        self._worker.finished.connect(lambda res: self._on_fetch_done(case["id"], res))
        self._worker_thread.start()

    def _on_fetch_done(self, case_id, res):
        self.btn_fetch.setEnabled(True)
        if not res.get("ok"):
            message = _failure_message(res)
            self.status_lbl.setText(message)
            QMessageBox.warning(self, "CESTAT fetch failed", message)
            return
        rows = res.get("rows") or []
        if not rows:
            self._store.update_cestat_case(case_id, case_status="No record found",
                                           next_hearing="", last_fetched=_now_label())
            self.status_lbl.setText("No record found.")
            self._h.on_changed(); self.reload(); return
        row = rows[0] if isinstance(rows[0], dict) else {}
        name = str(row.get("name") or row.get("petitioner") or "").strip()
        nh = str(row.get("next_hearing") or "").strip()
        previous = (self._case_row(case_id) or {}).get("next_hearing") or ""
        self._store.record_hearing_change(case_uid("cestat", case_id), previous, nh)
        self._store.update_cestat_case(
            case_id,
            name=name,
            respondent=str(row.get("respondent") or "").strip(),
            case_status=str(row.get("case_status") or row.get("status") or "").strip(),
            bench_type=str(row.get("bench_type") or "").strip(),
            case_type_text=str(row.get("case_type_text")
                               or row.get("case_type_label") or "").strip(),
            court=str(row.get("court") or "").strip(),
            next_hearing=nh,
            diary_no=str(row.get("diary_no") or "").strip(),
            case_no=str(row.get("case_no") or "").strip(),
            case_year=str(row.get("case_year") or "").strip(),
            filed_on=str(row.get("filed_on") or "").strip(),
            impugned_type=str(row.get("impugned_type") or "").strip(),
            impugned_no=str(row.get("impugned_no") or "").strip(),
            impugned_date=str(row.get("impugned_date") or "").strip(),
            petitioner_advocate=str(row.get("petitioner_advocate") or "").strip(),
            respondent_advocate=str(row.get("respondent_advocate") or "").strip(),
            proceedings=list(row.get("proceedings") or []),
            details_url=str(row.get("details_url") or "").strip(),
            last_fetched=_now_label(),
            last_fetch_result={"reason": res.get("reason"), "row": row,
                               "dialogs": res.get("dialogs", [])},
        )
        self.status_lbl.setText(f"Fetched. Next hearing: {nh or 'Not listed yet'}")
        self._h.on_changed(); self.reload()

    def repaint_theme(self, t):
        self.table.setStyleSheet(_table_qss(t))
        self.status_lbl.setStyleSheet(f"color:{t.text_muted}; font-size:10px;")
