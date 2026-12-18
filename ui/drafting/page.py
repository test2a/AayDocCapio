"""ui/drafting/page.py — F-131 Phase 0 Drafting workspace shell."""

from __future__ import annotations

import os
from datetime import datetime

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QAbstractItemView,
    QVBoxLayout,
    QWidget,
)

from core.drafting.document import new_document
from core.drafting.export.manifest import build_export_manifest, write_manifest
from core.drafting.export.pdf import PageOptions, render_draft_pdf
from core.drafting.store import DraftStore
from ui._theme import _t
from ui.drafting.editor import DraftEditor
from ui.drafting.viewer import DocumentViewer
from ui.helpers import _btn, _lbl


class DraftingPage(QWidget):
    """Phase 0 clickable shell for the Litigation > Drafting workspace."""

    def __init__(self, vault, assessees_provider=None, parent=None,
                 store_path: str | None = None):
        super().__init__(parent)
        self._vault = vault
        self._assessees_provider = assessees_provider or (lambda: [])
        self._cases = []
        self._case_by_uid = {}
        self._selected_case = None
        self._documents = []
        self._extra_paths = []
        self._drafts = []
        self._draft_id = None
        self._dirty = False
        self._store_obj = None
        self._store_path = store_path
        self._store_error = ""
        self._loading = False
        self._build()
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(700)
        self._autosave_timer.timeout.connect(self._autosave)

    # -- storage ---------------------------------------------------------

    def _data_dir(self) -> str:
        vault_file = getattr(self._vault, "vault_file", "") or ""
        if vault_file:
            return os.path.join(os.path.dirname(os.path.abspath(vault_file)),
                                "drafting")
        try:
            from config import _app_dir
            return os.path.join(_app_dir(), "drafting")
        except Exception:
            return os.path.join(os.getcwd(), "drafting")

    def _store(self) -> DraftStore | None:
        if self._store_obj is not None:
            return self._store_obj
        if self._store_error:
            return None
        root = self._download_root()
        data_dir = self._data_dir()
        db_path = self._store_path or os.path.join(data_dir, "drafting.db")
        try:
            os.makedirs(os.path.dirname(os.path.abspath(db_path)) or ".",
                        exist_ok=True)
            self._store_obj = DraftStore(db_path, base_dir=root or data_dir)
        except Exception as exc:
            self._store_error = str(exc)
            if hasattr(self, "_save_state"):
                self._set_save_state(f"Storage unavailable: {exc}", "error")
            return None
        return self._store_obj

    def _download_root(self) -> str:
        try:
            return self._vault.get_setting("download_root_dir", "") or ""
        except Exception:
            return ""

    def _assessees(self):
        try:
            return self._assessees_provider() or []
        except Exception:
            return []

    # -- shell -----------------------------------------------------------

    def _build(self):
        t = _t()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 12, 24, 16)
        outer.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(_lbl("Drafting", 17, bold=True))
        self._case_combo = QComboBox()
        self._case_combo.setMinimumWidth(360)
        self._case_combo.setStyleSheet(self._combo_qss(t))
        self._case_combo.currentIndexChanged.connect(self._on_case_combo_changed)
        top.addWidget(self._case_combo, 1)
        self._new_btn = _btn("New Draft", "primary", height=30)
        self._new_btn.clicked.connect(self._new_draft)
        top.addWidget(self._new_btn)
        self._drafts_combo = QComboBox()
        self._drafts_combo.setMinimumWidth(170)
        self._drafts_combo.setStyleSheet(self._combo_qss(t))
        self._drafts_combo.currentIndexChanged.connect(self._on_draft_combo_changed)
        top.addWidget(self._drafts_combo)
        self._export_btn = _btn("Export PDF", "secondary", height=30)
        self._export_btn.clicked.connect(self._export_pdf_clicked)
        top.addWidget(self._export_btn)
        outer.addLayout(top)

        self._case_info = _lbl(
            "Choose a matter or case to start drafting.", 11,
            color=t.text_muted)
        self._case_info.setWordWrap(True)
        outer.addWidget(self._case_info)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # Left: document register + draft title.
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 6, 0)
        lv.setSpacing(6)
        lvh = QHBoxLayout()
        lvh.addWidget(_lbl("Documents", 12, bold=True))
        lvh.addStretch(1)
        self._add_docs_btn = _btn("Add Files…", "outline", height=26,
                                  min_width=70)
        self._add_docs_btn.clicked.connect(self._add_files_dialog)
        lvh.addWidget(self._add_docs_btn)
        self._refresh_docs_btn = _btn("Refresh", "outline", height=26,
                                      min_width=62)
        self._refresh_docs_btn.clicked.connect(self.reload_documents)
        lvh.addWidget(self._refresh_docs_btn)
        lv.addLayout(lvh)
        self._docs_table = QTableWidget(0, 3)
        self._docs_table.setHorizontalHeaderLabels(["Type", "Document", "Status"])
        self._docs_table.verticalHeader().setVisible(False)
        self._docs_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self._docs_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self._docs_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self._docs_table.setStyleSheet(self._table_qss(t))
        self._docs_table.horizontalHeader().setStretchLastSection(True)
        self._docs_table.itemSelectionChanged.connect(self._on_document_selected)
        lv.addWidget(self._docs_table, 1)
        self._docs_empty = _lbl(
            "Documents from the case folder, or files you add, appear here.",
            10, color=t.text_muted)
        self._docs_empty.setWordWrap(True)
        lv.addWidget(self._docs_empty)
        splitter.addWidget(left)

        # Centre: draft title + editor.
        center = QWidget()
        cv = QVBoxLayout(center)
        cv.setContentsMargins(6, 0, 6, 0)
        cv.setSpacing(6)
        title_row = QHBoxLayout()
        title_row.addWidget(_lbl("Draft title", 11, color=t.text_muted))
        self._title_edit = QLineEdit("Untitled draft")
        self._title_edit.setStyleSheet(self._input_qss(t))
        self._title_edit.textEdited.connect(self._on_title_edited)
        title_row.addWidget(self._title_edit, 1)
        cv.addLayout(title_row)
        self._editor = DraftEditor()
        self._editor.contentEdited.connect(self._on_editor_edited)
        self._editor.saveRequested.connect(lambda: self._save(create_snapshot=True))
        cv.addWidget(self._editor, 1)
        splitter.addWidget(center)

        # Right: preview + AI placeholder.
        right = QTabWidget()
        right.setStyleSheet(self._tabs_qss(t))
        self._viewer = DocumentViewer()
        right.addTab(self._viewer, "Preview")
        ai = QWidget()
        al = QVBoxLayout(ai)
        al.setContentsMargins(12, 12, 12, 12)
        al.setSpacing(8)
        self._ai_badge = _lbl("Local only · Phase 4", 10, bold=True,
                              color=t.text_muted)
        al.addWidget(self._ai_badge)
        ai_text = _lbl(
            "The grounded AI assistant arrives in Phase 4. In Phase 0 this "
            "panel is a placeholder: answers will cite selected documents only.",
            11, color=t.text_muted)
        ai_text.setWordWrap(True)
        al.addWidget(ai_text)
        self._ai_input = QLineEdit()
        self._ai_input.setPlaceholderText("Ask about the selected documents…")
        self._ai_input.setEnabled(False)
        self._ai_input.setStyleSheet(self._input_qss(t))
        al.addWidget(self._ai_input)
        al.addStretch(1)
        right.addTab(ai, "Assistant")
        splitter.addWidget(right)

        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 4)
        splitter.setStretchFactor(2, 3)
        splitter.setSizes([260, 560, 360])
        outer.addWidget(splitter, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self._save_state = _lbl("Ready", 10, bold=True, color=t.text_muted)
        footer.addWidget(self._save_state)
        footer.addStretch(1)
        self._storage_note = _lbl(
            "Drafts, snapshots and indexes stay on this machine.",
            10, color=t.text_muted)
        footer.addWidget(self._storage_note)
        outer.addLayout(footer)
        self._sync_controls()

    @staticmethod
    def _combo_qss(t):
        return (
            f"QComboBox{{background:{t.bg_input};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:6px;padding:4px 8px;"
            "font-size:12px;}}"
            f"QComboBox:focus{{border-color:{t.border_focus};}}"
            f"QComboBox QAbstractItemView{{background:{t.bg_panel};"
            f"color:{t.text_primary};selection-background-color:{t.bg_table_alt};}}"
        )

    @staticmethod
    def _input_qss(t):
        return (
            f"QLineEdit{{background:{t.bg_input};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:6px;padding:5px 9px;"
            "font-size:12px;}"
            f"QLineEdit:focus{{border-color:{t.border_focus};}}"
            f"QLineEdit:disabled{{background:{t.bg_table};color:{t.text_muted};}}"
        )

    @staticmethod
    def _table_qss(t):
        return (
            f"QTableWidget{{background:{t.bg_panel};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:6px;gridline-color:{t.border};"
            "font-size:11px;}"
            f"QTableWidget::item:selected{{background:{t.accent_litigation};"
            f"color:{t.accent_text};}}"
            f"QHeaderView::section{{background:{t.bg_table_alt};"
            f"color:{t.text_muted};border:none;border-bottom:1px solid {t.border};"
            "padding:4px 6px;font-weight:bold;}"
        )

    @staticmethod
    def _tabs_qss(t):
        return (
            f"QTabWidget::pane{{border:1px solid {t.border};border-radius:6px;"
            f"background:{t.bg_panel};}}"
            f"QTabBar::tab{{background:transparent;color:{t.text_muted};"
            "padding:5px 12px;font-size:11px;font-weight:bold;border:none;}"
            f"QTabBar::tab:selected{{color:{t.accent_text};"
            f"border-bottom:2px solid {t.accent_text};}}"
        )

    # -- cases -----------------------------------------------------------

    def set_cases(self, cases):
        """Update the matter/case picker from the Litigation hub's cases."""
        self._loading = True
        try:
            self._cases = list(cases or [])
            self._case_by_uid = {c.uid: c for c in self._cases}
            current_uid = self._selected_case.uid if self._selected_case else None
            self._case_combo.clear()
            for case in self._cases:
                label = self._case_label(case)
                self._case_combo.addItem(label, case.uid)
            if not self._cases:
                self._selected_case = None
                self._case_info.setText("No cases available yet. Download "
                                        "e-Proceedings or add a matter first.")
                self._sync_controls()
                return
            index = 0
            if current_uid:
                found = self._case_combo.findData(current_uid)
                index = found if found >= 0 else 0
            self._case_combo.setCurrentIndex(index)
            self._selected_case = self._case_by_uid.get(
                self._case_combo.currentData())
            self._update_case_info()
        finally:
            self._loading = False
        self._sync_controls()

    @staticmethod
    def _case_label(case) -> str:
        client = getattr(case, "client_name", "") or getattr(case, "client_pan", "")
        title = getattr(case, "title", "") or return_safe(case, "native_id")
        module = getattr(case, "module_label", "") or getattr(case, "module", "").upper()
        ay = getattr(case, "assessment_year", "")
        bits = [client or "Client", title]
        meta = ", ".join(x for x in (module, ay) if x)
        if meta:
            bits[-1] += f" ({meta})"
        return " — ".join(bits)

    def _update_case_info(self):
        case = self._selected_case
        if case is None:
            self._case_info.setText("No case selected.")
            return
        client = getattr(case, "client_name", "") or getattr(case, "client_pan", "")
        pan = getattr(case, "client_pan", "")
        module = getattr(case, "module_label", "") or getattr(case, "module", "").upper()
        ay = getattr(case, "assessment_year", "") or "—"
        status = getattr(case, "status", "") or "—"
        uid = getattr(case, "uid", "")
        self._case_info.setText(
            f"{client} · PAN/ID {pan or '—'} · {module} · AY/Period {ay} · "
            f"Status {status} · Case ID {uid}")

    def _on_case_combo_changed(self, _index):
        if self._loading:
            return
        case = self._case_by_uid.get(self._case_combo.currentData())
        if case is None:
            return
        self._selected_case = case
        self._update_case_info()
        self._draft_id = None
        self._dirty = False
        self._editor.set_document(new_document(
            f"{getattr(case, 'title', 'Draft')} — Draft"))
        self._title_edit.setText(self._editor.document().title)
        self.reload_documents()
        self._refresh_drafts()
        self._set_save_state("Ready", "neutral")

    def current_case(self):
        return self._selected_case

    # -- lifecycle from Litigation tab ------------------------------------

    def on_shown(self):
        """Called when the Drafting tab becomes visible."""
        self._ensure_store()
        if self._selected_case is not None:
            if not self._documents:
                self.reload_documents()
            self._refresh_drafts()
        self._sync_controls()

    def _ensure_store(self):
        return self._store()

    # -- documents -------------------------------------------------------

    def reload_documents(self):
        case = self._selected_case
        self._documents = []
        if case is not None:
            try:
                from core.drafting.sources import (
                    collect_case_documents, collect_paths_documents)
                docs = collect_case_documents(
                    case, self._download_root(), self._assessees()) or []
                if self._extra_paths:
                    docs.extend(collect_paths_documents(
                        getattr(case, "uid", ""), self._extra_paths,
                        module=getattr(case, "module", "")))
            except Exception as exc:
                docs = []
                self._set_save_state(f"Document scan failed: {exc}", "error")
            self._documents = list(docs)
            # Cache records in the local store when available.
            store = self._store()
            if store is not None:
                for doc in self._documents:
                    try:
                        store.upsert_source_document(doc)
                    except Exception:
                        pass
        self._render_documents()

    def _render_documents(self):
        self._loading = True
        try:
            self._docs_table.setRowCount(len(self._documents))
            for row, doc in enumerate(self._documents):
                kind = str(doc.get("kind") or doc.get("doc_type") or "document")
                title = str(doc.get("title") or doc.get("filename")
                            or os.path.basename(str(doc.get("path") or "")))
                status = str(doc.get("status") or
                             ("Present" if doc.get("exists", True) else "Missing"))
                for col, value in enumerate((kind, title, status)):
                    item = QTableWidgetItem(value)
                    item.setToolTip(str(doc.get("path") or ""))
                    self._docs_table.setItem(row, col, item)
            if self._documents:
                self._docs_table.selectRow(0)
            self._docs_empty.setVisible(not self._documents)
            if self._documents:
                self._docs_table.resizeColumnsToContents()
                self._docs_table.horizontalHeader().setStretchLastSection(True)
        finally:
            self._loading = False
        if self._documents:
            self._show_document(0)

    def _on_document_selected(self):
        if self._loading:
            return
        rows = self._docs_table.selectionModel().selectedRows()
        if not rows:
            return
        self._show_document(rows[0].row())

    def _show_document(self, row: int):
        if row < 0 or row >= len(self._documents):
            return
        doc = self._documents[row]
        path = str(doc.get("path") or "")
        self._viewer.load_document(path)

    def select_document(self, index: int = 0):
        if 0 <= index < len(self._documents):
            self._docs_table.selectRow(index)
            self._show_document(index)

    def _add_files_dialog(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Add documents to draft",
            self._download_root() or "",
            "Documents (*.pdf *.png *.jpg *.jpeg *.txt);;All files (*.*)")
        if paths:
            self.add_files(paths)

    def add_files(self, paths):
        for path in paths or []:
            if path and path not in self._extra_paths:
                self._extra_paths.append(path)
        self.reload_documents()

    def documents(self):
        return list(self._documents)

    # -- drafts ----------------------------------------------------------

    def _refresh_drafts(self):
        store = self._store()
        self._drafts = []
        if store is not None and self._selected_case is not None:
            try:
                self._drafts = store.list_drafts(
                    getattr(self._selected_case, "uid", "")) or []
            except Exception:
                self._drafts = []
        self._loading = True
        try:
            self._drafts_combo.clear()
            self._drafts_combo.addItem("Select draft…", "")
            for draft in self._drafts:
                self._drafts_combo.addItem(
                    draft.get("title") or "Untitled", draft.get("id"))
            if self._draft_id:
                idx = self._drafts_combo.findData(self._draft_id)
                if idx >= 0:
                    self._drafts_combo.setCurrentIndex(idx)
            else:
                self._drafts_combo.setCurrentIndex(0)
        finally:
            self._loading = False

    def _on_draft_combo_changed(self, _index):
        if self._loading:
            return
        draft_id = self._drafts_combo.currentData()
        if draft_id and draft_id != self._draft_id:
            self.open_draft(draft_id)

    def new_draft(self, title: str | None = None):
        case = self._selected_case
        if case is None:
            self._set_save_state("Select a case first", "error")
            return None
        store = self._store()
        if store is None:
            return None
        title = (title or f"{getattr(case, 'title', 'Draft')} — Draft").strip()
        doc = new_document(title)
        try:
            draft = store.create_draft(
                getattr(case, "uid", ""), getattr(case, "module", ""), title, doc)
        except Exception as exc:
            self._set_save_state(f"Could not create draft: {exc}", "error")
            return None
        self._draft_id = draft["id"]
        self._dirty = False
        self._title_edit.setText(title)
        self._editor.set_title(title)
        self._editor.set_document(doc, title)
        self._refresh_drafts()
        self._set_save_state("Saved", "saved")
        self._sync_controls()
        return draft

    def _new_draft(self):
        self.new_draft()

    def open_draft(self, draft_id: str):
        store = self._store()
        if store is None:
            return False
        try:
            draft = store.get_draft(draft_id)
            doc = store.get_draft_document(draft_id)
        except Exception as exc:
            self._set_save_state(f"Could not open draft: {exc}", "error")
            return False
        if not draft or doc is None:
            self._set_save_state("Draft not found", "error")
            return False
        self._draft_id = draft_id
        self._dirty = False
        title = draft.get("title") or doc.title or "Untitled"
        self._title_edit.setText(title)
        self._editor.set_title(title)
        self._editor.set_document(doc, title)
        self._loading = True
        try:
            idx = self._drafts_combo.findData(draft_id)
            if idx >= 0:
                self._drafts_combo.setCurrentIndex(idx)
        finally:
            self._loading = False
        self._set_save_state("Saved", "saved")
        self._sync_controls()
        return True

    def current_draft_id(self):
        return self._draft_id

    def _on_title_edited(self, text: str):
        self._editor.set_title(text)
        self._mark_dirty()

    def _on_editor_edited(self):
        if self._selected_case is None:
            return
        if self._draft_id is None:
            # Start a draft on first typing, preserving what was typed.
            case = self._selected_case
            store = self._store()
            if store is None:
                return
            title = (self._title_edit.text().strip()
                     or f"{getattr(case, 'title', 'Draft')} — Draft")
            doc = self._editor.document()
            doc.title = title
            try:
                draft = store.create_draft(
                    getattr(case, "uid", ""), getattr(case, "module", ""),
                    title, doc)
            except Exception as exc:
                self._set_save_state(f"Could not create draft: {exc}", "error")
                return
            self._draft_id = draft["id"]
            self._editor.set_title(title)
            self._refresh_drafts()
            self._sync_controls()
        self._mark_dirty()

    def _mark_dirty(self):
        self._dirty = True
        self._set_save_state("Editing…", "dirty")
        self._autosave_timer.start()

    def _autosave(self):
        if self._dirty:
            self._save(create_snapshot=False)

    def flush_autosave(self):
        """Save immediately (used by tests and before closing)."""
        if self._dirty and self._draft_id:
            self._save(create_snapshot=False)
        self._autosave_timer.stop()

    def _save(self, create_snapshot: bool = False):
        if self._draft_id is None:
            return False
        store = self._store()
        if store is None:
            return False
        doc = self._editor.document()
        doc.title = self._title_edit.text().strip() or doc.title or "Untitled"
        try:
            store.save_draft_content(self._draft_id, doc,
                                     title=doc.title)
            if create_snapshot:
                store.add_snapshot(self._draft_id, label=doc.title, doc=doc)
            store.record_action(
                "draft.saved" if not create_snapshot else "draft.snapshot",
                case_uid=getattr(self._selected_case, "uid", "") or None,
                draft_id=self._draft_id)
        except Exception as exc:
            self._set_save_state(f"Save failed: {exc}", "error")
            return False
        self._dirty = False
        self._set_save_state(
            f"Autosaved {datetime.now().strftime('%H:%M:%S')}",
            "saved")
        # Keep the drafts combo title in sync.
        self._refresh_drafts()
        return True

    # -- export ----------------------------------------------------------

    def _export_options(self) -> PageOptions:
        case = self._selected_case
        header = ""
        if case is not None:
            client = getattr(case, "client_name", "") or getattr(case, "client_pan", "")
            ay = getattr(case, "assessment_year", "")
            header = " — ".join(x for x in (client, ay) if x)
        return PageOptions(
            title=self._title_edit.text().strip() or "Draft",
            header_text=header,
            footer_text="Draft",
            include_toc=True,
            page_numbers=True,
        )

    @staticmethod
    def _versioned_path(path: str) -> str:
        if not os.path.exists(path):
            return path
        base, ext = os.path.splitext(path)
        n = 2
        while os.path.exists(f"{base}-v{n}{ext}"):
            n += 1
        return f"{base}-v{n}{ext}"

    def export_pdf(self, output_path: str | None = None, **options):
        """Export the current draft. Returns the render result dict or None."""
        if output_path is None:
            return None
        self.flush_autosave()
        doc = self._editor.document()
        doc.title = self._title_edit.text().strip() or doc.title or "Draft"
        target = self._versioned_path(os.fspath(output_path))
        opts = self._export_options()
        if options:
            opts = PageOptions(**{**opts.__dict__, **options})
        result = render_draft_pdf(doc, target, options=opts)
        # Record an export manifest next to the PDF and an audit entry.
        manifest_path = target + ".manifest.json"
        try:
            manifest = build_export_manifest(
                [{"path": target, "label": os.path.basename(target),
                  "kind": "draft", "pages": result["page_count"],
                  "page_start": 1, "page_end": result["page_count"]}],
                name=doc.title)
            write_manifest(manifest_path, manifest)
            result["manifest_path"] = manifest_path
        except Exception:
            pass
        store = self._store()
        if store is not None:
            try:
                store.record_action(
                    "export.pdf",
                    case_uid=getattr(self._selected_case, "uid", "") or None,
                    draft_id=self._draft_id,
                    detail=os.path.basename(target))
            except Exception:
                pass
        self._set_save_state(
            f"Exported PDF · {result['page_count']} page(s)", "saved")
        return result

    def _export_pdf_clicked(self):
        default_name = (self._title_edit.text().strip() or "Draft") + ".pdf"
        start = self._download_root() or self._data_dir()
        path, _ = QFileDialog.getSaveFileName(
            self, "Export draft PDF", os.path.join(start, default_name),
            "PDF files (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        try:
            result = self.export_pdf(path)
        except Exception as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        if result:
            self._set_save_state(
                f"Exported {os.path.basename(result['path'])} · "
                f"{result['page_count']} page(s)", "saved")

    # -- state / theme ---------------------------------------------------

    def _set_save_state(self, text: str, kind: str = "neutral"):
        t = _t()
        colors = {
            "saved": t.success,
            "dirty": t.text_muted,
            "error": t.danger if hasattr(t, "danger") else t.text_primary,
            "neutral": t.text_muted,
        }
        self._save_state.setText(text)
        self._save_state.setStyleSheet(
            f"color:{colors.get(kind, t.text_muted)}; font-size:10px; "
            "font-weight:bold;")
        self._save_state.setProperty("state", kind)

    def save_state_text(self) -> str:
        return self._save_state.text()

    def _sync_controls(self):
        has_case = self._selected_case is not None
        self._new_btn.setEnabled(has_case)
        self._export_btn.setEnabled(has_case and self._draft_id is not None)
        self._drafts_combo.setEnabled(has_case)
        self._add_docs_btn.setEnabled(has_case)
        self._refresh_docs_btn.setEnabled(has_case)

    def repaint_theme(self, t=None):
        t = t or _t()
        self._case_combo.setStyleSheet(self._combo_qss(t))
        self._drafts_combo.setStyleSheet(self._combo_qss(t))
        self._title_edit.setStyleSheet(self._input_qss(t))
        self._docs_table.setStyleSheet(self._table_qss(t))
        self._ai_input.setStyleSheet(self._input_qss(t))
        self._editor.repaint_theme(t)
        self._viewer.repaint_theme(t)
        self._case_info.setStyleSheet(
            f"color:{t.text_muted}; font-size:11px;")
        self._docs_empty.setStyleSheet(
            f"color:{t.text_muted}; font-size:10px;")
        self._storage_note.setStyleSheet(
            f"color:{t.text_muted}; font-size:10px;")
        self._ai_badge.setStyleSheet(
            f"color:{t.text_muted}; font-size:10px; font-weight:bold;")

    def close_store(self):
        if self._store_obj is not None:
            try:
                self._store_obj.close()
            except Exception:
                pass
            self._store_obj = None


def return_safe(obj, attr, default=""):
    """Small helper used by label formatting when a field is missing."""
    return getattr(obj, attr, default) or default
