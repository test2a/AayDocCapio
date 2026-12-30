"""Case bundle builder dialog (Phase 6)."""

from __future__ import annotations

import os

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.drafting.document import DraftDocument
from core.drafting.export.bundle_builder import (
    EFILING_PRESETS,
    BundleOptions,
    coerce_options,
    suggest_bundle_filename,
    validate_bundle_plan,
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


class BundleBuilderDialog(QDialog):
    """Configure and build the case bundle from the current draft + annexures."""

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self._page = page
        self._result = None
        self._loading = False
        self.setWindowTitle("Build Case Bundle")
        self.setMinimumSize(940, 680)
        self._build()
        self.refresh()
        _apply_dialog_theme(self)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        outer.addWidget(_lbl("Case Bundle Builder", 14, bold=True))
        outer.addWidget(_lbl(
            "Draft + annexures in order, with index, TOC, table of authorities, "
            "chronology, certificate, bookmarks, pagination and optional Bates "
            "numbering. Existing exports are never overwritten.", 10,
            color=_t().text_muted))

        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 6, 0)
        lv.setSpacing(4)
        lv.addWidget(_lbl("Bundle order (drag or use Up/Down)", 11, bold=True))
        self._items_list = QListWidget()
        self._items_list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self._items_list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self._items_list.setAlternatingRowColors(False)
        lv.addWidget(self._items_list, 1)
        btn_row = QHBoxLayout()
        up = _btn("Up", "outline", height=26, min_width=64, icon=themed_icon("up"))
        up.clicked.connect(lambda: self._move_selected(-1))
        btn_row.addWidget(up)
        down = _btn("Down", "outline", height=26, min_width=72, icon=themed_icon("down"))
        down.clicked.connect(lambda: self._move_selected(1))
        btn_row.addWidget(down)
        btn_row.addStretch(1)
        lv.addLayout(btn_row)
        self._validation_lbl = _lbl("", 10, color=_t().text_muted)
        self._validation_lbl.setWordWrap(True)
        lv.addWidget(self._validation_lbl)
        splitter.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(6, 0, 0, 0)
        rv.setSpacing(6)
        top = QHBoxLayout()
        top.addWidget(_lbl("E-filing preset", 11, bold=True))
        self._preset_combo = QComboBox()
        for pid, preset in EFILING_PRESETS.items():
            self._preset_combo.addItem(f"{preset.name} (≤{preset.max_size_mb:g} MB)", pid)
        self._preset_combo.currentIndexChanged.connect(
            lambda _i: self.refresh_validation())
        top.addWidget(self._preset_combo, 1)
        rv.addLayout(top)

        opts1 = QHBoxLayout()
        opts1.addWidget(_lbl("Max pages per volume", 10, color=_t().text_muted))
        self._volume_spin = QSpinBox()
        self._volume_spin.setRange(0, 5000)
        self._volume_spin.setValue(0)
        self._volume_spin.setSpecialValueText("Single volume")
        self._volume_spin.valueChanged.connect(lambda _v: self.refresh_validation())
        opts1.addWidget(self._volume_spin)
        opts1.addStretch(1)
        rv.addLayout(opts1)

        checks1 = QHBoxLayout()
        self._index_cb = QCheckBox("Index")
        self._index_cb.setChecked(True)
        self._toc_cb = QCheckBox("TOC")
        self._toc_cb.setChecked(True)
        self._toa_cb = QCheckBox("Table of authorities")
        self._toa_cb.setChecked(True)
        self._chrono_cb = QCheckBox("Chronology")
        self._chrono_cb.setChecked(True)
        for cb in (self._index_cb, self._toc_cb, self._toa_cb, self._chrono_cb):
            cb.toggled.connect(lambda _c: self.refresh_validation())
            checks1.addWidget(cb)
        rv.addLayout(checks1)

        checks2 = QHBoxLayout()
        self._cert_cb = QCheckBox("Certificate")
        self._cert_cb.setChecked(True)
        self._attach_cb = QCheckBox("Annexure separator sheets")
        self._attach_cb.setChecked(True)
        self._bookmarks_cb = QCheckBox("Bookmarks")
        self._bookmarks_cb.setChecked(True)
        self._pages_cb = QCheckBox("Continuous page numbers")
        self._pages_cb.setChecked(True)
        for cb in (self._cert_cb, self._attach_cb, self._bookmarks_cb,
                   self._pages_cb):
            checks2.addWidget(cb)
        self._allow_unresolved_cb = QCheckBox("Allow unresolved warnings")
        self._allow_unresolved_cb.setToolTip(
            "Allow building with missing required fields or unresolved "
            "cross-references. They are recorded as warnings.")
        self._allow_unresolved_cb.toggled.connect(
            lambda _c: self.refresh_validation())
        checks2.addWidget(self._allow_unresolved_cb)
        rv.addLayout(checks2)

        bates_row = QHBoxLayout()
        self._bates_cb = QCheckBox("Bates numbering")
        bates_row.addWidget(self._bates_cb)
        bates_row.addWidget(_lbl("Prefix", 10, color=_t().text_muted))
        self._bates_prefix = QLineEdit("SYN-")
        self._bates_prefix.setMaximumWidth(90)
        bates_row.addWidget(self._bates_prefix)
        bates_row.addWidget(_lbl("Start", 10, color=_t().text_muted))
        self._bates_start = QSpinBox()
        self._bates_start.setRange(1, 999999999)
        self._bates_start.setValue(1)
        bates_row.addWidget(self._bates_start)
        bates_row.addWidget(_lbl("Pad", 10, color=_t().text_muted))
        self._bates_pad = QSpinBox()
        self._bates_pad.setRange(1, 10)
        self._bates_pad.setValue(4)
        bates_row.addWidget(self._bates_pad)
        self._bates_pos = QComboBox()
        self._bates_pos.addItems([
            "bottom-right", "bottom-left", "top-right", "top-left", "bottom-center"])
        bates_row.addWidget(self._bates_pos)
        rv.addLayout(bates_row)

        cert_row = QHBoxLayout()
        self._place_edit = QLineEdit()
        self._place_edit.setPlaceholderText("Place")
        self._date_edit = QLineEdit()
        self._date_edit.setPlaceholderText("Date (compilation certificate)")
        self._advocate_edit = QLineEdit()
        self._advocate_edit.setPlaceholderText("Advocate / CA")
        cert_row.addWidget(self._place_edit)
        cert_row.addWidget(self._date_edit)
        cert_row.addWidget(self._advocate_edit)
        rv.addLayout(cert_row)

        out_row = QHBoxLayout()
        out_row.addWidget(_lbl("Output file/folder", 10, color=_t().text_muted))
        self._output_edit = QLineEdit()
        self._output_edit.setPlaceholderText(
            "Choose output PDF path or folder (blank = current folder with preset name)")
        out_row.addWidget(self._output_edit, 1)
        browse = _btn("Browse…", "outline", height=26, icon=themed_icon("add_files"))
        browse.clicked.connect(self._browse_clicked)
        out_row.addWidget(browse)
        rv.addLayout(out_row)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        rv.addWidget(self._log, 1)
        splitter.addWidget(right)
        splitter.setSizes([300, 620])
        outer.addWidget(splitter, 1)

        bottom = QHBoxLayout()
        self._status_lbl = _lbl("", 10, color=_t().text_muted)
        self._status_lbl.setWordWrap(True)
        bottom.addWidget(self._status_lbl, 1)
        validate_btn = _btn("Validate", "outline", height=30, icon=themed_icon("check"))
        validate_btn.clicked.connect(self.refresh_validation)
        bottom.addWidget(validate_btn)
        self._build_btn = _btn("Build Bundle", "primary", height=30, icon=themed_icon("bundle", "primary"))
        self._build_btn.clicked.connect(self._build_clicked)
        bottom.addWidget(self._build_btn)
        close_btn = _btn("Close", "secondary", height=30, icon=themed_icon("close", "secondary"))
        close_btn.clicked.connect(self.accept)
        bottom.addWidget(close_btn)
        outer.addLayout(bottom)

    # -- data ------------------------------------------------------------

    def _doc(self) -> DraftDocument:
        return DraftDocument.from_dict(
            self._page._editor.document().to_dict())

    def refresh(self):
        self._loading = True
        try:
            doc = self._doc()
            from core.drafting import numbering
            self._annexures = numbering.list_annexures(doc)
            self._items_list.clear()
            for annex in self._annexures:
                label = annex.get("label") or ""
                title = annex.get("title") or ""
                src = annex.get("source_document_id") or "no document"
                item = QListWidgetItem(f"{label} — {title} [{src}]")
                item.setData(Qt.ItemDataRole.UserRole, annex["id"])
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsDragEnabled)
                self._items_list.addItem(item)
        finally:
            self._loading = False
        self.refresh_validation()

    def annexure_order(self):
        return [self._items_list.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self._items_list.count())]

    def set_annexure_order(self, order_ids):
        wanted = list(order_ids or [])
        rows = []
        for i in range(self._items_list.count()):
            item = self._items_list.takeItem(0)
            rows.append(item)
        by_id = {i.data(Qt.ItemDataRole.UserRole): i for i in rows}
        ordered = [by_id[aid] for aid in wanted if aid in by_id]
        ordered.extend(i for i in rows if i not in ordered)
        for item in ordered:
            self._items_list.addItem(item)

    def move_annexure(self, annexure_id: str, delta: int) -> bool:
        ids = self.annexure_order()
        if annexure_id not in ids:
            return False
        idx = ids.index(annexure_id)
        new_idx = max(0, min(len(ids) - 1, idx + int(delta)))
        if new_idx == idx:
            return False
        ids.pop(idx)
        ids.insert(new_idx, annexure_id)
        self.set_annexure_order(ids)
        return True

    def _move_selected(self, delta: int):
        item = self._items_list.currentItem()
        if item is not None:
            self.move_annexure(item.data(Qt.ItemDataRole.UserRole), delta)

    def preset(self) -> str:
        return self._preset_combo.currentData() or "default"

    def set_preset(self, preset_id: str) -> bool:
        idx = self._preset_combo.findData(preset_id)
        if idx < 0:
            return False
        self._preset_combo.setCurrentIndex(idx)
        return True

    def options(self) -> BundleOptions:
        bates = None
        if self._bates_cb.isChecked():
            bates = {
                "prefix": self._bates_prefix.text(),
                "start": int(self._bates_start.value()),
                "padding": int(self._bates_pad.value()),
                "position": self._bates_pos.currentText(),
            }
        return BundleOptions(
            title=self._page._title_edit.text().strip() or "Bundle",
            preset=self.preset(),
            volume_max_pages=(int(self._volume_spin.value())
                              if self._volume_spin.value() > 0 else None),
            include_index=self._index_cb.isChecked(),
            include_toc=self._toc_cb.isChecked(),
            include_toa=self._toa_cb.isChecked(),
            include_chronology=self._chrono_cb.isChecked(),
            include_certificate=self._cert_cb.isChecked(),
            separator_sheets=self._attach_cb.isChecked(),
            bookmarks=self._bookmarks_cb.isChecked(),
            page_numbering=self._pages_cb.isChecked(),
            bates=bates,
            annexure_order=self.annexure_order(),
            place=self._place_edit.text().strip(),
            filing_date=self._date_edit.text().strip(),
            advocate_name=self._advocate_edit.text().strip(),
            allow_unresolved=self._allow_unresolved_cb.isChecked(),
        )

    def set_options(self, **fields):
        mapping = {
            "preset": self.set_preset,
        }
        if "preset" in fields:
            self.set_preset(str(fields["preset"]))
        if "volume_max_pages" in fields:
            self._volume_spin.setValue(int(fields["volume_max_pages"] or 0))
        for key, widget in (
            ("include_index", self._index_cb),
            ("include_toc", self._toc_cb),
            ("include_toa", self._toa_cb),
            ("include_chronology", self._chrono_cb),
            ("include_certificate", self._cert_cb),
            ("separator_sheets", self._attach_cb),
            ("bookmarks", self._bookmarks_cb),
            ("page_numbering", self._pages_cb),
            ("allow_unresolved", self._allow_unresolved_cb),
        ):
            if key in fields:
                widget.setChecked(bool(fields[key]))
        if "bates" in fields:
            bates = fields["bates"]
            self._bates_cb.setChecked(bool(bates))
            if isinstance(bates, dict):
                if "prefix" in bates:
                    self._bates_prefix.setText(str(bates["prefix"]))
                if "start" in bates:
                    self._bates_start.setValue(int(bates["start"]))
                if "padding" in bates:
                    self._bates_pad.setValue(int(bates["padding"]))
                if "position" in bates:
                    idx = self._bates_pos.findText(str(bates["position"]))
                    if idx >= 0:
                        self._bates_pos.setCurrentIndex(idx)
        for key, widget in (("place", self._place_edit),
                            ("filing_date", self._date_edit),
                            ("advocate_name", self._advocate_edit),
                            ("title", None)):
            if key in fields and widget is not None:
                widget.setText(str(fields[key] or ""))
        self.refresh_validation()

    def validate(self) -> dict:
        try:
            return validate_bundle_plan(
                self._doc(), self._page.documents(), self.options())
        except Exception as exc:
            return {"ok": False, "errors": [str(exc)], "warnings": [],
                    "annexures": []}

    def refresh_validation(self):
        if self._loading:
            return
        report = self.validate()
        t = _t()
        if report["ok"]:
            text = "Ready to build."
            if report.get("warnings"):
                text += " Warnings: " + "; ".join(report["warnings"][:3])
            self._validation_lbl.setStyleSheet(
                f"color:{t.success if not report.get('warnings') else t.warning}; "
                "font-size:10px;")
        else:
            text = "Blocked: " + "; ".join(report["errors"][:4])
            self._validation_lbl.setStyleSheet(
                f"color:{t.error}; font-size:10px;")
        self._validation_lbl.setText(text)
        return report

    def build(self, output_path: str | None = None,
              allow_unresolved: bool | None = None) -> dict:
        path = output_path if output_path is not None else self._output_edit.text().strip()
        if allow_unresolved is None:
            allow_unresolved = self._allow_unresolved_cb.isChecked()
        try:
            result = self._page.build_bundle(
                path or None, options=self.options(),
                allow_unresolved=bool(allow_unresolved))
        except Exception as exc:
            self._status_lbl.setText(f"Build failed: {exc}")
            self._log.setPlainText(self._status_lbl.text())
            self._result = None
            return {}
        self._result = result
        lines = [
            f"Built {len(result['volumes'])} volume(s), "
            f"{result['page_count']} page(s), preset {result['preset']}.",
            f"Manifest: {result['manifest_path']}",
        ]
        for vol in result["volumes"]:
            lines.append(
                f"  {vol['filename']}: pages {vol['page_start']}–{vol['page_end']}"
                f" ({vol['bytes']} bytes)")
        if result.get("bates_stamps"):
            lines.append(
                f"Bates: {result['bates_stamps'][0]} … {result['bates_stamps'][-1]}")
        if result.get("warnings"):
            lines.append("Warnings: " + "; ".join(result["warnings"]))
        self._log.setPlainText("\n".join(lines))
        self._status_lbl.setText(
            f"Built {len(result['volumes'])} volume(s) · {result['page_count']} pages")
        return result

    def last_result(self):
        return self._result

    def _browse_clicked(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Bundle output", self._output_edit.text().strip() or "",
            "PDF files (*.pdf);;All files (*)")
        if path:
            self._output_edit.setText(path)

    def _build_clicked(self):
        path = self._output_edit.text().strip()
        if not path:
            suggested = suggest_bundle_filename(self.options(), self._doc())
            path, _ = QFileDialog.getSaveFileName(
                self, "Build case bundle", suggested,
                "PDF files (*.pdf);;All files (*)")
            if not path:
                return
            self._output_edit.setText(path)
        self.build(path)

    def repaint_theme(self, t=None):
        t = t or _t()
        _apply_dialog_theme(self, t)
        self._items_list.setStyleSheet(_balanced_qss(_LIST_QSS, t))
        self._log.setStyleSheet(_balanced_qss(_INPUT_QSS, t))
        self.refresh_validation()
