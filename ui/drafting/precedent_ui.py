"""Precedent / grounds / prayer library dialog (Phase 5)."""

from __future__ import annotations

import json

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.drafting.document import DraftDocument
from core.drafting.precedent import PrecedentLibrary
from ui._theme import _t
from ui.drafting.template_ui import (
    _INPUT_QSS,
    _LIST_QSS,
    _apply_dialog_theme,
    _balanced_qss,
)
from ui.helpers import _btn, _lbl
from ui.drafting.icons import themed_icon


class PrecedentLibraryDialog(QDialog):
    """Local user-owned library of grounds, prayers and submission patterns."""

    def __init__(self, library: PrecedentLibrary, doc: DraftDocument | None = None,
                 parent=None):
        super().__init__(parent)
        self._library = library
        self._doc = DraftDocument.from_dict(doc.to_dict()) if doc is not None else None
        self._items: list[dict] = []
        self._loading = False
        self._dirty_doc = False
        self.setWindowTitle("Precedent Library")
        self.setMinimumSize(900, 600)
        self._build()
        self.refresh()
        _apply_dialog_theme(self)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        top = QHBoxLayout()
        top.addWidget(_lbl("Precedent / grounds / prayer library", 14, bold=True))
        top.addStretch(1)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search library…")
        self._search.textChanged.connect(self.refresh)
        top.addWidget(self._search)
        self._kind_combo = QComboBox()
        self._kind_combo.addItems(["All kinds", "ground", "prayer", "submission", "pattern"])
        self._kind_combo.currentIndexChanged.connect(self.refresh)
        top.addWidget(self._kind_combo)
        self._approved_cb = QCheckBox("Approved only")
        self._approved_cb.toggled.connect(self.refresh)
        top.addWidget(self._approved_cb)
        outer.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 6, 0)
        lv.setSpacing(4)
        self._list = QListWidget()
        self._list.currentRowChanged.connect(self._on_selected)
        lv.addWidget(self._list, 1)
        outer_btn = QHBoxLayout()
        for text, slot in (
            ("Add", self._add_clicked),
            ("Edit", self._edit_clicked),
            ("Delete", self._delete_clicked),
        ):
            b = _btn(text, "outline", height=26)
            b.clicked.connect(slot)
            outer_btn.addWidget(b)
        lv.addLayout(outer_btn)
        splitter.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(6, 0, 0, 0)
        rv.setSpacing(6)
        self._meta_lbl = _lbl("Select an item", 11, bold=True)
        self._meta_lbl.setWordWrap(True)
        rv.addWidget(self._meta_lbl)
        self._preview = QPlainTextEdit()
        self._preview.setReadOnly(True)
        rv.addWidget(self._preview, 1)
        self._warn_lbl = _lbl("", 10, color=_t().warning)
        self._warn_lbl.setWordWrap(True)
        rv.addWidget(self._warn_lbl)
        row = QHBoxLayout()
        for text, slot in (
            ("Approve", lambda: self.approve_selected(True)),
            ("Unapprove", lambda: self.approve_selected(False)),
            ("Rate ★", self._rate_clicked),
            ("Insert into Draft", self.insert_selected),
            ("Seed Standards", self.seed_standard),
        ):
            b = _btn(text, "outline", height=26)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        rv.addLayout(row)
        splitter.addWidget(right)
        splitter.setSizes([330, 520])
        outer.addWidget(splitter, 1)

        bottom = QHBoxLayout()
        imp = _btn("Import…", "outline", height=28, icon=themed_icon("import"))
        imp.clicked.connect(self._import_clicked)
        bottom.addWidget(imp)
        exp = _btn("Export…", "outline", height=28, icon=themed_icon("export"))
        exp.clicked.connect(self._export_clicked)
        bottom.addWidget(exp)
        bottom.addStretch(1)
        apply_btn = _btn("Apply to Draft", "primary", height=30, icon=themed_icon("check", "primary"))
        apply_btn.clicked.connect(self.accept)
        bottom.addWidget(apply_btn)
        cancel_btn = _btn("Close", "secondary", height=30, icon=themed_icon("close", "secondary"))
        cancel_btn.clicked.connect(self.reject)
        bottom.addWidget(cancel_btn)
        outer.addLayout(bottom)

    # -- listing ---------------------------------------------------------

    def refresh(self, *_args):
        kind = self._kind_combo.currentText()
        kind = None if kind == "All kinds" else kind
        self._items = self._library.list_items(
            kind=kind, search=self._search.text().strip(),
            approved_only=self._approved_cb.isChecked())
        self._loading = True
        try:
            current_id = self.selected_item_id()
            self._list.clear()
            selected = 0
            for row, item in enumerate(self._items):
                mark = "✓" if item.get("approved") else "•"
                rating = item.get("rating") or 0
                stars = "*" * int(rating) if rating else "-"
                tags = ",".join(item.get("tags") or [])
                label = (f"{mark} [{item.get('kind','ground')}] "
                         f"{item.get('title') or ''} · ★{stars} · "
                         f"used {item.get('usage_count',0)}x"
                         + (f" · {tags}" if tags else ""))
                li = QListWidgetItem(label)
                li.setData(Qt.ItemDataRole.UserRole, item["id"])
                self._list.addItem(li)
                if current_id and item["id"] == current_id:
                    selected = row
            if self._items:
                self._list.setCurrentRow(selected)
                self._on_selected(selected)
            else:
                self._meta_lbl.setText("Library is empty")
                self._preview.setPlainText("")
        finally:
            self._loading = False
        self._refresh_warnings()

    def _refresh_warnings(self):
        report = self._library.duplicate_conflicts()
        bits = []
        if report["duplicates"]:
            bits.append(f"{len(report['duplicates'])} duplicate item(s)")
        if report["conflicting"]:
            bits.append(f"{len(report['conflicting'])} conflicting title group(s)")
        self._warn_lbl.setText("; ".join(bits))

    def _on_selected(self, row: int):
        item = self.selected_item()
        if item is None:
            return
        self._meta_lbl.setText(
            f"{item.get('title')} · {item.get('kind')} · "
            f"{'Approved' if item.get('approved') else 'Not approved'} · "
            f"rating {item.get('rating',0)}/5 · used {item.get('usage_count',0)}x")
        self._preview.setPlainText(str(item.get("text") or ""))

    def items(self):
        return list(self._items)

    def selected_item_id(self):
        item = self._list.currentItem() if hasattr(self, "_list") else None
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def selected_item(self):
        item_id = self.selected_item_id()
        if not item_id:
            return None
        return self._library.get(item_id) or next(
            (i for i in self._items if i["id"] == item_id), None)

    def select_item(self, item_id: str) -> bool:
        for row in range(self._list.count()):
            if self._list.item(row).data(Qt.ItemDataRole.UserRole) == item_id:
                self._list.setCurrentRow(row)
                self._on_selected(row)
                return True
        return False

    def set_filter(self, kind: str | None = None, approved_only: bool = False):
        if kind:
            idx = self._kind_combo.findText(kind)
            if idx >= 0:
                self._kind_combo.setCurrentIndex(idx)
        else:
            self._kind_combo.setCurrentIndex(0)
        self._approved_cb.setChecked(bool(approved_only))
        self.refresh()

    # -- programmatic API -----------------------------------------------

    def add_item(self, kind: str = "ground", title: str = "", text: str = "",
                 tags=None, approved: bool = False, **fields):
        item = self._library.add(kind=kind, title=title, text=text,
                                 tags=tags, approved=approved, **fields)
        self.refresh()
        self.select_item(item["id"])
        return item

    def update_selected(self, **fields):
        item = self.selected_item()
        if item is None:
            return None
        updated = self._library.update(item["id"], **fields)
        self.refresh()
        if updated:
            self.select_item(updated["id"])
        return updated

    def delete_selected(self, confirm: bool = True) -> bool:
        item = self.selected_item()
        if item is None:
            return False
        if confirm:
            answer = QMessageBox.question(
                self, "Delete library item",
                f"Delete “{item.get('title')}” from the library?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return False
        ok = self._library.delete(item["id"])
        if ok:
            self.refresh()
        return ok

    def approve_selected(self, approved: bool = True):
        item = self.selected_item()
        if item is None:
            return None
        updated = self._library.approve(item["id"], approved)
        self.refresh()
        if updated:
            self.select_item(updated["id"])
        return updated

    def rate_selected(self, rating: int):
        item = self.selected_item()
        if item is None:
            return None
        updated = self._library.rate(item["id"], rating)
        self.refresh()
        if updated:
            self.select_item(updated["id"])
        return updated

    def insert_selected(self, section_key: str | None = None) -> bool:
        item = self.selected_item()
        if item is None or self._doc is None:
            return False
        try:
            self._doc = self._library.insert_into_draft(
                self._doc, item["id"], section_key=section_key)
        except Exception as exc:
            self._warn_lbl.setText(str(exc))
            return False
        self._dirty_doc = True
        self.refresh()
        return True

    def result_document(self):
        return DraftDocument.from_dict(self._doc.to_dict()) if self._doc else None

    def document_changed(self) -> bool:
        return self._dirty_doc

    def export_path(self, path: str) -> str:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(self._library.export_json())
        return path

    def import_path(self, path: str) -> dict:
        with open(path, "r", encoding="utf-8") as handle:
            report = self._library.import_json(handle.read())
        self.refresh()
        return report

    def seed_standard(self) -> int:
        count = self._library.seed_standard()
        self.refresh()
        return count

    # -- UI handlers -----------------------------------------------------

    def _add_clicked(self):
        kind, ok = QInputDialog.getItem(
            self, "Add library item", "Kind:",
            ["ground", "prayer", "submission", "pattern"], 0, False)
        if not ok:
            return
        title, ok = QInputDialog.getText(self, "Add library item", "Title:")
        if not ok:
            return
        text, ok = QInputDialog.getMultiLineText(
            self, "Add library item", "Text (use {{merge_fields}}):")
        if ok and text.strip():
            self.add_item(kind=kind, title=title.strip(), text=text.strip())

    def _edit_clicked(self):
        item = self.selected_item()
        if item is None:
            return
        text, ok = QInputDialog.getMultiLineText(
            self, "Edit item", "Text:", text=item.get("text") or "")
        if ok and text.strip():
            self.update_selected(text=text.strip())

    def _delete_clicked(self):
        self.delete_selected(confirm=True)

    def _rate_clicked(self):
        item = self.selected_item()
        if item is None:
            return
        rating, ok = QInputDialog.getInt(
            self, "Rate item", "Rating (0-5):",
            int(item.get("rating") or 0), 0, 5)
        if ok:
            self.rate_selected(rating)

    def _import_clicked(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import precedent library", "",
            "Library JSON (*.json);;All files (*)")
        if path:
            self.import_path(path)

    def _export_clicked(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export precedent library", "precedent-library.json",
            "Library JSON (*.json);;All files (*)")
        if path:
            self.export_path(path)

    def repaint_theme(self, t=None):
        t = t or _t()
        _apply_dialog_theme(self, t)
        self._search.setStyleSheet(_balanced_qss(_INPUT_QSS, t))
        self._list.setStyleSheet(_balanced_qss(_LIST_QSS, t))
