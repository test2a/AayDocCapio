"""AI drafting actions dialog (Phase 5): review, edit, accept/reject proposals."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QPlainTextEdit,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ui._theme import _t
from ui.drafting.template_ui import (
    _INPUT_QSS,
    _LIST_QSS,
    _apply_dialog_theme,
    _balanced_qss,
)
from ui.helpers import _btn, _lbl
from ui.drafting.icons import themed_icon


class AIActionsDialog(QDialog):
    """Run grounded drafting actions; nothing is inserted without acceptance."""

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self._page = page
        self._mode = ""
        self._result = None
        self._items: list[dict] = []
        self._checked: dict[int, bool] = {}
        self.setWindowTitle("AI Drafting Actions")
        self.setMinimumSize(940, 640)
        self._build()
        _apply_dialog_theme(self)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        outer.addWidget(_lbl("AI Drafting Actions", 14, bold=True))
        outer.addWidget(_lbl(
            "Every action uses the current case's ticked source documents only. "
            "Proposals carry citations and are never inserted until you tick and "
            "accept them.", 10, color=_t().text_muted))
        actions = QHBoxLayout()
        for text, slot in (
            ("Fill Case Details", self.run_fill_case_details),
            ("Write Synopsis", self.run_write_synopsis),
            ("Suggest Grounds", self.run_suggest_grounds),
            ("Summarise", self.run_summarise),
            ("Extract Chronology", self.run_extract_chronology),
            ("Consistency Check", self.run_consistency),
        ):
            btn = _btn(text, "outline", height=28)
            btn.clicked.connect(slot)
            actions.addWidget(btn)
        outer.addLayout(actions)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(
            ["Accept", "Field / Item", "Proposed value", "Source / citation"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.itemChanged.connect(self._on_item_changed)
        splitter.addWidget(self._table)
        self._text_edit = QPlainTextEdit()
        self._text_edit.setPlaceholderText(
            "Synopsis / summary / consistency report / editable proposal text")
        splitter.addWidget(self._text_edit)
        splitter.setSizes([300, 180])
        outer.addWidget(splitter, 1)

        self._status_lbl = _lbl("", 10, color=_t().text_muted)
        self._status_lbl.setWordWrap(True)
        outer.addWidget(self._status_lbl)

        bottom = QHBoxLayout()
        self._select_all_btn = _btn("Select All", "outline", height=28, icon=themed_icon("check"))
        self._select_all_btn.clicked.connect(lambda: self.set_all_checked(True))
        bottom.addWidget(self._select_all_btn)
        self._clear_btn = _btn("Clear Selection", "outline", height=28, icon=themed_icon("close"))
        self._clear_btn.clicked.connect(lambda: self.set_all_checked(False))
        bottom.addWidget(self._clear_btn)
        bottom.addStretch(1)
        self._accept_btn = _btn("Accept Selected", "primary", height=30, icon=themed_icon("check", "primary"))
        self._accept_btn.clicked.connect(self.apply_checked)
        bottom.addWidget(self._accept_btn)
        close_btn = _btn("Close", "secondary", height=30, icon=themed_icon("close", "secondary"))
        close_btn.clicked.connect(self.accept)
        bottom.addWidget(close_btn)
        outer.addLayout(bottom)
        self._sync_theme()

    def _sync_theme(self, t=None):
        t = t or _t()
        self._table.setStyleSheet(_balanced_qss(_LIST_QSS, t))
        self._text_edit.setStyleSheet(_balanced_qss(_INPUT_QSS, t))

    # -- running actions --------------------------------------------------

    def _selected_profile(self):
        try:
            panel = self._page.assistant_panel()
            profile = panel.selected_profile() if panel is not None else None
            if profile is not None:
                return profile
        except Exception:
            pass
        return self._page.profile_manager().task_profile("chat")

    def _call_action(self, method_name: str, **kwargs):
        method = getattr(self._page, method_name)
        profile = self._selected_profile()
        result = method(profile=profile, allow_cloud=False, **kwargs)
        if result is not None and getattr(result, "status", "") == "consent_required":
            if self._page._prompt_cloud_consent(profile):
                result = method(profile=profile, allow_cloud=True, **kwargs)
        self._result = result
        return result

    def _clear_results(self):
        self._table.setRowCount(0)
        self._checked = {}
        self._items = []
        self._text_edit.setPlainText("")

    def _display_result(self, result, mode: str):
        self._mode = mode
        self._clear_results()
        if result is None:
            self._status_lbl.setText("No result.")
            return
        self._text_edit.setPlainText(result.text or "")
        self._items = list(result.items or [])
        self._table.setRowCount(len(self._items))
        for row, item in enumerate(self._items):
            chk = QTableWidgetItem("")
            chk.setFlags(Qt.ItemFlag.ItemIsEnabled |
                         Qt.ItemFlag.ItemIsSelectable |
                         Qt.ItemFlag.ItemIsUserCheckable)
            chk.setCheckState(Qt.CheckState.Unchecked)
            self._checked[row] = False
            self._table.setItem(row, 0, chk)
            if mode == "fill_case_details":
                label = item.get("label") or item.get("key") or ""
                value = item.get("value") or item.get("answer") or ""
                source = (f"{item.get('doc_title') or item.get('doc_id')} · "
                          f"p.{item.get('page')} · para {item.get('paragraph')}"
                          f" — “{item.get('quote','')}”")
            elif mode == "suggest_grounds":
                label = item.get("title") or "Ground"
                value = item.get("text") or ""
                lib = item.get("library_item") or {}
                cites = ", ".join(
                    f"{c.get('doc_title') or c.get('doc_id')} p.{c.get('page')}"
                    for c in item.get("citations") or [])
                source = (item.get("reason") or "")
                if lib:
                    source += f" | Library: {lib.get('title','')}"
                if cites:
                    source += f" | {cites}"
            elif mode == "extract_chronology":
                label = item.get("date") or ""
                value = item.get("description") or ""
                source = (f"{item.get('doc_title') or item.get('doc_id')} · "
                          f"p.{item.get('page')} — “{item.get('quote','')}”")
            else:
                label = item.get("title") or item.get("kind") or ""
                value = item.get("text") or item.get("value") or ""
                source = str(item.get("reason") or "")
            for col, val in enumerate((label, value, source), start=1):
                cell = QTableWidgetItem(str(val))
                if col == 3:
                    cell.setToolTip(str(val))
                self._table.setItem(row, col, cell)
        self._table.resizeColumnsToContents()
        self._table.horizontalHeader().setStretchLastSection(True)
        status = getattr(result, "status", "")
        citations = len(getattr(result, "citations", []) or [])
        rejected = len(getattr(result, "rejected", []) or [])
        self._status_lbl.setText(
            f"{mode.replace('_', ' ').title()}: {status} · "
            f"{len(self._items)} proposal(s) · {citations} citation(s)"
            + (f" · {rejected} rejected" if rejected else ""))
        self._accept_btn.setEnabled(mode != "consistency")
        self._sync_theme()

    def run_fill_case_details(self):
        result = self._call_action("ai_fill_case_details")
        self._display_result(result, "fill_case_details")
        return result

    def run_write_synopsis(self):
        result = self._call_action("ai_write_synopsis")
        self._display_result(result, "write_synopsis")
        return result

    def run_suggest_grounds(self):
        result = self._call_action("ai_suggest_grounds")
        self._display_result(result, "suggest_grounds")
        return result

    def run_summarise(self):
        result = self._call_action("ai_summarise")
        self._display_result(result, "summarise")
        return result

    def run_extract_chronology(self):
        result = self._call_action("ai_extract_chronology")
        self._display_result(result, "extract_chronology")
        return result

    def run_consistency(self):
        result = self._page.consistency_check()
        self._result = result
        self._mode = "consistency"
        self._clear_results()
        lines = []
        if result.get("ok"):
            lines.append("Consistency check passed: no date/amount/identity mismatches found.")
        else:
            lines.append(f"Consistency check found {len(result.get('issues') or [])} issue(s):")
            for issue in result.get("issues") or []:
                lines.append(f"- [{issue.get('kind')}] {issue.get('message')}")
                if issue.get("draft_value"):
                    lines.append(f"  Draft value: {issue['draft_value']}")
                for entry in issue.get("values") or []:
                    lines.append(
                        f"  {entry.get('source')}: {entry.get('value')}")
        self._text_edit.setPlainText("\n".join(lines))
        self._table.setRowCount(len(result.get("issues") or []))
        for row, issue in enumerate(result.get("issues") or []):
            chk = QTableWidgetItem("")
            chk.setFlags(Qt.ItemFlag.ItemIsEnabled |
                         Qt.ItemFlag.ItemIsSelectable)
            self._table.setItem(row, 0, chk)
            self._table.setItem(row, 1, QTableWidgetItem(
                str(issue.get("field") or "")))
            self._table.setItem(row, 2, QTableWidgetItem(
                str(issue.get("message") or "")))
            vals = "; ".join(f"{e.get('source')}: {e.get('value')}"
                             for e in issue.get("values") or [])
            self._table.setItem(row, 3, QTableWidgetItem(vals))
        self._items = list(result.get("issues") or [])
        self._status_lbl.setText(
            f"Consistency: {'ok' if result.get('ok') else 'issues found'}")
        self._accept_btn.setEnabled(False)
        return result

    # -- review / accept --------------------------------------------------

    def _on_item_changed(self, item):
        if item is None or item.column() != 0:
            return
        self._checked[item.row()] = (
            item.checkState() == Qt.CheckState.Checked)

    def set_all_checked(self, checked: bool = True):
        for row in range(self._table.rowCount()):
            item = self._table.item(row, 0)
            if item is not None and (item.flags() & Qt.ItemFlag.ItemIsUserCheckable):
                item.setCheckState(Qt.CheckState.Checked if checked
                                   else Qt.CheckState.Unchecked)

    def select_all(self, checked: bool = True):
        self.set_all_checked(checked)

    def set_checked(self, indices, checked: bool = True):
        wanted = set(indices)
        for row in range(self._table.rowCount()):
            item = self._table.item(row, 0)
            if item is not None and (item.flags() & Qt.ItemFlag.ItemIsUserCheckable):
                item.setCheckState(
                    Qt.CheckState.Checked if (row in wanted and checked)
                    else Qt.CheckState.Unchecked)

    def checked_indices(self):
        out = []
        for row in range(self._table.rowCount()):
            item = self._table.item(row, 0)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                out.append(row)
        return out

    def checked_items(self):
        return [self._items[i] for i in self.checked_indices()
                if 0 <= i < len(self._items)]

    def proposals(self):
        return list(self._items)

    def mode(self):
        return self._mode

    def last_result(self):
        return self._result

    def text_value(self) -> str:
        return self._text_edit.toPlainText()

    def set_text_value(self, text: str):
        self._text_edit.setPlainText(text or "")

    def apply_checked(self):
        if self._mode == "fill_case_details":
            items = self.checked_items()
            if not items:
                self._status_lbl.setText("Tick at least one field to accept.")
                return False
            ok = self._page.apply_case_detail_proposals(items)
            self._status_lbl.setText(
                "Applied case-detail proposals." if ok else "Could not apply proposals.")
            return ok
        if self._mode == "write_synopsis":
            text = self._text_edit.toPlainText().strip()
            if not text:
                return False
            ok = self._page.apply_synopsis(text)
            self._status_lbl.setText("Synopsis applied." if ok else "Could not apply synopsis.")
            return ok
        if self._mode == "suggest_grounds":
            items = self.checked_items()
            if not items:
                self._status_lbl.setText("Tick at least one suggestion to accept.")
                return False
            count = self._page.accept_ground_suggestions(items)
            self._status_lbl.setText(
                f"Accepted {count} ground suggestion(s).")
            return count > 0
        if self._mode == "summarise":
            text = self._text_edit.toPlainText().strip()
            if not text:
                return False
            ok = self._page.apply_section_text("Summary", text, "summary")
            self._status_lbl.setText("Summary inserted." if ok else "Could not insert summary.")
            return ok
        if self._mode == "extract_chronology":
            items = self.checked_items()
            if not items:
                self._status_lbl.setText("Tick at least one event to accept.")
                return False
            ok = self._page.apply_chronology(items)
            self._status_lbl.setText("Chronology applied." if ok else "Could not apply chronology.")
            return ok
        return None

    def repaint_theme(self, t=None):
        _apply_dialog_theme(self, t)
        self._sync_theme(t)
