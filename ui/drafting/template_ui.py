"""Template gallery, editor, case-details and standard-library dialogs (Phase 2)."""

from __future__ import annotations

import os
import re

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.drafting.document import Block, new_id
from core.drafting.templates import (
    DEFAULT_CASE_FIELDS,
    Template,
    TemplateField,
    TemplateSection,
    case_field_values,
    standard_grounds,
    standard_prayers,
    validate_case_details,
)
from ui._theme import _t
from ui.helpers import _btn, _lbl
from ui.drafting.icons import themed_icon


def _balanced_qss(fmt: str, t, extra: str = "") -> str:
    return fmt.format(
        bg_panel=t.bg_panel, bg_input=t.bg_input,
        bg_table_alt=t.bg_table_alt, text_primary=t.text_primary,
        text_muted=t.text_muted, border=t.border,
        border_focus=t.border_focus, accent=t.accent,
        accent_text=t.accent_text, accent_light=t.accent_light,
        accent_hover=t.accent_hover, success=t.success,
        warning=t.warning, error=t.error,
    ) + extra


_INPUT_QSS = (
    "QLineEdit,QPlainTextEdit,QComboBox{{background:{bg_input};"
    "color:{text_primary};border:1px solid {border};border-radius:5px;"
    "padding:4px 7px;font-size:11px;}}"
    "QLineEdit:focus,QPlainTextEdit:focus,QComboBox:focus{{"
    "border-color:{border_focus};}}"
    "QLineEdit:disabled,QPlainTextEdit:disabled{{background:{bg_table_alt};"
    "color:{text_muted};}}"
)
_LIST_QSS = (
    "QListWidget,QTableWidget{{background:{bg_panel};color:{text_primary};"
    "border:1px solid {border};border-radius:5px;font-size:11px;"
    "gridline-color:{border};}}"
    "QListWidget::item:selected,QTableWidget::item:selected{{"
    "background:{accent_light};color:{text_primary};}}"
    "QHeaderView::section{{background:{bg_table_alt};color:{text_muted};"
    "border:none;border-bottom:1px solid {border};padding:3px 5px;"
    "font-weight:bold;}}"
)
_TAB_QSS = (
    "QTabWidget::pane{{border:1px solid {border};border-radius:5px;"
    "background:{bg_panel};}}"
    "QTabBar::tab{{background:transparent;color:{text_muted};"
    "padding:4px 10px;font-size:11px;font-weight:bold;border:none;}}"
    "QTabBar::tab:selected{{color:{text_primary};"
    "border-bottom:2px solid {border_focus};}}"
)


def _apply_dialog_theme(dialog, t=None):
    t = t or _t()
    dialog.setStyleSheet(
        f"QDialog{{background:{t.bg_window};color:{t.text_primary};}}"
        f"QLabel{{color:{t.text_primary};font-size:11px;}}")
    for widget in dialog.findChildren(QLineEdit):
        widget.setStyleSheet(_balanced_qss(_INPUT_QSS, t))
    for widget in dialog.findChildren(QPlainTextEdit):
        widget.setStyleSheet(_balanced_qss(_INPUT_QSS, t))
    for widget in dialog.findChildren(QComboBox):
        widget.setStyleSheet(_balanced_qss(_INPUT_QSS, t))
    for widget in dialog.findChildren(QListWidget):
        widget.setStyleSheet(_balanced_qss(_LIST_QSS, t))
    for widget in dialog.findChildren(QTableWidget):
        widget.setStyleSheet(_balanced_qss(_LIST_QSS, t))
    for widget in dialog.findChildren(QTabWidget):
        widget.setStyleSheet(_balanced_qss(_TAB_QSS, t))


def _section_text_to_blocks(text: str) -> list[dict]:
    blocks: list[dict] = []
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        stripped = line.strip()
        if stripped.startswith("# "):
            blocks.append({"kind": "heading", "text": stripped[2:].strip(),
                           "level": 1})
        elif stripped.startswith("## "):
            blocks.append({"kind": "heading", "text": stripped[3:].strip(),
                           "level": 2})
        elif stripped.startswith("- ") or stripped.startswith("* "):
            blocks.append({"kind": "bullet_item", "text": stripped[2:].strip()})
        elif re.match(r"^\d+[.)]\s+", stripped):
            text_part = re.sub(r"^\d+[.)]\s+", "", stripped)
            blocks.append({"kind": "numbered_item", "text": text_part})
        elif stripped.startswith("|") and stripped.endswith("|"):
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if blocks and blocks[-1].get("kind") == "table":
                blocks[-1]["rows"].append(cells)
            else:
                blocks.append({"kind": "table", "rows": [cells]})
        else:
            blocks.append({"kind": "paragraph", "text": stripped})
    return blocks or [{"kind": "paragraph", "text": ""}]


