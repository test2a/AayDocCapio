"""Cover page dialog (Phase 3) with template presets and per-case fields."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.drafting.cover import (
    COVER_FIELDS,
    COVER_TEMPLATES,
    build_cover_blocks,
    cover_templates,
)
from core.drafting.document import DraftDocument
from ui._theme import _t
from ui.helpers import _btn, _lbl
from ui.drafting.icons import themed_icon
from ui.drafting.template_ui import _apply_dialog_theme


class CoverPageDialog(QDialog):
    """Edit cover page template and fields; preview generated blocks."""

    def __init__(self, fields=None, template: str = "default",
                 included: bool = True, parent=None):
        super().__init__(parent)
        self._fields: dict[str, str] = {
            f.key: ("" if (fields or {}).get(f.key) is None
                    else str((fields or {}).get(f.key, "")))
            for f in COVER_FIELDS
        }
        self._edits: dict[str, QLineEdit] = {}
        self.setWindowTitle("Cover Page")
        self.setMinimumSize(760, 600)
        self._build(template, included)
        _apply_dialog_theme(self)

    def _build(self, template: str, included: bool):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 14)
        outer.setSpacing(8)
        outer.addWidget(_lbl(
            "The cover page is stored as the first section and included in "
            "export when ticked. Fields merge into the template.",
            10, color=_t().text_muted))
        top = QHBoxLayout()
        top.addWidget(_lbl("Template", 11, bold=True))
        self._template_combo = QComboBox()
        for item in cover_templates():
            self._template_combo.addItem(item["name"], item["id"])
        idx = self._template_combo.findData(template or "default")
        self._template_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self._template_combo.currentIndexChanged.connect(
            lambda _i: self._update_preview())
        top.addWidget(self._template_combo, 1)
        self._included_cb = QCheckBox("Include cover page in export")
        self._included_cb.setChecked(bool(included))
        self._included_cb.toggled.connect(lambda _c: self._update_preview())
        top.addWidget(self._included_cb)
        outer.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(12)
        form_holder = QWidget()
        form = QFormLayout(form_holder)
        form.setContentsMargins(4, 4, 4, 4)
        form.setSpacing(6)
        for fld in COVER_FIELDS:
            edit = QLineEdit(self._fields.get(fld.key, ""))
            edit.setPlaceholderText(fld.label)
            edit.textChanged.connect(lambda _t: self._update_preview())
            self._edits[fld.key] = edit
            form.addRow(fld.label, edit)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(form_holder)
        body.addWidget(scroll, 1)
        right = QVBoxLayout()
        right.addWidget(_lbl("Preview", 11, bold=True))
        self._preview = QPlainTextEdit()
        self._preview.setReadOnly(True)
        right.addWidget(self._preview, 1)
        body.addLayout(right, 1)
        outer.addLayout(body, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        ok_btn = _btn("Apply Cover Page", "primary", height=30, icon=themed_icon("cover", "primary"))
        ok_btn.clicked.connect(self.accept)
        btns.addWidget(ok_btn)
        cancel_btn = _btn("Cancel", "secondary", height=30, icon=themed_icon("close", "secondary"))
        cancel_btn.clicked.connect(self.reject)
        btns.addWidget(cancel_btn)
        outer.addLayout(btns)
        self._update_preview()

    # -- programmatic API -------------------------------------------------

    def template(self) -> str:
        return self._template_combo.currentData() or "default"

    def set_template(self, template_id: str) -> bool:
        idx = self._template_combo.findData(template_id)
        if idx < 0:
            return False
        self._template_combo.setCurrentIndex(idx)
        self._update_preview()
        return True

    def values(self) -> dict[str, str]:
        return {key: edit.text().strip() for key, edit in self._edits.items()}

    def set_values(self, mapping: dict) -> None:
        for key, value in (mapping or {}).items():
            if key in self._edits:
                self._edits[key].setText(
                    "" if value is None else str(value))
        self._update_preview()

    def included(self) -> bool:
        return self._included_cb.isChecked()

    def set_included(self, value: bool) -> None:
        self._included_cb.setChecked(bool(value))
        self._update_preview()

    def preview_text(self) -> str:
        doc = DraftDocument(
            title="Cover Preview",
            sections=[],
        )
        from core.drafting.document import Section
        doc.sections.append(Section(
            title="Cover Page",
            blocks=build_cover_blocks(self.template(), self.values()),
            meta={"section_key": "cover_page"}))
        self._preview.setPlainText(doc.to_markdown(include_title=False))
        return self._preview.toPlainText()

    def _update_preview(self):
        if hasattr(self, "_preview"):
            self.preview_text()

    def repaint_theme(self, t=None):
        _apply_dialog_theme(self, t)
