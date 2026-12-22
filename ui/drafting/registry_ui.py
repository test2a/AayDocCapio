"""Registry/index dialog for Phase 3 annexures, grounds, authorities and index."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.drafting.document import DraftDocument
from core.drafting import numbering
from ui._theme import _t
from ui.helpers import _btn, _lbl
from ui.drafting.icons import themed_icon
from ui.drafting.template_ui import _apply_dialog_theme


class RegistryIndexDialog(QDialog):
    """Manage annexures, grounds, authorities and inspect the draft index."""

    insertRequested = pyqtSignal(str, str)

    def __init__(self, doc: DraftDocument, source_documents=None, parent=None):
        super().__init__(parent)
        self._doc = DraftDocument.from_dict(doc.to_dict())
        self._source_documents = list(source_documents or [])
        self._loading = False
        self.setWindowTitle("Registries and Index")
        self.setMinimumSize(860, 600)
        self._build()
        self._refresh_all()
        _apply_dialog_theme(self)

    # -- shell -----------------------------------------------------------

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        outer.addWidget(_lbl(
            "Annexures and authorities use stable IDs with derived labels; "
            "reordering renumbers them automatically. Cross-references use "
            "[[kind:id]] tokens.", 10, color=_t().text_muted))
        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_annexures_tab(), "Annexures")
        self._tabs.addTab(self._build_grounds_tab(), "Grounds")
        self._tabs.addTab(self._build_authorities_tab(), "Authorities")
        self._tabs.addTab(self._build_index_tab(), "Index")
        outer.addWidget(self._tabs, 1)

        self._status_lbl = _lbl("", 10, color=_t().text_muted)
        self._status_lbl.setWordWrap(True)
        outer.addWidget(self._status_lbl)

        btns = QHBoxLayout()
        ref_btn = _btn("Insert Reference…", "outline", height=28, icon=themed_icon("add"))
        ref_btn.clicked.connect(self._insert_reference_clicked)
        btns.addWidget(ref_btn)
        btns.addStretch(1)
        apply_btn = _btn("Apply", "primary", height=30, icon=themed_icon("check", "primary"))
        apply_btn.clicked.connect(self.accept)
        btns.addWidget(apply_btn)
        cancel_btn = _btn("Cancel", "secondary", height=30, icon=themed_icon("close", "secondary"))
        cancel_btn.clicked.connect(self.reject)
        btns.addWidget(cancel_btn)
        outer.addLayout(btns)

    def _build_annexures_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self._annex_list = QListWidget()
        self._annex_list.currentRowChanged.connect(
            lambda _r: self._refresh_buttons())
        lay.addWidget(self._annex_list, 1)
        bar = QHBoxLayout()
        for text, slot in (
            ("Add", self._add_annexure_clicked),
            ("Edit", self._edit_annexure_clicked),
            ("Remove", self._remove_annexure_clicked),
            ("Up", lambda: self._move_selected_annexure(-1)),
            ("Down", lambda: self._move_selected_annexure(1)),
        ):
            btn = _btn(text, "outline", height=26)
            btn.clicked.connect(slot)
            bar.addWidget(btn)
        bar.addStretch(1)
        lay.addLayout(bar)
        return w

    def _build_grounds_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self._grounds_list = QListWidget()
        lay.addWidget(self._grounds_list, 1)
        bar = QHBoxLayout()
        for text, slot in (
            ("Add", self._add_ground_clicked),
            ("Edit", self._edit_ground_clicked),
            ("Remove", self._remove_ground_clicked),
            ("Up", lambda: self._move_selected_ground(-1)),
            ("Down", lambda: self._move_selected_ground(1)),
        ):
            btn = _btn(text, "outline", height=26)
            btn.clicked.connect(slot)
            bar.addWidget(btn)
        bar.addStretch(1)
        lay.addLayout(bar)
        return w

    def _build_authorities_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self._auth_list = QListWidget()
        lay.addWidget(self._auth_list, 1)
        bar = QHBoxLayout()
        for text, slot in (
            ("Add", self._add_authority_clicked),
            ("Edit", self._edit_authority_clicked),
            ("Remove", self._remove_authority_clicked),
        ):
            btn = _btn(text, "outline", height=26)
            btn.clicked.connect(slot)
            bar.addWidget(btn)
        bar.addStretch(1)
        lay.addLayout(bar)
        return w

    def _build_index_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self._para_number_cb = QCheckBox("Number paragraphs in PDF export")
        self._para_number_cb.setChecked(
            bool((self._doc.meta or {}).get("number_paragraphs")))
        self._para_number_cb.toggled.connect(self.set_paragraph_numbering)
        lay.addWidget(self._para_number_cb)
        self._index_view = QPlainTextEdit()
        self._index_view.setReadOnly(True)
        lay.addWidget(self._index_view, 1)
        return w

    # -- refresh ---------------------------------------------------------

    def _refresh_all(self):
        self._loading = True
        try:
            self._annex_list.clear()
            for item in self.annexures():
                src = item.get("source_document_id") or "no document"
                li = QListWidgetItem(
                    f"{item['label']} — {item.get('title') or '(untitled)'} "
                    f"[{src}]")
                li.setData(Qt.ItemDataRole.UserRole, item["id"])
                self._annex_list.addItem(li)
            self._grounds_list.clear()
            for item in self.grounds():
                text = (item.get("text") or "").strip().replace("\n", " ")
                if len(text) > 80:
                    text = text[:77] + "…"
                li = QListWidgetItem(f"{item['label']} — {text}")
                li.setData(Qt.ItemDataRole.UserRole, item["id"])
                self._grounds_list.addItem(li)
            self._auth_list.clear()
            for item in self.authorities():
                issue = numbering.citation_format_issue(item.get("citation", ""))
                suffix = " [invalid format]" if issue else ""
                li = QListWidgetItem(
                    f"{item.get('citation') or '(no citation)'}"
                    f"{' — ' + item['title'] if item.get('title') else ''}{suffix}")
                li.setData(Qt.ItemDataRole.UserRole, item["id"])
                self._auth_list.addItem(li)
            self._para_number_cb.setChecked(
                bool((self._doc.meta or {}).get("number_paragraphs")))
            self._refresh_index()
            self._refresh_status()
        finally:
            self._loading = False
        self._refresh_buttons()

    def _refresh_index(self):
        data = self.index_data()
        lines = ["TABLE OF CONTENTS / INDEX", ""]
        lines.append(f"Paragraphs: {len(data.get('paragraphs') or {})}")
        lines.append(f"Grounds: {len(data.get('grounds') or [])}")
        lines.append(f"Annexures: {len(data.get('annexures') or [])}")
        lines.append(f"Authorities: {len(data.get('authorities') or [])}")
        lines.append("")
        if data.get("toc"):
            lines.append("TOC")
            for entry in data["toc"]:
                lines.append(f"  {'  ' * max(0, int(entry.get('level', 1)) - 1)}"
                             f"{entry.get('title')}")
            lines.append("")
        if data.get("grounds"):
            lines.append("Grounds")
            for g in data["grounds"]:
                lines.append(f"  {g['label']}: {(g.get('text') or '')[:70]}")
            lines.append("")
        if data.get("annexures"):
            lines.append("Annexures")
            for a in data["annexures"]:
                lines.append(f"  {a['label']}: {a.get('title')}")
            lines.append("")
        if data.get("authorities"):
            lines.append("Authorities")
            for a in data["authorities"]:
                lines.append(
                    f"  {a.get('citation')} ({'cited' if a.get('cited') else 'not cited'})")
        self._index_view.setPlainText("\n".join(lines))

    def _refresh_status(self):
        reg = self.validation_report()
        refs = numbering.validate_references(self._doc)
        bits = []
        if refs["unresolved"]:
            bits.append(f"{len(refs['unresolved'])} unresolved reference(s)")
        ax = reg["annexures"]
        for key, label in (("unused", "unused annexure(s)"),
                           ("missing", "annexure(s) missing document"),
                           ("duplicate", "duplicate annexure(s)")):
            if ax[key]:
                bits.append(f"{len(ax[key])} {label}")
        auth = reg["authorities"]
        if auth["invalid_format"]:
            bits.append(f"{len(auth['invalid_format'])} invalid citation format(s)")
        if auth["not_cited"]:
            bits.append(f"{len(auth['not_cited'])} uncited authorit(ies)")
        if auth["missing_from_library"]:
            bits.append(
                f"{len(auth['missing_from_library'])} citation(s) not in library")
        self._status_lbl.setText(
            "Issues: " + "; ".join(bits) if bits
            else "No registry or reference issues found.")
        self._status_lbl.setStyleSheet(
            f"color:{_t().warning if bits else _t().success}; font-size:10px;")

    def _refresh_buttons(self):
        pass

    # -- programmatic API -------------------------------------------------

    def annexures(self):
        return numbering.list_annexures(self._doc)

    def add_annexure(self, title: str, prefix: str = "A",
                     source_document_id: str = "", notes: str = "") -> str:
        self._doc, aid = numbering.add_annexure(
            self._doc, title, prefix=prefix,
            source_document_id=source_document_id, notes=notes)
        self._doc = numbering.sync_annexure_section(self._doc)
        self._refresh_all()
        return aid

    def update_annexure(self, annexure_id: str, **fields) -> bool:
        try:
            self._doc = numbering.update_annexure(
                self._doc, annexure_id, **fields)
        except KeyError:
            return False
        self._doc = numbering.sync_annexure_section(self._doc)
        self._refresh_all()
        return True

    def remove_annexure(self, annexure_id: str) -> bool:
        try:
            self._doc = numbering.delete_annexure(self._doc, annexure_id)
        except KeyError:
            return False
        self._doc = numbering.sync_annexure_section(self._doc)
        self._refresh_all()
        return True

    def move_annexure(self, annexure_id: str, delta: int) -> bool:
        try:
            self._doc = numbering.move_annexure(self._doc, annexure_id, delta)
        except KeyError:
            return False
        self._doc = numbering.sync_annexure_section(self._doc)
        self._refresh_all()
        return True

    def grounds(self):
        return numbering.list_grounds(self._doc)

    def add_ground(self, text: str, title: str = "") -> str:
        self._doc, gid = numbering.add_ground(self._doc, text, title=title)
        self._refresh_all()
        return gid

    def update_ground(self, ground_id: str, text: str | None = None,
                      title: str | None = None) -> bool:
        try:
            self._doc = numbering.update_ground(
                self._doc, ground_id, text=text, title=title)
        except KeyError:
            return False
        self._refresh_all()
        return True

    def remove_ground(self, ground_id: str) -> bool:
        try:
            self._doc = numbering.delete_ground(self._doc, ground_id)
        except KeyError:
            return False
        self._refresh_all()
        return True

    def move_ground(self, ground_id: str, delta: int) -> bool:
        try:
            self._doc = numbering.move_ground(self._doc, ground_id, delta)
        except KeyError:
            return False
        self._refresh_all()
        return True

    def authorities(self):
        return numbering.list_authorities(self._doc)

    def add_authority(self, citation: str, title: str = "", forum: str = "",
                      year: int | None = None) -> str:
        self._doc, aid = numbering.add_authority(
            self._doc, citation, title=title, forum=forum, year=year)
        self._refresh_all()
        return aid

    def update_authority(self, authority_id: str, **fields) -> bool:
        try:
            self._doc = numbering.update_authority(
                self._doc, authority_id, **fields)
        except KeyError:
            return False
        self._refresh_all()
        return True

    def remove_authority(self, authority_id: str) -> bool:
        try:
            self._doc = numbering.delete_authority(self._doc, authority_id)
        except KeyError:
            return False
        self._refresh_all()
        return True

    def insert_reference(self, kind: str, ref_id: str,
                         section_key: str | None = None) -> bool:
        self._doc = numbering.insert_reference(
            self._doc, kind, ref_id, section_key=section_key)
        self.insertRequested.emit(kind, ref_id)
        self._refresh_all()
        return True

    def index_data(self):
        return numbering.build_index(self._doc)

    def validation_report(self):
        return numbering.validate_registries(self._doc,
                                             self._source_documents)

    def paragraph_numbering(self) -> bool:
        return bool((self._doc.meta or {}).get("number_paragraphs"))

    def set_paragraph_numbering(self, enabled: bool):
        self._doc.meta["number_paragraphs"] = bool(enabled)
        if hasattr(self, "_para_number_cb") and \
                self._para_number_cb.isChecked() != bool(enabled):
            self._loading = True
            self._para_number_cb.setChecked(bool(enabled))
            self._loading = False

    def result_document(self) -> DraftDocument:
        return DraftDocument.from_dict(self._doc.to_dict())

    # -- UI button handlers ----------------------------------------------

    def _selected_id(self, widget):
        item = widget.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _add_annexure_clicked(self):
        title, ok = QInputDialog.getText(self, "Add annexure", "Title:")
        if ok and title.strip():
            prefix, ok2 = QInputDialog.getText(
                self, "Add annexure", "Prefix (A/P):", text="A")
            if ok2:
                self.add_annexure(title.strip(), prefix=prefix.strip() or "A")

    def _edit_annexure_clicked(self):
        aid = self._selected_id(self._annex_list)
        if not aid:
            return
        current = next((a for a in self.annexures() if a["id"] == aid), None)
        if not current:
            return
        title, ok = QInputDialog.getText(
            self, "Edit annexure", "Title:", text=current.get("title", ""))
        if ok:
            self.update_annexure(aid, title=title.strip())

    def _remove_annexure_clicked(self):
        aid = self._selected_id(self._annex_list)
        if aid:
            self.remove_annexure(aid)

    def _move_selected_annexure(self, delta: int):
        aid = self._selected_id(self._annex_list)
        if aid:
            self.move_annexure(aid, delta)

    def _add_ground_clicked(self):
        text, ok = QInputDialog.getMultiLineText(
            self, "Add ground", "Ground text:")
        if ok and text.strip():
            self.add_ground(text.strip())

    def _edit_ground_clicked(self):
        gid = self._selected_id(self._grounds_list)
        if not gid:
            return
        current = next((g for g in self.grounds() if g["id"] == gid), None)
        if not current:
            return
        text, ok = QInputDialog.getMultiLineText(
            self, "Edit ground", "Ground text:", text=current.get("text", ""))
        if ok:
            self.update_ground(gid, text=text.strip())

    def _remove_ground_clicked(self):
        gid = self._selected_id(self._grounds_list)
        if gid:
            self.remove_ground(gid)

    def _move_selected_ground(self, delta: int):
        gid = self._selected_id(self._grounds_list)
        if gid:
            self.move_ground(gid, delta)

    def _add_authority_clicked(self):
        citation, ok = QInputDialog.getText(
            self, "Add authority", "Citation (e.g. (2024) 1 SCC 1):")
        if ok and citation.strip():
            title, ok2 = QInputDialog.getText(
                self, "Add authority", "Title (optional):")
            if ok2:
                self.add_authority(citation.strip(), title=title.strip())

    def _edit_authority_clicked(self):
        aid = self._selected_id(self._auth_list)
        if not aid:
            return
        current = next((a for a in self.authorities() if a["id"] == aid), None)
        if not current:
            return
        citation, ok = QInputDialog.getText(
            self, "Edit authority", "Citation:",
            text=current.get("citation", ""))
        if ok:
            self.update_authority(aid, citation=citation.strip())

    def _remove_authority_clicked(self):
        aid = self._selected_id(self._auth_list)
        if aid:
            self.remove_authority(aid)

    def _insert_reference_clicked(self):
        entries = []
        for item in self.annexures():
            entries.append((f"annexure|{item['id']}|{item['label']} {item.get('title', '')}",
                            f"annexure:{item['id']}"))
        for item in self.grounds():
            entries.append((f"ground|{item['id']}|{item['label']}",
                            f"ground:{item['id']}"))
        for item in self.authorities():
            entries.append((f"authority|{item['id']}|{item.get('citation', '')}",
                            f"authority:{item['id']}"))
        labels = [label for label, _value in entries]
        if not labels:
            return
        choice, ok = QInputDialog.getItem(
            self, "Insert reference", "Reference:", labels, 0, False)
        if not ok:
            return
        value = dict(entries).get(choice)
        if value:
            kind, ref_id = value.split(":", 1)
            self.insert_reference(kind, ref_id)

    def repaint_theme(self, t=None):
        _apply_dialog_theme(self, t)