def _blocks_to_section_text(blocks) -> str:
    lines: list[str] = []
    counter = 0
    for raw in blocks or []:
        if isinstance(raw, Block):
            block = raw.to_dict()
        elif isinstance(raw, dict):
            block = raw
        else:
            block = {"kind": "paragraph", "text": str(raw)}
        kind = block.get("kind", "paragraph")
        if kind == "heading":
            level = max(1, min(int(block.get("level") or 1), 2))
            lines.append("#" * level + " " + str(block.get("text") or ""))
            counter = 0
        elif kind == "bullet_item":
            lines.append("- " + str(block.get("text") or ""))
            counter = 0
        elif kind == "numbered_item":
            counter += 1
            lines.append(f"{counter}. " + str(block.get("text") or ""))
        elif kind == "table":
            for row in block.get("rows") or []:
                lines.append("| " + " | ".join(str(c) for c in row) + " |")
            counter = 0
        elif kind == "page_break":
            lines.append("<!-- page-break -->")
            counter = 0
        elif kind == "image":
            lines.append(f"![{block.get('alt') or ''}]({block.get('src') or ''})")
            counter = 0
        else:
            lines.append(str(block.get("text") or ""))
            counter = 0
    return "\n".join(lines)


class TemplateGalleryDialog(QDialog):
    """Browse built-in and custom templates, preview and use/duplicate/edit."""

    templateChosen = pyqtSignal(object)

    def __init__(self, library, case=None, parent=None):
        super().__init__(parent)
        self._library = library
        self._case = case
        self._templates: list[Template] = []
        self.setWindowTitle("Templates")
        self.setMinimumSize(860, 560)
        self._build()
        self.refresh()
        _apply_dialog_theme(self)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        top = QHBoxLayout()
        top.addWidget(_lbl("Template library", 14, bold=True))
        top.addStretch(1)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search templates…")
        self._search.setMinimumWidth(180)
        self._search.textChanged.connect(self.refresh)
        top.addWidget(self._search)
        self._filter = QComboBox()
        self._filter.addItems(["All", "Built-in", "Custom"])
        self._filter.currentIndexChanged.connect(self.refresh)
        top.addWidget(self._filter)
        outer.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._list = QListWidget()
        self._list.currentRowChanged.connect(self._on_selection_changed)
        self._list.itemDoubleClicked.connect(lambda _item: self.use_selected())
        splitter.addWidget(self._list)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(4)
        self._meta_lbl = _lbl("Select a template", 11, bold=True)
        self._meta_lbl.setWordWrap(True)
        rv.addWidget(self._meta_lbl)
        self._preview = QPlainTextEdit()
        self._preview.setReadOnly(True)
        rv.addWidget(self._preview, 1)
        splitter.addWidget(right)
        splitter.setSizes([300, 520])
        outer.addWidget(splitter, 1)

        btns = QHBoxLayout()
        self._use_btn = _btn("Use Template", "primary", height=30, icon=themed_icon("template", "primary"))
        self._use_btn.clicked.connect(self.use_selected)
        btns.addWidget(self._use_btn)
        self._dup_btn = _btn("Duplicate", "outline", height=30, icon=themed_icon("duplicate"))
        self._dup_btn.clicked.connect(lambda: self.duplicate_selected())
        btns.addWidget(self._dup_btn)
        self._edit_btn = _btn("Edit", "outline", height=30, icon=themed_icon("edit"))
        self._edit_btn.clicked.connect(self.edit_selected)
        btns.addWidget(self._edit_btn)
        self._import_btn = _btn("Import…", "outline", height=30, icon=themed_icon("import"))
        self._import_btn.clicked.connect(self._import_clicked)
        btns.addWidget(self._import_btn)
        self._export_btn = _btn("Export…", "outline", height=30, icon=themed_icon("export"))
        self._export_btn.clicked.connect(self._export_clicked)
        btns.addWidget(self._export_btn)
        self._delete_btn = _btn("Delete", "outline", height=30, icon=themed_icon("delete"))
        self._delete_btn.clicked.connect(lambda: self.delete_selected())
        btns.addWidget(self._delete_btn)
        btns.addStretch(1)
        close_btn = _btn("Close", "secondary", height=30, icon=themed_icon("close", "secondary"))
        close_btn.clicked.connect(self.reject)
        btns.addWidget(close_btn)
        outer.addLayout(btns)
        self._templates = []

    def refresh(self, *_args):
        needle = self._search.text().strip().lower()
        mode = self._filter.currentText()
        current_id = self.selected_template_id()
        self._templates = [
            tpl for tpl in self._library.list_all()
            if (mode == "All"
                or (mode == "Built-in" and tpl.built_in)
                or (mode == "Custom" and not tpl.built_in))
            and (not needle
                 or needle in tpl.name.lower()
                 or needle in tpl.forum.lower()
                 or needle in tpl.case_type.lower()
                 or needle in tpl.description.lower())
        ]
        self._list.blockSignals(True)
        self._list.clear()
        selected_row = 0
        for row, tpl in enumerate(self._templates):
            marker = "Built-in" if tpl.built_in else "Custom"
            label = (f"{tpl.name}  ·  {tpl.forum or '—'} / "
                     f"{tpl.case_type or '—'}  ·  v{tpl.version}  ·  {marker}")
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, tpl.id)
            self._list.addItem(item)
            if current_id and tpl.id == current_id:
                selected_row = row
        self._list.blockSignals(False)
        if self._templates:
            self._list.setCurrentRow(selected_row)
            self._on_selection_changed(selected_row)
        else:
            self._meta_lbl.setText("No templates match")
            self._preview.setPlainText("")
        self._update_buttons()

    def _update_buttons(self):
        tpl = self.selected_template()
        has = tpl is not None
        self._use_btn.setEnabled(has)
        self._dup_btn.setEnabled(has)
        self._edit_btn.setEnabled(has)
        self._export_btn.setEnabled(has)
        self._delete_btn.setEnabled(bool(has and not tpl.built_in))

    def select_template(self, template_id: str) -> bool:
        for row in range(self._list.count()):
            item = self._list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == template_id:
                self._list.setCurrentRow(row)
                self._on_selection_changed(row)
                return True
        return False

    def selected_template_id(self):
        item = self._list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def selected_template(self):
        tid = self.selected_template_id()
        if not tid:
            return None
        return next((t for t in self._templates if t.id == tid), None)

    def _on_selection_changed(self, _row):
        tpl = self.selected_template()
        self._update_buttons()
        if tpl is None:
            return
        fields_txt = ", ".join(f.key for f in tpl.fields)
        self._meta_lbl.setText(
            f"{tpl.name} · {tpl.forum or '—'} · {tpl.case_type or '—'} · "
            f"v{tpl.version} · {'Built-in' if tpl.built_in else 'Custom'}\n"
            f"Sections: {len(tpl.sections)} · Fields: {fields_txt or '—'}")
        values = case_field_values(self._case) if self._case is not None else {}
        try:
            preview = self._library.render_preview(tpl, values)
        except Exception as exc:
            preview = f"Preview unavailable: {exc}"
        self._preview.setPlainText(preview)

    def use_selected(self):
        tpl = self.selected_template()
        if tpl is None:
            return None
        self.templateChosen.emit(tpl)
        self.accept()
        return tpl

    def duplicate_selected(self, new_name: str | None = None):
        tpl = self.selected_template()
        if tpl is None:
            return None
        try:
            copy_tpl = self._library.duplicate(tpl.id, new_name)
        except Exception as exc:
            QMessageBox.warning(self, "Duplicate template", str(exc))
            return None
        self.refresh()
        self.select_template(copy_tpl.id)
        return copy_tpl

    def delete_selected(self, confirm: bool = True) -> bool:
        tpl = self.selected_template()
        if tpl is None or tpl.built_in:
            return False
        if confirm:
            answer = QMessageBox.question(
                self, "Delete template",
                f"Delete custom template “{tpl.name}”?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return False
        ok = bool(self._library.delete(tpl.id))
        if ok:
            self.refresh()
        return ok

    def edit_selected(self):
        tpl = self.selected_template()
        if tpl is None:
            return None
        dlg = TemplateEditorDialog(self._library, tpl, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            saved = dlg.saved_template
            self.refresh()
            if saved is not None:
                self.select_template(saved.id)
            return saved
        return None

    def import_path(self, path: str):
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
        try:
            tpl = self._library.import_template(text)
        except Exception as exc:
            QMessageBox.warning(self, "Import template", str(exc))
            return None
        self.refresh()
        self.select_template(tpl.id)
        return tpl

    def export_selected(self, path: str) -> str | None:
        tpl = self.selected_template()
        if tpl is None:
            return None
        text = self._library.export_template(tpl.id)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def _import_clicked(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import template", "", "Template JSON (*.json);;All files (*)")
        if path:
            self.import_path(path)

    def _export_clicked(self):
        tpl = self.selected_template()
        if tpl is None:
            return
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", tpl.name).strip("_") or "template"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export template", f"{safe}.json",
            "Template JSON (*.json);;All files (*)")
        if path:
            self.export_selected(path)

    def repaint_theme(self, t=None):
        _apply_dialog_theme(self, t)


class TemplateEditorDialog(QDialog):
    """Create/edit a custom template with fields, sections and preview."""

    def __init__(self, library, template=None, parent=None):
        super().__init__(parent)
        self._library = library
        self._editing_builtin = bool(template is not None and template.built_in)
        if template is None:
            self._template = Template(id=new_id("tpl"), name="New Template")
        elif template.built_in:
            self._template = template.duplicate(template.name)
            self._template.name = template.name
        else:
            self._template = Template.from_dict(template.to_dict())
        self._sections: list[dict] = []
        for section in self._template.sections:
            self._sections.append({
                "key": section.key,
                "title": section.title,
                "included": bool(section.included),
                "required": bool(section.required),
                "text": _blocks_to_section_text(section.blocks),
                "meta": dict(section.meta or {}),
            })
        if not self._sections:
            self._sections.append({"key": "case_details", "title": "Case Details",
                                   "included": True, "required": True,
                                   "text": "", "meta": {}})
        self._current_section = -1
        self.saved_template = None
        self.setWindowTitle("Edit Template" if template is not None
                            else "New Template")
        self.setMinimumSize(920, 640)
        self._build()
        self._load_template()
        _apply_dialog_theme(self)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        form = QFormLayout()
        self._name_edit = QLineEdit()
        form.addRow("Name", self._name_edit)
        self._desc_edit = QLineEdit()
        form.addRow("Description", self._desc_edit)
        row = QHBoxLayout()
        self._forum_edit = QLineEdit()
        self._forum_edit.setPlaceholderText("e.g. ITAT")
        row.addWidget(QLabel("Forum"))
        row.addWidget(self._forum_edit, 1)
        self._case_type_edit = QLineEdit()
        self._case_type_edit.setPlaceholderText("e.g. Appeal")
        row.addWidget(QLabel("Case type"))
        row.addWidget(self._case_type_edit, 1)
        self._draft_type_edit = QLineEdit()
        self._draft_type_edit.setPlaceholderText("e.g. Form 36")
        row.addWidget(QLabel("Draft type"))
        row.addWidget(self._draft_type_edit, 1)
        form.addRow("", row)
        outer.addLayout(form)
        self._version_lbl = _lbl("", 10, color=_t().text_muted)
        outer.addWidget(self._version_lbl)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(4)
        lh = QHBoxLayout()
        lh.addWidget(_lbl("Sections", 11, bold=True))
        lh.addStretch(1)
        add_sec = _btn("Add section", "outline", height=24, min_width=98, icon=themed_icon("add"))
        add_sec.clicked.connect(lambda: self.add_section("new_section",
                                                         "New Section", ""))
        lh.addWidget(add_sec)
        rem_sec = _btn("Remove", "outline", height=24, min_width=88, icon=themed_icon("remove"))
        rem_sec.clicked.connect(self._remove_current_section)
        lh.addWidget(rem_sec)
        lv.addLayout(lh)
        self._section_list = QListWidget()
        self._section_list.currentRowChanged.connect(self._on_section_selected)
        lv.addWidget(self._section_list, 1)

        self._sec_title = QLineEdit()
        self._sec_key = QLineEdit()
        self._sec_included = QCheckBox("Included by default")
        self._sec_required = QCheckBox("Required section")
        sec_row = QHBoxLayout()
        sec_row.addWidget(QLabel("Title"))
        sec_row.addWidget(self._sec_title, 1)
        sec_row.addWidget(QLabel("Key"))
        sec_row.addWidget(self._sec_key, 1)
        sec_row.addWidget(self._sec_included)
        sec_row.addWidget(self._sec_required)
        lv.addLayout(sec_row)
        self._section_text = QPlainTextEdit()
        self._section_text.setPlaceholderText(
            "Section template text. Use # for headings, - for bullets, "
            "1. for numbered points, and {{merge_field}} tokens.")
        lv.addWidget(self._section_text, 2)
        splitter.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(4)
        fh = QHBoxLayout()
        fh.addWidget(_lbl("Merge fields", 11, bold=True))
        fh.addStretch(1)
        add_f = _btn("Add field", "outline", height=24, min_width=90, icon=themed_icon("add"))
        add_f.clicked.connect(lambda: self.add_field("new_field", "New field"))
        fh.addWidget(add_f)
        rem_f = _btn("Remove field", "outline", height=24, min_width=106, icon=themed_icon("remove"))
        rem_f.clicked.connect(self._remove_current_field)
        fh.addWidget(rem_f)
        rv.addLayout(fh)
        self._fields_table = QTableWidget(0, 4)
        self._fields_table.setHorizontalHeaderLabels(
            ["Key", "Label", "Required", "Default"])
        self._fields_table.verticalHeader().setVisible(False)
        self._fields_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self._fields_table.horizontalHeader().setStretchLastSection(True)
        rv.addWidget(self._fields_table, 1)
        rv.addWidget(_lbl("Preview", 11, bold=True))
        self._preview = QPlainTextEdit()
        self._preview.setReadOnly(True)
        rv.addWidget(self._preview, 2)
        splitter.addWidget(right)
        splitter.setSizes([500, 380])
        outer.addWidget(splitter, 1)

        btns = QHBoxLayout()
        prev_btn = _btn("Preview", "outline", height=30, icon=themed_icon("search"))
        prev_btn.clicked.connect(self.preview_text)
        btns.addWidget(prev_btn)
        btns.addStretch(1)
        save_btn = _btn("Save Template", "primary", height=30, icon=themed_icon("save", "primary"))
        save_btn.clicked.connect(self.save_template)
        btns.addWidget(save_btn)
        cancel_btn = _btn("Cancel", "secondary", height=30, icon=themed_icon("close", "secondary"))
        cancel_btn.clicked.connect(self.reject)
        btns.addWidget(cancel_btn)
        outer.addLayout(btns)

    def _load_template(self):
        tpl = self._template
        self._name_edit.setText(tpl.name)
        self._desc_edit.setText(tpl.description)
        self._forum_edit.setText(tpl.forum)
        self._case_type_edit.setText(tpl.case_type)
        self._draft_type_edit.setText(tpl.draft_type)
        self._version_lbl.setText(
            f"Version {tpl.version}"
            + (" · built-in templates save as a custom copy"
               if self._editing_builtin else ""))
        for fld in tpl.fields:
            self._append_field_row(fld.key, fld.label, fld.required,
                                   fld.default)
        self._refresh_sections()
        if self._sections:
            self._section_list.setCurrentRow(0)
            self._on_section_selected(0)

    def _refresh_sections(self):
        self._section_list.blockSignals(True)
        self._section_list.clear()
        for sec in self._sections:
            label = sec["title"] or sec["key"]
            if not sec.get("included", True):
                label += " (excluded)"
            if sec.get("required"):
                label += " *"
            self._section_list.addItem(label)
        self._section_list.blockSignals(False)
        if 0 <= self._current_section < self._section_list.count():
            self._section_list.setCurrentRow(self._current_section)

    def _save_current_section_widgets(self):
        i = self._current_section
        if 0 <= i < len(self._sections):
            self._sections[i]["title"] = self._sec_title.text().strip()
            self._sections[i]["key"] = self._sec_key.text().strip()
            self._sections[i]["included"] = self._sec_included.isChecked()
            self._sections[i]["required"] = self._sec_required.isChecked()
            self._sections[i]["text"] = self._section_text.toPlainText()
        self._refresh_sections()

    def _on_section_selected(self, row: int):
        if self._current_section != row:
            self._save_current_section_widgets()
        self._current_section = row
        if row < 0 or row >= len(self._sections):
            self._sec_title.clear()
            self._sec_key.clear()
            self._section_text.setPlainText("")
            return
        sec = self._sections[row]
        self._sec_title.setText(sec.get("title", ""))
        self._sec_key.setText(sec.get("key", ""))
        self._sec_included.setChecked(bool(sec.get("included", True)))
        self._sec_required.setChecked(bool(sec.get("required", False)))
        self._section_text.setPlainText(sec.get("text", ""))

    # -- programmatic API for tests -------------------------------------

    def set_name(self, text: str):
        self._name_edit.setText(text)

    def add_section(self, key: str, title: str, text: str,
                    included: bool = True, required: bool = False) -> int:
        self._save_current_section_widgets()
        self._sections.append({
            "key": key, "title": title, "included": bool(included),
            "required": bool(required), "text": text or "", "meta": {},
        })
        idx = len(self._sections) - 1
        self._refresh_sections()
        self._current_section = idx
        self._section_list.setCurrentRow(idx)
        self._on_section_selected(idx)
        return idx

    def remove_section(self, index: int) -> bool:
        if index < 0 or index >= len(self._sections):
            return False
        self._save_current_section_widgets()
        self._sections.pop(index)
        self._current_section = min(index, len(self._sections) - 1)
        self._refresh_sections()
        if self._sections:
            self._section_list.setCurrentRow(self._current_section)
            self._on_section_selected(self._current_section)
        return True

    def set_section_text(self, index: int, text: str):
        self._save_current_section_widgets()
        if 0 <= index < len(self._sections):
            self._sections[index]["text"] = text or ""
            if index == self._current_section:
                self._section_text.setPlainText(text or "")

    def section_text(self, index: int) -> str:
        if index == self._current_section:
            self._sections[index]["text"] = self._section_text.toPlainText()
        return self._sections[index]["text"] if 0 <= index < len(self._sections) else ""

    def _append_field_row(self, key="", label="", required=False, default=""):
        row = self._fields_table.rowCount()
        self._fields_table.insertRow(row)
        self._fields_table.setItem(row, 0, QTableWidgetItem(str(key)))
        self._fields_table.setItem(row, 1, QTableWidgetItem(str(label)))
        chk = QTableWidgetItem("")
        chk.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable |
                     Qt.ItemFlag.ItemIsUserCheckable)
        chk.setCheckState(Qt.CheckState.Checked if required
                          else Qt.CheckState.Unchecked)
        self._fields_table.setItem(row, 2, chk)
        self._fields_table.setItem(row, 3, QTableWidgetItem(str(default)))
        return row

    def add_field(self, key: str, label: str, required: bool = False,
                  default: str = "") -> int:
        return self._append_field_row(key, label, required, default)

    def _remove_current_field(self):
        row = self._fields_table.currentRow()
        if row < 0 and self._fields_table.rowCount():
            row = self._fields_table.rowCount() - 1
        if row >= 0:
            self._fields_table.removeRow(row)

    def _remove_current_section(self):
        self.remove_section(self._current_section)

    def fields(self) -> list[dict]:
        out = []
        for row in range(self._fields_table.rowCount()):
            key_item = self._fields_table.item(row, 0)
            label_item = self._fields_table.item(row, 1)
            req_item = self._fields_table.item(row, 2)
            def_item = self._fields_table.item(row, 3)
            key = key_item.text().strip() if key_item else ""
            if not key:
                continue
            out.append({
                "key": key,
                "label": (label_item.text().strip() if label_item else key),
                "required": (req_item is not None and
                             req_item.checkState() == Qt.CheckState.Checked),
                "default": def_item.text() if def_item else "",
                "source": "case",
            })
        return out

    def _collect_template(self) -> Template:
        self._save_current_section_widgets()
        sections = []
        for sec in self._sections:
            sections.append(TemplateSection(
                key=sec.get("key") or "section",
                title=sec.get("title") or sec.get("key") or "Section",
                included=bool(sec.get("included", True)),
                required=bool(sec.get("required", False)),
                blocks=_section_text_to_blocks(sec.get("text", "")),
                meta=dict(sec.get("meta") or {}),
            ))
        base = self._template
        tpl = Template(
            id=base.id,
            name=self._name_edit.text().strip() or "Untitled Template",
            description=self._desc_edit.text().strip(),
            forum=self._forum_edit.text().strip(),
            case_type=self._case_type_edit.text().strip(),
            draft_type=self._draft_type_edit.text().strip(),
            version=base.version,
            built_in=False,
            fields=[TemplateField.from_dict(f) for f in self.fields()],
            sections=sections,
            standard_prayers=list(base.standard_prayers),
            standard_grounds=list(base.standard_grounds),
            checklist=list(base.checklist),
            export_defaults=dict(base.export_defaults or {}),
            meta=dict(base.meta or {}),
        )
        return tpl

    def preview_text(self) -> str:
        tpl = self._collect_template()
        try:
            values = {f.key: f.default for f in tpl.fields if f.default}
            text = self._library.render_preview(tpl, values)
        except Exception as exc:
            text = f"Preview unavailable: {exc}"
        self._preview.setPlainText(text)
        return text

    def save_template(self):
        tpl = self._collect_template()
        problems = tpl.validate()
        if problems:
            QMessageBox.warning(self, "Template", "\n".join(problems))
            return None
        try:
            existing = self._library.get(tpl.id)
            bump = existing is not None and not existing.built_in
            saved = self._library.save(tpl, bump_version=bump)
        except Exception as exc:
            QMessageBox.warning(self, "Save template", str(exc))
            return None
        self.saved_template = saved
        self.accept()
        return saved

    def repaint_theme(self, t=None):
        _apply_dialog_theme(self, t)


class CaseDetailsDialog(QDialog):
    """Case-details fields driven by the current template, with lock/approve."""

    def __init__(self, fields, values=None, locked=None, approved=None,
                 parent=None):
        super().__init__(parent)
        self._fields = [
            TemplateField.from_dict(f) for f in (fields or DEFAULT_CASE_FIELDS)
        ]
        self._values = dict(values or {})
        self._locked = set(locked or [])
        self._approved = set(approved or [])
        self._controls: dict[str, dict] = {}
        self.setWindowTitle("Case Details")
        self.setMinimumSize(640, 480)
        self._build()
        self._load_values()
        _apply_dialog_theme(self)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        outer.addWidget(_lbl(
            "Case details fill merge fields across the draft. Required fields "
            "are marked *. Locked fields are protected from automatic changes; "
            "Approved marks a reviewed value.", 10, color=_t().text_muted))
        self._table = QTableWidget(len(self._fields), 4)
        self._table.setHorizontalHeaderLabels(
            ["Field", "Value", "Lock", "Approved"])
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        for row, fld in enumerate(self._fields):
            label = fld.label or fld.key
            if fld.required:
                label += " *"
            item = QTableWidgetItem(label)
            item.setToolTip(f"Field key: {fld.key}"
                            + (" · Required" if fld.required else ""))
            self._table.setItem(row, 0, item)
            edit = QLineEdit()
            if fld.default:
                edit.setPlaceholderText(str(fld.default))
            self._table.setCellWidget(row, 1, edit)
            lock = QCheckBox()
            self._table.setCellWidget(row, 2, lock)
            approve = QCheckBox()
            self._table.setCellWidget(row, 3, approve)
            self._controls[fld.key] = {
                "field": fld, "edit": edit, "lock": lock,
                "approve": approve, "row": row,
            }
        self._table.resizeColumnsToContents()
        self._table.setColumnWidth(1, max(220, self._table.columnWidth(1)))
        outer.addWidget(self._table, 1)
        self._error_lbl = _lbl("", 10, color=_t().error)
        self._error_lbl.setWordWrap(True)
        outer.addWidget(self._error_lbl)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons
        outer.addWidget(buttons)

    def _load_values(self):
        for key, ctrl in self._controls.items():
            value = self._values.get(key, "")
            ctrl["edit"].setText("" if value is None else str(value))
            ctrl["lock"].setChecked(key in self._locked)
            ctrl["approve"].setChecked(key in self._approved)

    def values(self) -> dict[str, str]:
        return {key: ctrl["edit"].text().strip()
                for key, ctrl in self._controls.items()}

    def set_values(self, mapping: dict):
        for key, ctrl in self._controls.items():
            if key in mapping:
                ctrl["edit"].setText(
                    "" if mapping[key] is None else str(mapping[key]))

    def locked_keys(self) -> list[str]:
        return sorted(k for k, c in self._controls.items() if c["lock"].isChecked())

    def approved_keys(self) -> list[str]:
        return sorted(k for k, c in self._controls.items()
                      if c["approve"].isChecked())

    def set_locked(self, key: str, value: bool = True):
        if key in self._controls:
            self._controls[key]["lock"].setChecked(bool(value))

    def set_approved(self, key: str, value: bool = True):
        if key in self._controls:
            self._controls[key]["approve"].setChecked(bool(value))

    def validate(self) -> list[str]:
        values = self.values()
        missing = validate_case_details(self._fields, values)
        if missing:
            labels = [self._controls[k]["field"].label if k in self._controls
                      else k for k in missing]
            self._error_lbl.setText(
                "Required fields missing: " + ", ".join(labels))
        else:
            self._error_lbl.setText("Checklist complete.")
        return missing

    def repaint_theme(self, t=None):
        _apply_dialog_theme(self, t)


class StandardLibraryDialog(QDialog):
    """Browse standard prayers/grounds and insert the selected one."""

    insertRequested = pyqtSignal(str, object)

    def __init__(self, prayers=None, grounds=None, parent=None):
        super().__init__(parent)
        self._prayers = list(prayers if prayers is not None
                             else standard_prayers())
        self._grounds = list(grounds if grounds is not None
                             else standard_grounds())
        self.setWindowTitle("Standard Prayers and Grounds")
        self.setMinimumSize(720, 480)
        self._build()
        self._load_lists()
        _apply_dialog_theme(self)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        outer.addWidget(_lbl(
            "Insert a standard prayer or ground into the current draft. "
            "Merge tokens resolve when case details are applied.", 10,
            color=_t().text_muted))
        self._tabs = QTabWidget()
        self._tabs.setStyleSheet(_balanced_qss(_TAB_QSS, _t()))
        self._prayer_list = QListWidget()
        self._ground_list = QListWidget()
        for widget in (self._prayer_list, self._ground_list):
            widget.currentRowChanged.connect(self._on_selection_changed)
        self._tabs.addTab(self._prayer_list, "Prayers")
        self._tabs.addTab(self._ground_list, "Grounds")
        self._tabs.currentChanged.connect(self._on_selection_changed)
        outer.addWidget(self._tabs, 1)
        self._preview = QPlainTextEdit()
        self._preview.setReadOnly(True)
        self._preview.setMaximumHeight(140)
        outer.addWidget(self._preview)
        btns = QHBoxLayout()
        btns.addStretch(1)
        self._insert_btn = _btn("Insert Selected", "primary", height=30, icon=themed_icon("check", "primary"))
        self._insert_btn.clicked.connect(self.insert_selected)
        btns.addWidget(self._insert_btn)
        close_btn = _btn("Close", "secondary", height=30, icon=themed_icon("close", "secondary"))
        close_btn.clicked.connect(self.reject)
        btns.addWidget(close_btn)
        outer.addLayout(btns)

    def _load_lists(self):
        self._prayer_list.clear()
        self._ground_list.clear()
        for item in self._prayers:
            li = QListWidgetItem(item.get("title") or item.get("id") or "Prayer")
            li.setData(Qt.ItemDataRole.UserRole, item.get("id"))
            li.setToolTip(str(item.get("text") or ""))
            self._prayer_list.addItem(li)
        for item in self._grounds:
            li = QListWidgetItem(item.get("title") or item.get("id") or "Ground")
            li.setData(Qt.ItemDataRole.UserRole, item.get("id"))
            li.setToolTip(str(item.get("text") or ""))
            self._ground_list.addItem(li)
        if self._prayer_list.count():
            self._prayer_list.setCurrentRow(0)
        if self._ground_list.count():
            self._ground_list.setCurrentRow(0)
        self._on_selection_changed()

    def select_kind(self, kind: str) -> bool:
        kind = (kind or "").lower()
        if kind.startswith("prayer"):
            self._tabs.setCurrentIndex(0)
            return True
        if kind.startswith("ground"):
            self._tabs.setCurrentIndex(1)
            return True
        return False

    def select_item(self, item_id: str) -> bool:
        for tab_idx, items, widget in (
                (0, self._prayers, self._prayer_list),
                (1, self._grounds, self._ground_list)):
            for row, item in enumerate(items):
                if str(item.get("id")) == str(item_id):
                    self._tabs.setCurrentIndex(tab_idx)
                    widget.setCurrentRow(row)
                    self._on_selection_changed()
                    return True
        return False

    def _active_list(self):
        return self._prayer_list if self._tabs.currentIndex() == 0 else self._ground_list

    def _active_pool(self):
        return self._prayers if self._tabs.currentIndex() == 0 else self._grounds

    def selected_item(self):
        widget = self._active_list()
        item = widget.currentItem()
        if item is None:
            return None
        item_id = item.data(Qt.ItemDataRole.UserRole)
        pool = self._active_pool()
        found = next((i for i in pool if str(i.get("id")) == str(item_id)), None)
        return dict(found) if found else None

    def _on_selection_changed(self, *_args):
        item = self.selected_item()
        self._preview.setPlainText(str(item.get("text") or "") if item else "")
        self._insert_btn.setEnabled(item is not None)

    def insert_selected(self):
        item = self.selected_item()
        if item is None:
            return None
        kind = "prayer" if self._tabs.currentIndex() == 0 else "ground"
        self.insertRequested.emit(kind, item)
        self.accept()
        return item

    def repaint_theme(self, t=None):
        _apply_dialog_theme(self, t)
