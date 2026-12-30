"""ui/drafting/page.py — F-131 Phase 1 Drafting workspace.

Litigation > Drafting:
* persistent case/matter context and multiple drafts per case,
* source-document register with metadata, source picker, checksum/missing/
  duplicate warnings, drag-and-drop additions and in-app preview,
* rich-text + Markdown editor over the structured document model,
* debounced autosave, dirty/recovery marker, snapshots, history restore and
  versioned basic PDF export with a manifest.
"""

from __future__ import annotations

import os
from datetime import datetime

from PyQt6.QtCore import QMimeData, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.drafting.document import Block, DraftDocument, Section, new_document, new_id
from core.drafting.export.manifest import build_export_manifest, write_manifest
from core.drafting.export.pdf import PageOptions, render_draft_pdf
from core.drafting.store import DraftStore
from ui._theme import _t
from ui.drafting.editor import DraftEditor
from ui.drafting.viewer import DocumentViewer
from ui.helpers import _apply_btn_style, _btn, _lbl
from ui.drafting.icons import draft_icon

_DOC_COLUMNS = ("Type", "Date", "Document", "Pages", "Size", "Status", "Use")
_COL_TYPE = 0
_COL_DATE = 1
_COL_DOC = 2
_COL_PAGES = 3
_COL_SIZE = 4
_COL_STATUS = 5
_COL_USE = 6


class _DocsTable(QTableWidget):
    """Documents table that accepts drag-and-drop of local files."""

    filesDropped = pyqtSignal(list)

    def __init__(self, rows: int, cols: int, parent=None):
        super().__init__(rows, cols, parent)
        self.setAcceptDrops(True)

    @staticmethod
    def _paths_from_mime(mime: QMimeData) -> list[str]:
        if not mime or not mime.hasUrls():
            return []
        paths = []
        for url in mime.urls():
            if url.isLocalFile():
                path = url.toLocalFile()
                if path:
                    paths.append(path)
        return paths

    def dragEnterEvent(self, event):  # noqa: N802 - Qt API
        if self._paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):  # noqa: N802 - Qt API
        if self._paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):  # noqa: N802 - Qt API
        paths = self._paths_from_mime(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.filesDropped.emit(paths)
        else:
            event.ignore()


def _human_size(size) -> str:
    try:
        value = float(size)
    except (TypeError, ValueError):
        return "—"
    if value < 0:
        return "—"
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return "—"


class DraftingPage(QWidget):
    """Phase 1 drafting workspace shell."""

    refreshRequested = pyqtSignal()

    def __init__(self, vault, assessees_provider=None, parent=None,
                 store_path: str | None = None):
        super().__init__(parent)
        self._vault = vault
        self._assessees_provider = assessees_provider or (lambda: [])
        self._cases = []
        self._case_by_uid = {}
        self._matter_names = {}
        self._selected_case = None
        self._documents = []
        self._doc_by_id = {}
        self._extra_paths = []
        self._doc_issue_list = []
        self._source_ids = set()
        self._sources_touched = False
        self._drafts = []
        self._draft_id = None
        self._dirty = False
        self._snapshots = []
        self._store_obj = None
        self._store_path = store_path
        self._store_error = ""
        self._loading = False
        self._last_export = None
        self._last_docx_export = None
        self._snapshot_interval_ms = 5 * 60 * 1000
        self._sections_loading = False
        self._validation_report = None
        self._profile_mgr = None
        self._ai_transport = None
        self._ai_session = None
        self._last_bundle = None
        self._last_diff = None
        self._shortcuts = []
        self._themed_labels = []
        self._icon_bindings = []
        self._saved_tooltips = {}
        self._build()
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(600)
        self._autosave_timer.timeout.connect(self._autosave)
        self._snapshot_timer = QTimer(self)
        self._snapshot_timer.setInterval(self._snapshot_interval_ms)
        self._snapshot_timer.timeout.connect(self._periodic_snapshot)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.flush_autosave)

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

    @staticmethod
    def _tone_color(t, tone: str):
        return {
            "primary": t.text_primary,
            "muted": t.text_muted,
            "success": t.success,
            "warning": t.warning,
            "error": t.error,
        }.get(tone, t.text_primary)

    def _label(self, text, size=12, bold=False, tone="primary"):
        label = _lbl(text, size, bold, color=self._tone_color(_t(), tone))
        self._themed_labels.append((label, size, bold, tone))
        return label

    def _build(self):
        t = _t()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 12, 24, 16)
        outer.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(self._label("Drafting", 17, True, "primary"))
        self._case_combo = QComboBox()
        self._case_combo.setMinimumWidth(360)
        self._case_combo.setStyleSheet(self._combo_qss(t))
        self._case_combo.currentIndexChanged.connect(self._on_case_combo_changed)
        top.addWidget(self._case_combo, 1)
        self._new_btn = _btn("New Draft", "primary", height=30)
        self._new_btn.clicked.connect(self._new_draft)
        top.addWidget(self._new_btn)
        self._drafts_combo = QComboBox()
        self._drafts_combo.setMinimumWidth(180)
        self._drafts_combo.setStyleSheet(self._combo_qss(t))
        self._drafts_combo.currentIndexChanged.connect(self._on_draft_combo_changed)
        top.addWidget(self._drafts_combo)
        self._duplicate_draft_btn = _btn("Duplicate", "outline", height=30,
                                         min_width=68)
        self._duplicate_draft_btn.setToolTip("Duplicate the current draft")
        self._duplicate_draft_btn.clicked.connect(self._duplicate_draft_clicked)
        top.addWidget(self._duplicate_draft_btn)
        self._delete_draft_btn = _btn("Delete", "outline", height=30,
                                      min_width=58)
        self._delete_draft_btn.setToolTip("Delete the current draft")
        self._delete_draft_btn.clicked.connect(self._delete_draft_clicked)
        top.addWidget(self._delete_draft_btn)
        self._export_btn = _btn("Export PDF", "secondary", height=30)
        self._export_btn.clicked.connect(self._export_pdf_clicked)
        top.addWidget(self._export_btn)
        self._export_docx_btn = _btn("Export DOCX", "secondary", height=30)
        self._export_docx_btn.setToolTip(
            "Export an editable Word (.docx) copy of the draft")
        self._export_docx_btn.clicked.connect(self._export_docx_clicked)
        top.addWidget(self._export_docx_btn)
        self._workspace_btn = _btn("Workspace…", "outline", height=30)
        self._workspace_btn.setToolTip(
            "Back up or restore the local drafting workspace database")
        self._workspace_btn.clicked.connect(self._workspace_clicked)
        top.addWidget(self._workspace_btn)
        outer.addLayout(top)

        tools = QHBoxLayout()
        tools.setSpacing(6)
        self._template_btn = _btn("Template…", "secondary", height=28)
        self._template_btn.setToolTip(
            "Create a draft from a built-in or custom forum template")
        self._template_btn.clicked.connect(self._template_gallery_clicked)
        tools.addWidget(self._template_btn)
        self._case_details_btn = _btn("Case Details…", "outline", height=28)
        self._case_details_btn.setToolTip(
            "Edit case details and merge fields for this draft")
        self._case_details_btn.clicked.connect(self._case_details_clicked)
        tools.addWidget(self._case_details_btn)
        self._standards_btn = _btn("Standards…", "outline", height=28)
        self._standards_btn.setToolTip(
            "Insert a standard prayer or ground into this draft")
        self._standards_btn.clicked.connect(self._standards_clicked)
        tools.addWidget(self._standards_btn)
        self._registry_btn = _btn("Registries…", "outline", height=28)
        self._registry_btn.setToolTip(
            "Manage annexures, grounds, authorities and view the index")
        self._registry_btn.clicked.connect(self._registry_clicked)
        tools.addWidget(self._registry_btn)
        self._cover_btn = _btn("Cover Page…", "outline", height=28)
        self._cover_btn.setToolTip(
            "Design the cover page for this draft")
        self._cover_btn.clicked.connect(self._cover_page_clicked)
        tools.addWidget(self._cover_btn)
        self._precedent_btn = _btn("Precedent…", "outline", height=28)
        self._precedent_btn.setToolTip(
            "User-owned grounds / prayers / submission library")
        self._precedent_btn.clicked.connect(self._precedent_clicked)
        tools.addWidget(self._precedent_btn)
        self._ai_actions_btn = _btn("AI Actions…", "outline", height=28)
        self._ai_actions_btn.setToolTip(
            "Grounded drafting actions: fill case details, synopsis, grounds, "
            "summaries, chronology, consistency")
        self._ai_actions_btn.clicked.connect(self._ai_actions_clicked)
        tools.addWidget(self._ai_actions_btn)
        self._bundle_btn = _btn("Build Bundle…", "secondary", height=28)
        self._bundle_btn.setToolTip(
            "Compile draft + annexures with index, TOA, chronology, bookmarks, "
            "pagination, volumes and optional Bates numbering")
        self._bundle_btn.clicked.connect(self._bundle_clicked)
        tools.addWidget(self._bundle_btn)
        self._review_btn = _btn("Review…", "outline", height=28)
        self._review_btn.setToolTip(
            "Comments, suggested changes, citation statuses and redaction")
        self._review_btn.clicked.connect(self._review_clicked)
        tools.addWidget(self._review_btn)
        self._compare_btn = _btn("Compare…", "outline", height=28)
        self._compare_btn.setToolTip(
            "Compare the current draft against its latest snapshot")
        self._compare_btn.clicked.connect(self._compare_clicked)
        tools.addWidget(self._compare_btn)
        tools.addStretch(1)
        outer.addLayout(tools)

        self._empty_state = QFrame()
        self._empty_state.setObjectName("draftingEmptyState")
        self._empty_state.setStyleSheet(self._empty_state_qss(t))
        el = QHBoxLayout(self._empty_state)
        el.setContentsMargins(12, 10, 12, 10)
        el.setSpacing(12)
        ev = QVBoxLayout()
        ev.setSpacing(2)
        self._empty_title = self._label(
            "No case loaded — drafting is disabled", 12, True, "warning")
        self._empty_body = self._label(
            "Drafting works on cases from the Litigation hub. Add a client "
            "and download their e-Proceedings (or add a tribunal case), then "
            "press Refresh cases. Each draft is linked to a case so client "
            "details, merge fields and source documents are applied "
            "automatically.", 10, False, "primary")
        self._empty_body.setWordWrap(True)
        ev.addWidget(self._empty_title)
        ev.addWidget(self._empty_body)
        el.addLayout(ev, 1)
        self._refresh_cases_btn = _btn(
            "Refresh cases", "primary", height=30, min_width=128)
        self._refresh_cases_btn.setToolTip(
            "Rescan the Litigation hub for cases")
        self._refresh_cases_btn.clicked.connect(self.refreshRequested.emit)
        el.addWidget(self._refresh_cases_btn, 0,
                     Qt.AlignmentFlag.AlignVCenter)
        self._empty_state.setVisible(False)
        outer.addWidget(self._empty_state)

        self._case_info = self._label(
            "Choose a matter or case to start drafting.", 11, False, "muted")
        self._case_info.setWordWrap(True)
        outer.addWidget(self._case_info)

        context_row = QHBoxLayout()
        context_row.setSpacing(10)
        self._template_info = self._label(
            "Blank draft (no template)", 10, False, "muted")
        context_row.addWidget(self._template_info)
        context_row.addStretch(1)
        self._checklist_label = self._label(
            "Checklist: ready", 10, False, "muted")
        self._checklist_label.setWordWrap(False)
        context_row.addWidget(self._checklist_label)
        outer.addLayout(context_row)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # Left: Documents + Sections tabs.
        left = QWidget()
        left_outer = QVBoxLayout(left)
        left_outer.setContentsMargins(0, 0, 6, 0)
        left_outer.setSpacing(0)
        self._left_tabs = QTabWidget()
        self._left_tabs.setStyleSheet(self._tabs_qss(t))
        docs_panel = QWidget()
        lv = QVBoxLayout(docs_panel)
        lv.setContentsMargins(8, 8, 8, 8)
        lv.setSpacing(6)
        lvh = QHBoxLayout()
        lvh.addWidget(self._label("Documents", 12, True, "primary"))
        lvh.addStretch(1)
        self._search_docs_btn = _btn("Search…", "outline", height=26,
                                     min_width=68)
        self._search_docs_btn.setToolTip(
            "Search all documents and drafts in this matter (Ctrl+Shift+F)")
        self._search_docs_btn.clicked.connect(self._search_docs_clicked)
        lvh.addWidget(self._search_docs_btn)
        self._add_docs_btn = _btn("Add Files…", "outline", height=26,
                                  min_width=70)
        self._add_docs_btn.clicked.connect(self._add_files_dialog)
        lvh.addWidget(self._add_docs_btn)
        self._refresh_docs_btn = _btn("Refresh", "outline", height=26,
                                      min_width=62)
        self._refresh_docs_btn.clicked.connect(self.reload_documents)
        lvh.addWidget(self._refresh_docs_btn)
        lv.addLayout(lvh)
        self._docs_table = _DocsTable(0, len(_DOC_COLUMNS))
        self._docs_table.setHorizontalHeaderLabels(list(_DOC_COLUMNS))
        self._docs_table.verticalHeader().setVisible(False)
        self._docs_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self._docs_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self._docs_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self._docs_table.setStyleSheet(self._table_qss(t))
        header = self._docs_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(_COL_DOC, QHeaderView.ResizeMode.Stretch)
        for col, width in ((_COL_TYPE, 54), (_COL_DATE, 76),
                           (_COL_PAGES, 46), (_COL_SIZE, 46),
                           (_COL_STATUS, 56), (_COL_USE, 34)):
            self._docs_table.setColumnWidth(col, width)
        self._docs_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._docs_table.setToolTip(
            "Drag and drop files here, or add them with Add Files. Tick Use "
            "to include a document in this draft's source set.")
        self._docs_table.itemSelectionChanged.connect(self._on_document_selected)
        self._docs_table.itemChanged.connect(self._on_doc_item_changed)
        self._docs_table.filesDropped.connect(self.handle_dropped_paths)
        lv.addWidget(self._docs_table, 1)
        self._doc_warnings = self._label("", 10, False, "warning")
        self._doc_warnings.setWordWrap(True)
        self._doc_warnings.setVisible(False)
        lv.addWidget(self._doc_warnings)
        self._docs_empty = self._label(
            "Documents from the case folder, related returns, reports and "
            "statements for this financial year, or files you add, appear "
            "here.", 10, False, "muted")
        self._docs_empty.setWordWrap(True)
        lv.addWidget(self._docs_empty)
        self._left_tabs.addTab(docs_panel, "Documents")

        sections_panel = QWidget()
        sv = QVBoxLayout(sections_panel)
        sv.setContentsMargins(8, 8, 8, 8)
        sv.setSpacing(6)
        sh = QHBoxLayout()
        sh.addWidget(self._label("Sections", 12, True, "primary"))
        sh.addStretch(1)
        self._section_up_btn = _btn("Up", "outline", height=24, min_width=58)
        self._section_up_btn.clicked.connect(lambda: self._move_selected_section(-1))
        sh.addWidget(self._section_up_btn)
        self._section_down_btn = _btn("Down", "outline", height=24, min_width=68)
        self._section_down_btn.clicked.connect(lambda: self._move_selected_section(1))
        sh.addWidget(self._section_down_btn)
        self._section_add_btn = _btn("Add", "outline", height=24, min_width=58)
        self._section_add_btn.clicked.connect(self._add_section_clicked)
        sh.addWidget(self._section_add_btn)
        self._section_remove_btn = _btn("Remove", "outline", height=24,
                                        min_width=80)
        self._section_remove_btn.setToolTip("Remove selected section")
        self._section_remove_btn.clicked.connect(self._remove_section_clicked)
        sh.addWidget(self._section_remove_btn)
        sv.addLayout(sh)
        self._sections_list = QListWidget()
        self._sections_list.setStyleSheet(self._list_qss(t))
        self._sections_list.itemChanged.connect(self._on_section_item_changed)
        self._sections_list.currentRowChanged.connect(
            lambda _r: self._update_section_buttons())
        sv.addWidget(self._sections_list, 1)
        sec_hint = self._label(
            "Tick a section to include it in the export; reorder with Up/Down.",
            10, False, "muted")
        sec_hint.setWordWrap(True)
        sv.addWidget(sec_hint)
        self._left_tabs.addTab(sections_panel, "Sections")
        left_outer.addWidget(self._left_tabs)
        splitter.addWidget(left)

        # Centre: draft title + editor.
        center = QWidget()
        cv = QVBoxLayout(center)
        cv.setContentsMargins(6, 0, 6, 0)
        cv.setSpacing(6)
        title_row = QHBoxLayout()
        title_row.addWidget(self._label("Draft title", 11, False, "muted"))
        self._title_edit = QLineEdit("Untitled draft")
        self._title_edit.setStyleSheet(self._input_qss(t))
        self._title_edit.textEdited.connect(self._on_title_edited)
        title_row.addWidget(self._title_edit, 1)
        cv.addLayout(title_row)
        self._editor = DraftEditor()
        self._editor.contentEdited.connect(self._on_editor_edited)
        self._editor.saveRequested.connect(
            lambda: self._save(create_snapshot=True))
        cv.addWidget(self._editor, 1)
        splitter.addWidget(center)

        # Right: preview + history + AI placeholder.
        right = QTabWidget()
        right.setStyleSheet(self._tabs_qss(t))
        self._right_tabs = right
        self._viewer = DocumentViewer()
        self._viewer.documentLoaded.connect(self._on_document_loaded)
        right.addTab(self._viewer, "Preview")

        history = QWidget()
        hl = QVBoxLayout(history)
        hl.setContentsMargins(10, 10, 10, 10)
        hl.setSpacing(6)
        hl.addWidget(self._label("Snapshots", 11, True, "primary"))
        self._history_list = QListWidget()
        self._history_list.setStyleSheet(self._list_qss(t))
        self._history_list.setToolTip(
            "Snapshots are saved versions of this draft. Restore creates a "
            "safety snapshot before replacing the editor content.")
        hl.addWidget(self._history_list, 1)
        hbtns = QHBoxLayout()
        self._snapshot_now_btn = _btn("Save Snapshot", "secondary", height=28)
        self._snapshot_now_btn.clicked.connect(
            lambda: self.take_snapshot(reason="manual"))
        hbtns.addWidget(self._snapshot_now_btn)
        self._restore_btn = _btn("Restore", "outline", height=28)
        self._restore_btn.clicked.connect(self._restore_selected_snapshot)
        hbtns.addWidget(self._restore_btn)
        hl.addLayout(hbtns)
        right.addTab(history, "History")

        from ui.drafting.ai_chat import AssistantPanel
        self._assistant = AssistantPanel(
            self._profile_manager(), self.ask_assistant,
            context_provider=self._assistant_context,
            consent_handler=self._prompt_cloud_consent,
            settings_opener=self._open_ai_settings,
            audit_opener=self._open_ai_audit,
            parent=self)
        self._assistant.openSourceRequested.connect(
            self._open_assistant_source)
        right.addTab(self._assistant, "Assistant")
        self._ai_badge = self._assistant._offline_badge
        self._ai_input = self._assistant._input_edit
        splitter.addWidget(right)

        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 4)
        splitter.setStretchFactor(2, 3)
        splitter.setSizes([420, 560, 400])
        outer.addWidget(splitter, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self._save_state = self._label("Ready", 10, True, "muted")
        footer.addWidget(self._save_state)
        footer.addStretch(1)
        self._storage_note = self._label(
            "Drafts, snapshots and indexes stay on this machine.",
            10, False, "muted")
        footer.addWidget(self._storage_note)
        outer.addLayout(footer)
        self._sync_controls()
        self._setup_button_icons()
        self._apply_button_icons(_t())
        self._setup_accessibility()
        self._setup_shortcuts()

    def _setup_button_icons(self):
        bindings = [
            (self._new_btn, "new", "primary"),
            (self._duplicate_draft_btn, "duplicate", "outline"),
            (self._delete_draft_btn, "delete", "outline"),
            (self._export_btn, "export", "secondary"),
            (self._export_docx_btn, "export", "secondary"),
            (self._workspace_btn, "save", "outline"),
            (self._template_btn, "template", "secondary"),
            (self._case_details_btn, "case_details", "outline"),
            (self._standards_btn, "standards", "outline"),
            (self._registry_btn, "registries", "outline"),
            (self._cover_btn, "cover", "outline"),
            (self._precedent_btn, "precedent", "outline"),
            (self._ai_actions_btn, "ai", "outline"),
            (self._bundle_btn, "bundle", "secondary"),
            (self._review_btn, "review", "outline"),
            (self._compare_btn, "compare", "outline"),
            (self._search_docs_btn, "search", "outline"),
            (self._add_docs_btn, "add_files", "outline"),
            (self._refresh_docs_btn, "refresh", "outline"),
            (self._section_up_btn, "up", "outline"),
            (self._section_down_btn, "down", "outline"),
            (self._section_add_btn, "add", "outline"),
            (self._section_remove_btn, "remove", "outline"),
            (self._snapshot_now_btn, "snapshot", "secondary"),
            (self._restore_btn, "restore", "outline"),
            (self._refresh_cases_btn, "refresh", "primary"),
        ]
        extra = [
            (getattr(getattr(self, "_editor", None), "_save_btn", None),
             "save", "primary"),
            (getattr(getattr(self, "_editor", None), "_rich_btn", None),
             "rich", "outline"),
            (getattr(getattr(self, "_editor", None), "_md_btn", None),
             "markdown", "outline"),
            (getattr(getattr(self, "_assistant", None), "_settings_btn", None),
             "settings", "outline"),
            (getattr(getattr(self, "_assistant", None), "_audit_btn", None),
             "audit", "outline"),
            (getattr(getattr(self, "_assistant", None), "_ask_btn", None),
             "ai", "primary"),
        ]
        for button, name, style in bindings + extra:
            if button is not None:
                self._icon_bindings.append((button, name, style))

    def _apply_button_icons(self, t):
        for button, name, style in self._icon_bindings:
            color = (t.accent_text if style in
                     ("primary", "secondary", "success", "danger",
                      "edit", "delete") else t.text_primary)
            button.setIcon(draft_icon(name, color, 40, t.text_disabled))
            button.setIconSize(QSize(18, 18))

    @staticmethod
    def _combo_qss(t):
        return (
            f"QComboBox{{background:{t.bg_input};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:6px;padding:4px 8px;"
            f"font-size:12px;}}"
            f"QComboBox:focus{{border-color:{t.border_focus};}}"
            f"QComboBox QAbstractItemView{{background:{t.bg_panel};"
            f"color:{t.text_primary};selection-background-color:{t.bg_table_alt};}}"
        )

    @staticmethod
    def _input_qss(t):
        return (
            f"QLineEdit{{background:{t.bg_input};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:6px;padding:5px 9px;"
            f"font-size:12px;}}"
            f"QLineEdit:focus{{border-color:{t.border_focus};}}"
            f"QLineEdit:disabled{{background:{t.bg_table};color:{t.text_muted};}}"
        )

    @staticmethod
    def _empty_state_qss(t, kind: str = "warning"):
        if kind == "info":
            return (
                f"QFrame#draftingEmptyState{{background:{t.info_bg};"
                f"border:1px solid {t.info};border-radius:8px;}}"
            )
        return (
            f"QFrame#draftingEmptyState{{background:{t.warning_bg};"
            f"border:1px solid {t.warning};border-radius:8px;}}"
        )

    @staticmethod
    def _table_qss(t):
        return (
            f"QTableWidget{{background:{t.bg_panel};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:6px;"
            f"gridline-color:{t.border};font-size:11px;}}"
            f"QTableWidget::item:selected{{background:{t.accent_light};"
            f"color:{t.text_primary};}}"
            f"QHeaderView::section{{background:{t.bg_table_alt};"
            f"color:{t.text_muted};border:none;"
            f"border-bottom:1px solid {t.border};padding:4px 6px;"
            f"font-weight:bold;}}"
        )

    @staticmethod
    def _tabs_qss(t):
        return (
            f"QTabWidget::pane{{border:1px solid {t.border};border-radius:6px;"
            f"background:{t.bg_panel};}}"
            f"QTabBar::tab{{background:transparent;color:{t.text_muted};"
            f"padding:5px 12px;font-size:11px;font-weight:bold;border:none;}}"
            f"QTabBar::tab:selected{{color:{t.text_primary};"
            f"border-bottom:2px solid {t.accent_litigation};}}"
        )

    @staticmethod
    def _list_qss(t):
        return (
            f"QListWidget{{background:{t.bg_panel};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:6px;font-size:11px;}}"
            f"QListWidget::item:selected{{background:{t.accent_light};"
            f"color:{t.text_primary};}}"
        )

    # -- cases -----------------------------------------------------------

    def set_cases(self, cases, matters=None):
        """Update the matter/case picker from the Litigation hub's cases."""
        self._matter_names = dict(matters or {})
        self._loading = True
        try:
            self._cases = list(cases or [])
            self._case_by_uid = {c.uid: c for c in self._cases}
            current_uid = self._selected_case.uid if self._selected_case else None
            self._case_combo.clear()
            for case in self._cases:
                self._case_combo.addItem(self._case_label(case), case.uid)
            if not self._cases:
                self._selected_case = None
                self._case_info.setText(
                    "No cases available yet. Download e-Proceedings or add a "
                    "matter first.")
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

    def _case_label(self, case) -> str:
        client = getattr(case, "client_name", "") or getattr(case, "client_pan", "")
        title = getattr(case, "title", "") or getattr(case, "native_id", "")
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
        matter_id = getattr(case, "matter_id", "") or ""
        matter = self._matter_names.get(matter_id) or matter_id or "—"
        self._case_info.setText(
            f"Client: {client} · PAN/ID: {pan or '—'} · Module: {module} · "
            f"AY/Period: {ay} · Status: {status} · Matter: {matter} · "
            f"Case ID: {uid}")

    def _on_case_combo_changed(self, _index):
        if self._loading:
            return
        case = self._case_by_uid.get(self._case_combo.currentData())
        if case is None:
            return
        self.flush_autosave()
        self._selected_case = case
        self._update_case_info()
        self._draft_id = None
        self._dirty = False
        self._source_ids = set()
        self._sources_touched = False
        self._extra_paths = []
        self._viewer.clear("No document selected")
        if hasattr(self, "_assistant"):
            self._assistant.clear_chat()
        self._editor.set_document(new_document(
            f"{getattr(case, 'title', 'Draft')} — Draft"))
        title = self._editor.document().title
        self._title_edit.setText(title)
        self.reload_documents()
        self._refresh_drafts()
        self._refresh_snapshots()
        self._render_sections()
        self._refresh_template_ui()
        self._set_save_state("Ready", "neutral")
        self._sync_controls()

    def current_case(self):
        return self._selected_case


    # -- templates, sections, case details and validation ----------------

    def _templates_mod(self):
        import core.drafting.templates as templates
        return templates

    def _template_library(self):
        templates = self._templates_mod()
        return templates.TemplateLibrary(self._store())

    def _selected_section_id(self):
        item = self._sections_list.currentItem() if hasattr(
            self, "_sections_list") else None
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _update_section_buttons(self):
        if not hasattr(self, "_section_up_btn"):
            return
        count = self._sections_list.count()
        row = self._sections_list.currentRow()
        has_draft = self._draft_id is not None
        self._section_up_btn.setEnabled(has_draft and row > 0)
        self._section_down_btn.setEnabled(has_draft and 0 <= row < count - 1)
        self._section_add_btn.setEnabled(has_draft or self._selected_case is not None)
        self._section_remove_btn.setEnabled(has_draft and count > 1 and row >= 0)

    def sections(self):
        """Return the current draft's sections in display order."""
        doc = self._editor.document()
        out = []
        for idx, section in enumerate(doc.sections):
            meta = section.meta or {}
            out.append({
                "index": idx,
                "id": section.id,
                "title": section.title,
                "key": meta.get("section_key") or "",
                "included": meta.get("included", True) is not False,
                "required": bool(meta.get("required")),
            })
        return out

    def _render_sections(self):
        if not hasattr(self, "_sections_list"):
            return
        self._sections_loading = True
        try:
            current_id = self._selected_section_id()
            self._sections_list.clear()
            doc = self._editor.document()
            selected_row = 0
            for idx, section in enumerate(doc.sections):
                meta = section.meta or {}
                title = section.title or meta.get("section_key") or "Untitled section"
                item = QListWidgetItem(title)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled |
                              Qt.ItemFlag.ItemIsSelectable |
                              Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(
                    Qt.CheckState.Checked
                    if meta.get("included", True) is not False
                    else Qt.CheckState.Unchecked)
                item.setData(Qt.ItemDataRole.UserRole, section.id)
                tip = [f"Key: {meta.get('section_key') or '—'}"]
                if meta.get("required"):
                    tip.append("Required section")
                if meta.get("included", True) is False:
                    tip.append("Excluded from export")
                item.setToolTip(" · ".join(tip))
                self._sections_list.addItem(item)
                if current_id and section.id == current_id:
                    selected_row = idx
            if self._sections_list.count():
                self._sections_list.setCurrentRow(selected_row)
        finally:
            self._sections_loading = False
        self._update_section_buttons()

    def _apply_section_change(self, doc, rerender: bool = True):
        title = self._title_edit.text().strip() or doc.title or "Untitled"
        self._sections_loading = True
        try:
            self._editor.set_document(doc, title)
        finally:
            self._sections_loading = False
        self._mark_dirty()
        if rerender:
            self._render_sections()
        self._update_validation_ui()

    def _on_section_item_changed(self, item):
        if self._sections_loading or self._loading or item is None:
            return
        section_id = item.data(Qt.ItemDataRole.UserRole)
        if not section_id:
            return
        included = item.checkState() == Qt.CheckState.Checked
        self.set_section_included(section_id, included, rerender=False)

    def set_section_included(self, section_id: str, included: bool,
                             rerender: bool = True) -> bool:
        if self._draft_id is None:
            return False
        doc = self._editor.document()
        section = next((s for s in doc.sections if s.id == section_id), None)
        if section is None:
            return False
        section.meta["included"] = bool(included)
        self._apply_section_change(doc, rerender=rerender)
        return True

    def reorder_sections(self, order_ids: list[str]) -> bool:
        if self._draft_id is None:
            return False
        doc = self._editor.document()
        by_id = {s.id: s for s in doc.sections}
        ordered = [by_id[sid] for sid in order_ids if sid in by_id]
        ordered.extend(s for s in doc.sections if s not in ordered)
        if [s.id for s in ordered] == [s.id for s in doc.sections]:
            return True
        doc.sections = ordered
        self._apply_section_change(doc)
        return True

    def move_section(self, section_id: str, delta: int) -> bool:
        if self._draft_id is None:
            return False
        doc = self._editor.document()
        ids = [s.id for s in doc.sections]
        if section_id not in ids:
            return False
        idx = ids.index(section_id)
        new_idx = max(0, min(len(ids) - 1, idx + int(delta)))
        if new_idx == idx:
            return False
        ids.pop(idx)
        ids.insert(new_idx, section_id)
        return self.reorder_sections(ids)

    def _move_selected_section(self, delta: int):
        sid = self._selected_section_id()
        if not sid:
            return
        self.move_section(sid, delta)

    def add_section(self, title: str = "New Section", *, required: bool = False,
                    included: bool = True) -> str | None:
        if self._draft_id is None:
            return None
        doc = self._editor.document()
        section = Section(
            title=(title or "New Section").strip(),
            meta={"section_key": f"custom_{datetime.now().strftime('%H%M%S%f')}",
                  "included": bool(included), "required": bool(required)},
        )
        doc.sections.append(section)
        self._apply_section_change(doc)
        for row in range(self._sections_list.count()):
            item = self._sections_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == section.id:
                self._sections_list.setCurrentRow(row)
                break
        return section.id

    def _add_section_clicked(self):
        if self._draft_id is None:
            return
        title, ok = QInputDialog.getText(self, "Add section", "Section title:",
                                         text="New Section")
        if ok and title.strip():
            self.add_section(title.strip())

    def remove_section(self, section_id: str) -> bool:
        if self._draft_id is None:
            return False
        doc = self._editor.document()
        if len(doc.sections) <= 1:
            return False
        remaining = [s for s in doc.sections if s.id != section_id]
        if len(remaining) == len(doc.sections):
            return False
        doc.sections = remaining
        self._apply_section_change(doc)
        return True

    def _remove_section_clicked(self):
        sid = self._selected_section_id()
        if sid:
            self.remove_section(sid)

    def rename_section(self, section_id: str, title: str) -> bool:
        if self._draft_id is None:
            return False
        doc = self._editor.document()
        section = next((s for s in doc.sections if s.id == section_id), None)
        if section is None:
            return False
        section.title = (title or "").strip() or section.title
        self._apply_section_change(doc)
        return True

    def case_detail_fields(self) -> list[dict]:
        doc = self._editor.document()
        fields = (doc.meta or {}).get("template_fields") or []
        if fields:
            out = []
            for fld in fields:
                out.append(fld.to_dict() if hasattr(fld, "to_dict") else dict(fld))
            return out
        templates = self._templates_mod()
        return [f.to_dict() for f in templates.DEFAULT_CASE_FIELDS]

    def case_details(self) -> dict:
        doc = self._editor.document()
        details = (doc.meta or {}).get("case_details") or {}
        return {
            "values": dict(details.get("values") or {}),
            "locked": list(details.get("locked") or []),
            "approved": list(details.get("approved") or []),
        }

    def set_case_details(self, values: dict, locked=None, approved=None,
                         apply: bool = True) -> bool:
        if self._draft_id is None:
            return False
        templates = self._templates_mod()
        doc = self._editor.document()
        fields = self.case_detail_fields()
        updated = templates.apply_case_details(
            doc, fields, values, locked=locked, approved=approved)
        if apply:
            self._sections_loading = True
            try:
                self._editor.set_document(
                    updated,
                    self._title_edit.text().strip() or updated.title or "Untitled")
            finally:
                self._sections_loading = False
            self._mark_dirty()
            self._render_sections()
            self._refresh_template_ui()
        return True

    def _case_details_clicked(self):
        if self._draft_id is None:
            self._set_save_state("Open a draft before editing case details",
                                 "error")
            return
        from ui.drafting.template_ui import CaseDetailsDialog
        details = self.case_details()
        dlg = CaseDetailsDialog(
            self.case_detail_fields(), details.get("values") or {},
            details.get("locked") or [], details.get("approved") or [], self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.set_case_details(dlg.values(), dlg.locked_keys(),
                                  dlg.approved_keys())
            self.flush_autosave()
            self._set_save_state("Case details applied", "saved")

    def validation_report(self) -> dict:
        report = self._combined_validation()
        self._validation_report = report
        self._update_validation_ui(report)
        return report

    def _update_validation_ui(self, report: dict | None = None):
        if not hasattr(self, "_checklist_label"):
            return
        if report is None:
            try:
                report = self._combined_validation()
            except Exception:
                report = {"ok": True, "missing_fields": [],
                          "unresolved_fields": [], "missing_sections": [],
                          "unresolved_references": [], "registry_issues": [],
                          "items": []}
        self._validation_report = report
        t = _t()
        problems = []
        for item in report.get("missing_fields") or []:
            problems.append(f"Missing required field: {item.get('label')}")
        for token in report.get("unresolved_fields") or []:
            problems.append(f"Unresolved merge field: {token}")
        for sec in report.get("missing_sections") or []:
            problems.append(f"Required section needs content: {sec.get('title')}")
        for ref in report.get("unresolved_references") or []:
            problems.append(f"Unresolved reference: {ref.get('token')}")
        warnings = list(report.get("registry_issues") or [])
        if report.get("ok"):
            if warnings:
                self._checklist_label.setText(
                    f"Checklist: ready · {len(warnings)} warning(s)")
                self._checklist_label.setStyleSheet(
                    f"color:{t.warning}; font-size:10px; font-weight:bold;")
                self._checklist_label.setToolTip("\n".join(warnings))
            else:
                self._checklist_label.setText("Checklist: ready")
                self._checklist_label.setStyleSheet(
                    f"color:{t.success}; font-size:10px; font-weight:bold;")
                self._checklist_label.setToolTip("All required fields are filled.")
            return
        all_lines = problems + warnings
        self._checklist_label.setText(
            f"Checklist: {len(problems)} item(s) need attention")
        self._checklist_label.setStyleSheet(
            f"color:{t.warning}; font-size:10px; font-weight:bold;")
        self._checklist_label.setToolTip("\n".join(all_lines))

    def _refresh_template_ui(self):
        if not hasattr(self, "_template_info"):
            return
        doc = self._editor.document()
        meta = doc.meta or {}
        tid = meta.get("template_id") or ""
        if tid:
            name = meta.get("template_name") or tid
            version = meta.get("template_version") or 1
            forum = meta.get("forum") or ""
            text = f"Template: {name} v{version}"
            if forum:
                text += f" · {forum}"
            self._template_info.setText(text)
            self._template_info.setToolTip(
                f"Template ID: {tid}\nUse Case Details… to edit merge fields.")
        else:
            self._template_info.setText("Blank draft (no template)")
            self._template_info.setToolTip("")
        self._update_validation_ui()

    def new_draft_from_template(self, template_id: str,
                                values: dict | None = None,
                                title: str | None = None,
                                extra_fields: dict | None = None):
        case = self._selected_case
        if case is None:
            self._set_save_state("Select a case first", "error")
            return None
        self.flush_autosave()
        store = self._store()
        if store is None:
            return None
        templates = self._templates_mod()
        library = templates.TemplateLibrary(store)
        try:
            template = library.get(template_id)
            if template is None:
                raise KeyError(f"Unknown template: {template_id}")
            merged = dict(extra_fields or {})
            merged.update(values or {})
            full_values = templates.case_field_values(case, merged)
            draft_title = title or (
                f"{getattr(case, 'title', 'Draft')} — {template.name}")
            doc = library.instantiate(template, case, full_values,
                                      title=draft_title)
            doc.meta["source_documents"] = [
                d.get("id") for d in self._documents
                if d.get("id") and d.get("exists", True)]
            draft = store.create_draft(
                getattr(case, "uid", ""), getattr(case, "module", ""),
                draft_title, doc)
            store.record_action(
                "draft.created_from_template",
                case_uid=getattr(case, "uid", ""),
                draft_id=draft["id"], detail=template.id)
        except Exception as exc:
            self._set_save_state(f"Could not create draft from template: {exc}",
                                 "error")
            return None
        self._draft_id = draft["id"]
        self._dirty = False
        self._sources_touched = False
        self._source_ids = set(doc.meta.get("source_documents") or [])
        self._title_edit.setText(draft_title)
        self._editor.set_title(draft_title)
        self._editor.set_document(doc, draft_title)
        self._refresh_documents_use_column()
        self._refresh_drafts()
        self._refresh_snapshots()
        self._render_sections()
        self._refresh_template_ui()
        self._snapshot_timer.start()
        self._set_save_state("Created from template", "saved")
        self._sync_controls()
        return draft

    def _template_gallery_clicked(self):
        if self._selected_case is None:
            self._set_save_state("Select a case first", "error")
            return
        from ui.drafting.template_ui import TemplateGalleryDialog
        dlg = TemplateGalleryDialog(self._template_library(),
                                    self._selected_case, self)
        dlg.templateChosen.connect(
            lambda template: self.new_draft_from_template(template.id))
        dlg.exec()

    def insert_standard_item(self, kind: str, item) -> bool:
        if self._draft_id is None:
            self._set_save_state("Open a draft first", "error")
            return False
        templates = self._templates_mod()
        if isinstance(item, dict):
            key = item.get("id") or item.get("title") or item.get("text") or ""
        else:
            key = str(item or "")
        try:
            doc = templates.insert_standard_item(
                self._editor.document(), key, kind=kind)
        except Exception as exc:
            self._set_save_state(f"Could not insert standard item: {exc}", "error")
            return False
        self._apply_section_change(doc)
        return True

    def _standards_clicked(self):
        if self._draft_id is None:
            self._set_save_state("Open a draft before inserting standards",
                                 "error")
            return
        from ui.drafting.template_ui import StandardLibraryDialog
        dlg = StandardLibraryDialog(parent=self)
        dlg.insertRequested.connect(self.insert_standard_item)
        dlg.exec()


    # -- Phase 3: registries, references, cover page, index ---------------

    def _numbering(self):
        import core.drafting.numbering as numbering
        return numbering

    def _cover_mod(self):
        import core.drafting.cover as cover
        return cover

    def _apply_edited_document(self, doc, message: str | None = None):
        title = ((getattr(doc, "title", "") or "").strip()
                 or self._title_edit.text().strip() or "Untitled")
        doc.title = title
        if self._title_edit.text() != title:
            self._title_edit.setText(title)
        self._sections_loading = True
        try:
            self._editor.set_document(doc, title)
        finally:
            self._sections_loading = False
        self._mark_dirty()
        self._render_sections()
        self._refresh_template_ui()
        if message:
            self._set_save_state(message, "dirty")

    # -- annexures -------------------------------------------------------

    def annexures(self):
        return self._numbering().list_annexures(self._editor.document())

    def add_annexure(self, title: str, prefix: str = "A",
                     source_document_id: str = "", notes: str = ""):
        if self._draft_id is None:
            return None
        numbering = self._numbering()
        doc, aid = numbering.add_annexure(
            self._editor.document(), title, prefix=prefix,
            source_document_id=source_document_id, notes=notes)
        doc = numbering.sync_annexure_section(doc)
        self._apply_edited_document(doc, "Annexure added")
        return aid

    def update_annexure(self, annexure_id: str, **fields) -> bool:
        if self._draft_id is None:
            return False
        numbering = self._numbering()
        try:
            doc = numbering.update_annexure(
                self._editor.document(), annexure_id, **fields)
        except KeyError:
            return False
        doc = numbering.sync_annexure_section(doc)
        self._apply_edited_document(doc, "Annexure updated")
        return True

    def remove_annexure(self, annexure_id: str) -> bool:
        if self._draft_id is None:
            return False
        numbering = self._numbering()
        try:
            doc = numbering.delete_annexure(self._editor.document(), annexure_id)
        except KeyError:
            return False
        doc = numbering.sync_annexure_section(doc)
        self._apply_edited_document(doc, "Annexure removed")
        return True

    def move_annexure(self, annexure_id: str, delta: int) -> bool:
        if self._draft_id is None:
            return False
        numbering = self._numbering()
        try:
            doc = numbering.move_annexure(
                self._editor.document(), annexure_id, delta)
        except KeyError:
            return False
        doc = numbering.sync_annexure_section(doc)
        self._apply_edited_document(doc, "Annexures renumbered")
        return True

    def reorder_annexures(self, order_ids: list[str]) -> bool:
        if self._draft_id is None:
            return False
        numbering = self._numbering()
        doc = numbering.reorder_annexures(self._editor.document(), order_ids)
        doc = numbering.sync_annexure_section(doc)
        self._apply_edited_document(doc, "Annexures renumbered")
        return True

    # -- grounds ---------------------------------------------------------

    def grounds(self):
        return self._numbering().list_grounds(self._editor.document())

    def add_ground(self, text: str, title: str = ""):
        if self._draft_id is None:
            return None
        numbering = self._numbering()
        doc, gid = numbering.add_ground(
            self._editor.document(), text, title=title)
        self._apply_edited_document(doc, "Ground added")
        return gid

    def update_ground(self, ground_id: str, text: str | None = None,
                      title: str | None = None) -> bool:
        if self._draft_id is None:
            return False
        try:
            doc = self._numbering().update_ground(
                self._editor.document(), ground_id, text=text, title=title)
        except KeyError:
            return False
        self._apply_edited_document(doc, "Ground updated")
        return True

    def remove_ground(self, ground_id: str) -> bool:
        if self._draft_id is None:
            return False
        try:
            doc = self._numbering().delete_ground(
                self._editor.document(), ground_id)
        except KeyError:
            return False
        self._apply_edited_document(doc, "Ground removed")
        return True

    def move_ground(self, ground_id: str, delta: int) -> bool:
        if self._draft_id is None:
            return False
        try:
            doc = self._numbering().move_ground(
                self._editor.document(), ground_id, delta)
        except KeyError:
            return False
        self._apply_edited_document(doc, "Grounds renumbered")
        return True

    def reorder_grounds(self, order_ids: list[str]) -> bool:
        if self._draft_id is None:
            return False
        doc = self._numbering().reorder_grounds(
            self._editor.document(), order_ids)
        self._apply_edited_document(doc, "Grounds renumbered")
        return True

    # -- authorities -----------------------------------------------------

    def authorities(self):
        return self._numbering().list_authorities(self._editor.document())

    def add_authority(self, citation: str, title: str = "", forum: str = "",
                      year=None):
        if self._draft_id is None:
            return None
        doc, aid = self._numbering().add_authority(
            self._editor.document(), citation, title=title,
            forum=forum, year=year)
        self._apply_edited_document(doc, "Authority added")
        return aid

    def update_authority(self, authority_id: str, **fields) -> bool:
        if self._draft_id is None:
            return False
        try:
            doc = self._numbering().update_authority(
                self._editor.document(), authority_id, **fields)
        except KeyError:
            return False
        self._apply_edited_document(doc, "Authority updated")
        return True

    def remove_authority(self, authority_id: str) -> bool:
        if self._draft_id is None:
            return False
        try:
            doc = self._numbering().delete_authority(
                self._editor.document(), authority_id)
        except KeyError:
            return False
        self._apply_edited_document(doc, "Authority removed")
        return True

    # -- cross references -------------------------------------------------

    def insert_reference(self, kind: str, ref_id: str,
                         section_key: str | None = None) -> bool:
        if self._draft_id is None:
            return False
        doc = self._numbering().insert_reference(
            self._editor.document(), kind, ref_id, section_key=section_key)
        self._apply_edited_document(doc, "Reference inserted")
        return True

    def reference_report(self):
        return self._numbering().validate_references(self._editor.document())

    def registry_report(self):
        return self._numbering().validate_registries(
            self._editor.document(), self._documents)

    def index_data(self):
        return self._numbering().build_index(self._editor.document())

    def set_paragraph_numbering(self, enabled: bool) -> bool:
        if self._draft_id is None:
            return False
        doc = self._editor.document()
        doc.meta["number_paragraphs"] = bool(enabled)
        self._apply_edited_document(
            doc, "Paragraph numbering on" if enabled
            else "Paragraph numbering off")
        return True

    def paragraph_numbering_enabled(self) -> bool:
        return bool((self._editor.document().meta or {}).get(
            "number_paragraphs"))

    def _registry_clicked(self):
        if self._draft_id is None:
            self._set_save_state("Open a draft first", "error")
            return
        from ui.drafting.registry_ui import RegistryIndexDialog
        dlg = RegistryIndexDialog(self._editor.document(),
                                  self._documents, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._apply_edited_document(dlg.result_document(),
                                        "Registries updated")
            self.flush_autosave()
            self._set_save_state("Registries updated", "saved")

    # -- cover page -------------------------------------------------------

    def cover_info(self):
        return self._cover_mod().cover_page_info(self._editor.document())

    def set_cover_page(self, template: str = "default",
                       fields: dict | None = None,
                       included: bool = True) -> bool:
        if self._draft_id is None:
            return False
        doc = self._cover_mod().apply_cover_page(
            self._editor.document(), template, fields, included)
        self._apply_edited_document(doc, "Cover page updated")
        return True

    def _cover_page_clicked(self):
        if self._draft_id is None:
            self._set_save_state("Open a draft first", "error")
            return
        from ui.drafting.cover_ui import CoverPageDialog
        cover_mod = self._cover_mod()
        info = cover_mod.cover_page_info(self._editor.document())
        fields = dict(info.get("fields") or {})
        if not fields and self._selected_case is not None:
            fields = cover_mod.case_cover_values(self._selected_case)
        dlg = CoverPageDialog(fields, info.get("template") or "default",
                              info.get("included", True), self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.set_cover_page(dlg.template(), dlg.values(), dlg.included())
            self.flush_autosave()
            self._set_save_state("Cover page updated", "saved")

    def _combined_validation(self, doc=None):
        templates = self._templates_mod()
        if doc is None:
            doc = self._editor.document()
        report = templates.validate_draft(doc)
        report.setdefault("unresolved_references", [])
        report.setdefault("registry_issues", [])
        try:
            numbering = self._numbering()
            refs = numbering.validate_references(doc)
            report["unresolved_references"] = refs["unresolved"]
            if refs["unresolved"]:
                report["ok"] = False
            regs = numbering.validate_registries(doc, self._documents)
            report["registry_report"] = regs
            issues = []
            ax = regs["annexures"]
            for item in ax["unused"]:
                issues.append(f"Unused annexure: {item['label']} {item.get('title', '')}".strip())
            for item in ax["missing"]:
                issues.append(f"Annexure missing document: {item['label']} {item.get('title', '')}".strip())
            for item in ax["duplicate"]:
                issues.append(f"Duplicate annexure: {item['label']} {item.get('title', '')}".strip())
            auth = regs["authorities"]
            for item in auth["invalid_format"]:
                issues.append(f"Invalid citation format: {item.get('citation', '')}")
            for citation in auth["missing_from_library"]:
                issues.append(f"Citation not in library: {citation}")
            for item in auth["not_cited"]:
                issues.append(f"Authority not cited: {item.get('citation', '')}")
            report["registry_issues"] = issues
        except Exception:
            pass
        return report


    # -- Phase 4: grounded AI assistant, settings, consent, audit ---------

    def _profile_manager(self):
        from core.drafting.ai.settings import ProfileManager
        if self._profile_mgr is None:
            self._profile_mgr = ProfileManager(self._vault)
        return self._profile_mgr

    def profile_manager(self):
        return self._profile_manager()

    def assistant_panel(self):
        return self._assistant

    def _assistant_context(self) -> dict:
        case = self._selected_case
        return {
            "case_uid": getattr(case, "uid", "") if case is not None else "",
            "draft_id": self._draft_id,
            "selected_doc_ids": self.source_document_ids(),
            "documents": list(self._documents),
        }

    def ask_assistant(self, question: str, profile=None,
                      allow_cloud: bool = False, stream_callback=None,
                      transport=None, session=None):
        """Ask the grounded assistant synchronously.

        Returns a ``ChatAnswer``; remote providers require per-matter consent
        (or ``allow_cloud=True`` after the user accepted the consent dialog).
        """
        from core.drafting.ai.chat import (
            ChatAnswer, GroundedChatService, grant_matter_consent,
            has_matter_consent,
        )
        from core.drafting.ai.providers import is_local_profile
        question = str(question or "").strip()
        case = self._selected_case
        if case is None:
            return ChatAnswer(question=question, status="error",
                              answer_text="Select a case first.",
                              error="no_case")
        manager = self._profile_manager()
        if profile is None:
            profile = manager.task_profile("chat") or manager.active_profile()
        if profile is None:
            return ChatAnswer(question=question, status="error",
                              answer_text="No AI provider profile is configured.",
                              error="no_profile")
        if isinstance(profile, str):
            profile = manager.get(profile)
        if profile is None:
            return ChatAnswer(question=question, status="error",
                              answer_text="Unknown AI provider profile.",
                              error="unknown_profile")
        store = self._store()
        case_uid = getattr(case, "uid", "")
        consent = None
        if not is_local_profile(profile):
            if allow_cloud:
                grant_matter_consent(store, case_uid, profile,
                                     note="Consent granted in assistant")
            consent = has_matter_consent(store, case_uid, profile)
        service = GroundedChatService(
            profile_manager=manager, store=store, case_uid=case_uid,
            draft_id=self._draft_id, documents=list(self._documents),
            cache_dir=os.path.join(self._data_dir(), "cache"),
            session=session if session is not None else self._ai_session,
            transport=transport if transport is not None else self._ai_transport)
        return service.ask(
            question, profile=profile,
            selected_doc_ids=self.source_document_ids(),
            consent=consent, stream_callback=stream_callback)

    def grant_cloud_consent(self, profile=None, note: str = ""):
        from core.drafting.ai.chat import grant_matter_consent
        case = self._selected_case
        if case is None:
            return {}
        if profile is None:
            try:
                profile = self._profile_manager().task_profile("chat")
            except Exception:
                profile = None
        return grant_matter_consent(
            self._store(), getattr(case, "uid", ""), profile, note=note)

    def revoke_cloud_consent(self, profile=None):
        from core.drafting.ai.chat import revoke_matter_consent
        case = self._selected_case
        if case is None:
            return {}
        return revoke_matter_consent(
            self._store(), getattr(case, "uid", ""), profile)

    def has_cloud_consent(self, profile=None) -> bool:
        from core.drafting.ai.chat import has_matter_consent
        case = self._selected_case
        if case is None:
            return False
        if profile is None:
            try:
                profile = self._profile_manager().task_profile("chat")
            except Exception:
                profile = None
        return bool(has_matter_consent(
            self._store(), getattr(case, "uid", ""), profile))

    def _prompt_cloud_consent(self, profile) -> bool:
        if profile is None:
            return False
        from core.drafting.ai.providers import is_local_profile
        if is_local_profile(profile):
            return True
        from ui.drafting.ai_chat import CloudConsentDialog
        dlg = CloudConsentDialog(
            profile, len(self.source_document_ids()), self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.allowed:
            self.grant_cloud_consent(profile)
            return True
        return False

    def ai_audit_log(self, limit: int = 200):
        store = self._store()
        if store is None:
            return []
        case = self._selected_case
        case_uid = getattr(case, "uid", "") if case is not None else None
        try:
            rows = store.list_ai_audit(
                case_uid=case_uid, draft_id=self._draft_id, limit=limit)
        except Exception:
            try:
                rows = store.list_ai_audit(case_uid=case_uid, limit=limit)
            except Exception:
                rows = []
        return rows

    def _open_ai_settings(self):
        from ui.drafting.ai_settings_ui import ProviderSettingsDialog
        dlg = ProviderSettingsDialog(self._profile_manager(), self)
        dlg.exec()
        if hasattr(self, "_assistant"):
            self._assistant.refresh_profiles()
            self._assistant.refresh_context()
            self._assistant.repaint_theme(_t())

    def _open_ai_audit(self):
        from ui.drafting.ai_chat import AuditLogDialog
        store = self._store()
        if store is None:
            return
        case = self._selected_case
        dlg = AuditLogDialog(
            store, case_uid=getattr(case, "uid", "") if case is not None else None,
            draft_id=self._draft_id, parent=self)
        dlg.exec()

    def _open_assistant_source(self, citation: dict) -> bool:
        if not isinstance(citation, dict):
            return False
        doc_id = str(citation.get("doc_id") or "")
        doc = next((d for d in self._documents if d.get("id") == doc_id), None)
        if doc is None:
            return False
        path = str(doc.get("path") or "")
        if not path:
            return False
        page = int(citation.get("page") or 1)
        bbox = citation.get("bbox")
        self._viewer.load_document(path, page=page, highlight_bbox=bbox)
        self._right_tabs.setCurrentWidget(self._viewer)
        return True


    # -- Phase 5: AI drafting actions and precedent library ---------------

    def precedent_library(self):
        from core.drafting.precedent import PrecedentLibrary
        return PrecedentLibrary(self._store())

    def precedent_items(self, **kwargs):
        return self.precedent_library().list_items(**kwargs)

    def add_precedent_item(self, kind: str = "ground", title: str = "",
                           text: str = "", tags=None, approved: bool = False,
                           **fields):
        item = self.precedent_library().add(
            kind=kind, title=title, text=text, tags=tags,
            approved=approved, **fields)
        return item

    def insert_precedent(self, item_id: str,
                         section_key: str | None = None) -> bool:
        if self._draft_id is None:
            return False
        try:
            doc = self.precedent_library().insert_into_draft(
                self._editor.document(), item_id, section_key=section_key)
        except KeyError:
            return False
        self._apply_edited_document(doc, "Precedent inserted")
        return True

    def _precedent_clicked(self):
        if self._draft_id is None:
            self._set_save_state("Open a draft first", "error")
            return
        from ui.drafting.precedent_ui import PrecedentLibraryDialog
        dlg = PrecedentLibraryDialog(
            self.precedent_library(), self._editor.document(), self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.document_changed():
            self._apply_edited_document(dlg.result_document(),
                                        "Precedent updated")
            self.flush_autosave()
            self._set_save_state("Precedent inserted", "saved")

    def _actions_service(self, transport=None, session=None):
        from core.drafting.ai.actions import DraftingActionsService
        case = self._selected_case
        return DraftingActionsService(
            profile_manager=self._profile_manager(), store=self._store(),
            case_uid=getattr(case, "uid", "") if case is not None else "",
            draft_id=self._draft_id, documents=list(self._documents),
            cache_dir=os.path.join(self._data_dir(), "cache"),
            session=session if session is not None else self._ai_session,
            transport=transport if transport is not None else self._ai_transport)

    def _action_profile_consent(self, profile, allow_cloud: bool):
        from core.drafting.ai.chat import grant_matter_consent, has_matter_consent
        from core.drafting.ai.providers import is_local_profile
        manager = self._profile_manager()
        if profile is None:
            profile = manager.task_profile("chat") or manager.active_profile()
        if isinstance(profile, str):
            profile = manager.get(profile)
        if profile is None:
            return None, None
        if is_local_profile(profile):
            return profile, None
        store = self._store()
        case = self._selected_case
        case_uid = getattr(case, "uid", "") if case is not None else ""
        if allow_cloud:
            grant_matter_consent(store, case_uid, profile,
                                 note="Consent granted for AI drafting action")
        consent = has_matter_consent(store, case_uid, profile)
        return profile, consent

    def ai_fill_case_details(self, profile=None, allow_cloud: bool = False,
                             transport=None, session=None):
        resolved, consent = self._action_profile_consent(profile, allow_cloud)
        service = self._actions_service(transport=transport, session=session)
        return service.fill_case_details(
            self.case_detail_fields(), profile=resolved,
            selected_doc_ids=self.source_document_ids(),
            consent=consent, transport=transport, session=session)

    def apply_case_detail_proposals(self, proposals, approved_keys=None) -> bool:
        if self._draft_id is None:
            return False
        details = self.case_details()
        values = dict(details.get("values") or {})
        locked = set(details.get("locked") or [])
        approved = set(details.get("approved") or [])
        changed = 0
        for item in proposals or []:
            if not isinstance(item, dict):
                continue
            key = str(item.get("key") or "")
            if approved_keys is not None and key not in approved_keys:
                continue
            if not key or key in locked:
                continue
            value = str(item.get("value") or item.get("answer") or "").strip()
            if not value:
                continue
            values[key] = value
            approved.add(key)
            changed += 1
        if not changed:
            return False
        ok = self.set_case_details(values, locked=sorted(locked),
                                   approved=sorted(approved))
        if ok:
            self.flush_autosave()
        return ok

    def ai_write_synopsis(self, profile=None, allow_cloud: bool = False,
                          transport=None, session=None):
        resolved, consent = self._action_profile_consent(profile, allow_cloud)
        service = self._actions_service(transport=transport, session=session)
        return service.write_synopsis(
            self._editor.document(), profile=resolved, consent=consent,
            transport=transport, session=session)

    def apply_section_text(self, title: str, text: str,
                           section_key: str) -> bool:
        if self._draft_id is None:
            return False
        text = str(text or "").strip()
        if not text:
            return False
        doc = self._editor.document()
        target = None
        for section in doc.sections:
            if ((section.meta or {}).get("section_key") == section_key
                    or section.title.strip().lower() == str(title).lower()):
                target = section
                break
        block = Block.paragraph(text)
        if target is None:
            target = Section(title=title, blocks=[block],
                             meta={"section_key": section_key,
                                   "included": True})
            doc.sections.append(target)
        else:
            target.blocks = [block]
        self._apply_edited_document(doc, f"{title} applied")
        return True

    def apply_synopsis(self, text: str) -> bool:
        return self.apply_section_text("Synopsis", text, "synopsis")

    def ai_suggest_grounds(self, profile=None, allow_cloud: bool = False,
                           transport=None, session=None):
        resolved, consent = self._action_profile_consent(profile, allow_cloud)
        service = self._actions_service(transport=transport, session=session)
        items = self.precedent_items() if self._store() is not None else []
        return service.suggest_grounds(
            items, profile=resolved,
            selected_doc_ids=self.source_document_ids(), consent=consent,
            transport=transport, session=session)

    def accept_ground_suggestions(self, suggestions, add_to_library: bool = True,
                                  profile=None) -> int:
        if self._draft_id is None:
            return 0
        doc = self._editor.document()
        count = 0
        library = self.precedent_library() if add_to_library else None
        existing_texts = set()
        if library is not None:
            existing_texts = {
                " ".join(str(i.get("text") or "").split()).lower()
                for i in library.list_items()
            }
        for item in suggestions or []:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            title = str(item.get("title") or "Suggested ground").strip()
            doc, gid = self._numbering().add_ground(doc, text, title=title)
            count += 1
            if library is not None:
                norm = " ".join(text.split()).lower()
                existing_lib = item.get("library_item_id") or ""
                if norm not in existing_texts and not existing_lib:
                    library.add(
                        kind="ground", title=title, text=text,
                        tags=["ai_suggested"], source="ai_suggestion",
                        issue=str(item.get("reason") or "")[:200],
                        approved=False)
                    existing_texts.add(norm)
        if count:
            self._apply_edited_document(doc, "Ground suggestions applied")
            self.flush_autosave()
        return count

    def ai_summarise(self, profile=None, allow_cloud: bool = False,
                     transport=None, session=None):
        resolved, consent = self._action_profile_consent(profile, allow_cloud)
        service = self._actions_service(transport=transport, session=session)
        return service.summarise(
            profile=resolved, selected_doc_ids=self.source_document_ids(),
            consent=consent, transport=transport, session=session)

    def ai_extract_chronology(self, profile=None, allow_cloud: bool = False,
                              transport=None, session=None):
        resolved, consent = self._action_profile_consent(profile, allow_cloud)
        service = self._actions_service(transport=transport, session=session)
        return service.extract_chronology(
            profile=resolved, selected_doc_ids=self.source_document_ids(),
            consent=consent, transport=transport, session=session)

    def apply_chronology(self, events) -> bool:
        if self._draft_id is None:
            return False
        rows = [["Date", "Event", "Source"]]
        for event in events or []:
            if not isinstance(event, dict):
                continue
            date = str(event.get("date") or "").strip()
            desc = str(event.get("description") or "").strip()
            if not date and not desc:
                continue
            source = ""
            if event.get("doc_title") or event.get("doc_id"):
                source = (f"{event.get('doc_title') or event.get('doc_id')} · "
                          f"p.{event.get('page', '—')} · "
                          f"para {event.get('paragraph', '—')}")
            rows.append([date, desc, source])
        if len(rows) <= 1:
            return False
        doc = self._editor.document()
        target = None
        for section in doc.sections:
            if ((section.meta or {}).get("section_key") == "timeline"
                    or section.title.strip().lower().startswith("timeline")):
                target = section
                break
        table = Block.table(rows)
        if target is None:
            target = Section(title="Timeline / List of Dates", blocks=[table],
                             meta={"section_key": "timeline",
                                   "included": True})
            doc.sections.append(target)
        else:
            target.blocks = [table]
            target.meta["included"] = True
        self._apply_edited_document(doc, "Chronology applied")
        self.flush_autosave()
        return True

    def consistency_check(self) -> dict:
        from core.drafting.ai.actions import consistency_report
        from core.drafting.ai.chat import load_case_chunks
        case = self._selected_case
        if case is None:
            return {"ok": True, "issues": [], "ledger": {}, "checked": [],
                    "chunk_count": 0}
        chunks = load_case_chunks(
            self._store(), getattr(case, "uid", ""), self._documents,
            self.source_document_ids(),
            cache_dir=os.path.join(self._data_dir(), "cache"))
        return consistency_report(self._editor.document(), chunks,
                                  self._documents)

    def _ai_actions_clicked(self):
        if self._draft_id is None:
            self._set_save_state("Open a draft first", "error")
            return
        from ui.drafting.ai_actions_ui import AIActionsDialog
        dlg = AIActionsDialog(self, self)
        dlg.exec()
        self._sync_controls()


    # -- Phase 6: case bundle and advanced export ------------------------

    def build_bundle(self, output_path: str | None = None, options=None,
                     allow_unresolved: bool = False) -> dict:
        """Build the case bundle for the current draft and return metadata."""
        if self._draft_id is None:
            raise ValueError("Open a draft before building a bundle")
        from core.drafting.export.bundle_builder import (
            build_bundle as _build_bundle, coerce_options)
        opts = coerce_options(options)
        if allow_unresolved:
            opts.allow_unresolved = True
        result = _build_bundle(
            self._editor.document(), list(self._documents),
            output_path=output_path, options=opts,
            source_documents=list(self._documents))
        self._last_bundle = result
        store = self._store()
        if store is not None:
            try:
                store.record_action(
                    "export.bundle",
                    case_uid=getattr(self._selected_case, "uid", "") or None,
                    draft_id=self._draft_id,
                    detail=os.path.basename(
                        result.get("manifest_path") or
                        (result.get("files") or [""])[0]))
            except Exception:
                pass
        self._set_save_state(
            f"Bundle built · {result['page_count']} page(s) · "
            f"{len(result['volumes'])} volume(s)", "saved")
        return result

    def last_bundle(self):
        return dict(self._last_bundle) if self._last_bundle else None

    def _bundle_clicked(self):
        if self._draft_id is None:
            self._set_save_state("Open a draft before building a bundle",
                                 "error")
            return
        from ui.drafting.bundle_ui import BundleBuilderDialog
        dlg = BundleBuilderDialog(self, self)
        dlg.exec()
        self._sync_controls()


    # -- Phase 7: review, compare, redaction, citation checks, polish -----

    def _setup_accessibility(self):
        names = {
            self._case_combo: "Case and matter selector",
            self._new_btn: "New draft",
            self._duplicate_draft_btn: "Duplicate current draft",
            self._delete_draft_btn: "Delete current draft",
            self._drafts_combo: "Draft selector",
            self._export_btn: "Export draft PDF",
            self._export_docx_btn: "Export editable Word DOCX",
            self._workspace_btn: "Back up or restore drafting workspace",
            self._docs_table: "Source documents register",
            self._search_docs_btn: "Search all documents and drafts in this matter",
            self._sections_list: "Draft sections",
            self._title_edit: "Draft title",
            self._review_btn: "Open review dialog",
            self._compare_btn: "Compare draft with snapshot",
            self._bundle_btn: "Build case bundle",
            self._refresh_cases_btn: "Refresh cases in Litigation hub",
        }
        for widget, name in names.items():
            try:
                widget.setAccessibleName(name)
                if not widget.accessibleDescription():
                    widget.setAccessibleDescription(name)
            except Exception:
                pass
        try:
            chain = [self._case_combo, self._new_btn, self._drafts_combo,
                     self._duplicate_draft_btn, self._delete_draft_btn,
                     self._export_btn, self._export_docx_btn, self._template_btn,
                     self._case_details_btn, self._standards_btn,
                     self._registry_btn, self._cover_btn, self._precedent_btn,
                     self._ai_actions_btn, self._bundle_btn, self._review_btn,
                     self._compare_btn, self._docs_table, self._sections_list,
                     self._title_edit, self._editor, self._assistant]
            for first, second in zip(chain, chain[1:]):
                QWidget.setTabOrder(first, second)
        except Exception:
            pass

    def _setup_shortcuts(self):
        bindings = [
            ("Ctrl+Shift+N", self._new_draft),
            ("Ctrl+Shift+D", self._duplicate_draft_clicked),
            ("Ctrl+Shift+R", self._review_clicked),
            ("Ctrl+Shift+C", self._compare_clicked),
            ("Ctrl+Shift+B", self._bundle_clicked),
            ("Ctrl+Shift+E", self._export_pdf_clicked),
            ("Ctrl+Alt+E", self._export_docx_clicked),
            ("Ctrl+Shift+A", self._ai_actions_clicked),
            ("Ctrl+Shift+F", self._search_docs_clicked),
            ("F5", self.reload_documents),
        ]
        for sequence, slot in bindings:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot)
            self._shortcuts.append(shortcut)

    def shortcut_sequences(self):
        return [sc.key().toString() for sc in self._shortcuts]

    # -- comments / suggestions ------------------------------------------

    def review_summary(self):
        from core.drafting import review
        return review.review_summary(self._editor.document())

    def comments(self, **kwargs):
        from core.drafting import review
        return review.list_comments(self._editor.document(), **kwargs)

    def add_comment(self, block_id: str, text: str, author: str = "User"):
        if self._draft_id is None:
            return None
        from core.drafting import review
        try:
            doc, cid = review.add_comment(
                self._editor.document(), block_id, text, author)
        except (KeyError, ValueError):
            return None
        self._apply_edited_document(doc, "Comment added")
        return cid

    def resolve_comment(self, comment_id: str, resolved: bool = True) -> bool:
        if self._draft_id is None:
            return False
        from core.drafting import review
        try:
            doc = review.resolve_comment(
                self._editor.document(), comment_id, resolved)
        except KeyError:
            return False
        self._apply_edited_document(doc, "Comment updated")
        return True

    def delete_comment(self, comment_id: str) -> bool:
        if self._draft_id is None:
            return False
        from core.drafting import review
        try:
            doc = review.delete_comment(self._editor.document(), comment_id)
        except KeyError:
            return False
        self._apply_edited_document(doc, "Comment deleted")
        return True

    def reply_comment(self, comment_id: str, text: str,
                      author: str = "User") -> bool:
        if self._draft_id is None:
            return False
        from core.drafting import review
        try:
            doc = review.reply_comment(
                self._editor.document(), comment_id, text, author)
        except (KeyError, ValueError):
            return False
        self._apply_edited_document(doc, "Reply added")
        return True

    def suggestions(self, **kwargs):
        from core.drafting import review
        return review.list_suggestions(self._editor.document(), **kwargs)

    def add_suggestion(self, block_id: str, proposed: str,
                       original: str | None = None, reason: str = ""):
        if self._draft_id is None:
            return None
        from core.drafting import review
        try:
            doc, sid = review.add_suggestion(
                self._editor.document(), block_id, proposed,
                original=original, reason=reason)
        except (KeyError, ValueError):
            return None
        self._apply_edited_document(doc, "Suggestion added")
        return sid

    def accept_suggestion(self, suggestion_id: str) -> bool:
        if self._draft_id is None:
            return False
        from core.drafting import review
        try:
            doc = review.accept_suggestion(
                self._editor.document(), suggestion_id)
        except (KeyError, ValueError):
            return False
        self._apply_edited_document(doc, "Suggestion accepted")
        return True

    def reject_suggestion(self, suggestion_id: str) -> bool:
        if self._draft_id is None:
            return False
        from core.drafting import review
        try:
            doc = review.reject_suggestion(
                self._editor.document(), suggestion_id)
        except (KeyError, ValueError):
            return False
        self._apply_edited_document(doc, "Suggestion rejected")
        return True

    def _review_clicked(self):
        if self._draft_id is None:
            self._set_save_state("Open a draft first", "error")
            return
        from ui.drafting.review_ui import ReviewDialog
        dlg = ReviewDialog(self, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.document_changed():
            self._apply_edited_document(dlg.result_document(),
                                        "Review changes applied")
            self.flush_autosave()
            self._set_save_state("Review changes applied", "saved")
        self._sync_controls()

    # -- citation status -------------------------------------------------

    def citation_report(self):
        from core.drafting import citation_check
        return citation_check.citation_report(self._editor.document())

    def set_citation_status(self, citation: str, status: str,
                            note: str = "") -> bool:
        if self._draft_id is None:
            return False
        from core.drafting import citation_check
        try:
            doc = citation_check.set_citation_status(
                self._editor.document(), citation, status, note)
        except ValueError:
            return False
        self._apply_edited_document(doc, "Citation status updated")
        return True

    # -- compare / redline -----------------------------------------------

    def last_diff(self):
        return dict(self._last_diff) if self._last_diff else None

    def compare_snapshots(self, old_snapshot_id: str,
                          new_snapshot_id: str | None = None) -> dict:
        store = self._store()
        if store is None:
            raise RuntimeError("Drafting storage is unavailable")
        old_doc = store.restore_snapshot(old_snapshot_id, as_draft=True)
        if old_doc is None:
            raise KeyError("Snapshot not found")
        if new_snapshot_id:
            new_doc = store.restore_snapshot(new_snapshot_id, as_draft=True)
            if new_doc is None:
                raise KeyError("Snapshot not found")
        else:
            new_doc = self._editor.document()
        diff = self._compare_mod().diff_documents(old_doc, new_doc)
        self._last_diff = diff
        return diff

    def _compare_mod(self):
        from core.drafting import compare
        return compare

    def compare_drafts(self, draft_id_a: str, draft_id_b: str | None = None) -> dict:
        store = self._store()
        if store is None:
            raise RuntimeError("Drafting storage is unavailable")
        doc_a = store.get_draft_document(draft_id_a)
        if doc_a is None:
            raise KeyError("Draft not found")
        if draft_id_b is None:
            doc_b = self._editor.document()
        else:
            doc_b = store.get_draft_document(draft_id_b)
            if doc_b is None:
                raise KeyError("Draft not found")
        diff = self._compare_mod().diff_documents(doc_a, doc_b)
        self._last_diff = diff
        return diff

    def _compare_clicked(self):
        if self._draft_id is None:
            self._set_save_state("Open a draft first", "error")
            return
        self.flush_autosave()
        snaps = self.snapshots()
        if snaps:
            diff = self.compare_snapshots(snaps[0]["id"])
        else:
            from core.drafting import compare
            diff = compare.diff_documents(
                new_document("(empty)"), self._editor.document())
            self._last_diff = diff
        from ui.drafting.review_ui import CompareDialog
        dlg = CompareDialog(diff, self)
        dlg.exec()

    # -- multi-draft -----------------------------------------------------

    def duplicate_draft(self, draft_id: str | None = None,
                        new_title: str | None = None):
        if self._draft_id is None:
            self._set_save_state("Open a draft first", "error")
            return None
        self.flush_autosave()
        draft_id = draft_id or self._draft_id
        store = self._store()
        if store is None:
            return None
        source = store.get_draft(draft_id)
        doc = store.get_draft_document(draft_id)
        if source is None or doc is None:
            return None
        import copy as _copy_mod
        cloned = DraftDocument.from_dict(_copy_mod.deepcopy(doc.to_dict()))
        title = (new_title or f"{source.get('title') or 'Draft'} (Copy)").strip()
        cloned.title = title
        cloned.id = new_id("doc")
        try:
            draft = store.create_draft(
                source.get("case_uid") or
                getattr(self._selected_case, "uid", ""),
                source.get("module") or
                getattr(self._selected_case, "module", ""),
                title, cloned)
            store.record_action(
                "draft.duplicated",
                case_uid=source.get("case_uid") or None,
                draft_id=draft["id"], detail=draft_id)
        except Exception as exc:
            self._set_save_state(f"Could not duplicate draft: {exc}", "error")
            return None
        self._refresh_drafts()
        self.open_draft(draft["id"])
        self._set_save_state("Draft duplicated", "saved")
        return draft

    def _duplicate_draft_clicked(self):
        self.duplicate_draft()

    # -- redaction -------------------------------------------------------

    def redact_current(self, terms=None, presets=None,
                       replacement: str = "[REDACTED]") -> dict:
        if self._draft_id is None:
            return {}
        from core.drafting import redaction
        doc = redaction.redact_document(
            self._editor.document(), terms=terms, presets=presets,
            replacement=replacement)
        self._apply_edited_document(doc, "Redaction applied")
        info = dict((doc.meta or {}).get("redaction") or {})
        store = self._store()
        if store is not None:
            try:
                store.record_action(
                    "redact.document",
                    case_uid=getattr(self._selected_case, "uid", "") or None,
                    draft_id=self._draft_id,
                    detail=f"{info.get('replacements', 0)} replacement(s)")
            except Exception:
                pass
        return info

    def redact_pdf_file(self, input_path: str, output_path: str, *,
                        terms=None, presets=None,
                        replacement: str = "[REDACTED]") -> dict:
        from core.drafting import redaction
        result = redaction.redact_pdf(
            input_path, output_path, terms=terms, presets=presets,
            replacement=replacement)
        store = self._store()
        if store is not None:
            try:
                store.record_action(
                    "redact.pdf",
                    case_uid=getattr(self._selected_case, "uid", "") or None,
                    draft_id=self._draft_id,
                    detail=os.path.basename(output_path))
            except Exception:
                pass
        return result

    # -- Phase 11: workspace backup / restore ----------------------------

    def _drafting_db_path(self) -> str:
        return (self._store_path
                or os.path.join(self._data_dir(), "drafting.db"))

    def workspace_info(self) -> dict:
        try:
            self._store()
        except Exception:
            pass
        from core.drafting.workspace_backup import workspace_info
        return workspace_info(self._drafting_db_path())

    def backup_drafting_workspace(self, output_path: str) -> dict:
        """Write a portable .adcws.zip backup of the drafting workspace."""
        self.flush_autosave()
        store = self._store()
        if store is None:
            raise RuntimeError("Drafting storage is unavailable")
        from core.drafting.workspace_backup import backup_workspace
        target = self._versioned_path(os.fspath(output_path))
        result = backup_workspace(
            self._drafting_db_path(), target,
            name=os.path.basename(target))
        try:
            store.record_action("workspace.backup", detail=os.path.basename(target))
        except Exception:
            pass
        self._set_save_state(
            f"Workspace backed up · {os.path.basename(target)}", "saved")
        return result

    def restore_drafting_workspace(self, input_path: str) -> dict:
        """Restore a workspace archive, replacing the local drafting database."""
        self.flush_autosave()
        from core.drafting.workspace_backup import restore_workspace_backup
        old_draft_id = self._draft_id
        self.close_store()
        try:
            result = restore_workspace_backup(
                input_path, self._drafting_db_path())
        finally:
            self._store_obj = None
            self._store_error = ""
            self._ensure_store()
        store = self._store()
        try:
            if store is not None:
                store.record_action(
                    "workspace.restore",
                    detail=os.path.basename(os.fspath(input_path)))
        except Exception:
            pass
        uid = getattr(self._selected_case, "uid", "") or ""
        available = []
        if store is not None and uid:
            try:
                available = store.list_drafts(case_uid=uid) or []
            except Exception:
                available = []
        target_id = None
        if old_draft_id and store is not None and store.get_draft(old_draft_id):
            target_id = old_draft_id
        elif available:
            target_id = available[0].get("id")
        if target_id:
            self.open_draft(target_id)
        else:
            self._draft_id = None
            self._dirty = False
            self._refresh_drafts()
            self._refresh_snapshots()
            self._sync_controls()
        self._set_save_state(
            f"Workspace restored · {os.path.basename(os.fspath(input_path))}",
            "saved")
        return result

    def _workspace_clicked(self):
        from ui.drafting.workspace_ui import WorkspaceBackupDialog
        dlg = WorkspaceBackupDialog(self, self)
        dlg.exec()
        self._sync_controls()

    # -- lifecycle from Litigation tab ------------------------------------

    def on_shown(self):
        """Called when the Drafting tab becomes visible."""
        self._ensure_store()
        if self._selected_case is not None:
            if not self._documents:
                self.reload_documents()
            self._refresh_drafts()
            self._refresh_snapshots()
        self._render_sections()
        self._refresh_template_ui()
        self._sync_controls()

    def _ensure_store(self):
        return self._store()

    # -- documents -------------------------------------------------------

    def _stored_path_documents(self, case_uid: str) -> list[dict]:
        """Previously added filesystem documents persisted for this case."""
        store = self._store()
        if store is None or not case_uid:
            return []
        try:
            records = store.list_source_documents(case_uid) or []
        except Exception:
            return []
        out = []
        for rec in records:
            meta = rec.get("meta") or {}
            source = rec.get("source") or meta.get("source") or ""
            path = rec.get("path") or ""
            if source == "path" and path:
                out.append(rec)
        return out

    def reload_documents(self):
        case = self._selected_case
        if case is not None:
            self.flush_autosave()
        self._documents = []
        self._doc_issue_list = []
        self._loading = True
        try:
            if case is not None:
                case_uid = getattr(case, "uid", "")
                # Merge persisted user-added paths with in-memory additions.
                stored_paths = []
                for rec in self._stored_path_documents(case_uid):
                    path = rec.get("path") or ""
                    if path and path not in stored_paths:
                        stored_paths.append(path)
                for path in stored_paths:
                    if path not in self._extra_paths:
                        self._extra_paths.append(path)
                try:
                    from core.drafting.sources import (
                        collect_case_documents, duplicate_groups)
                    from core.drafting.app_docs import collect_app_documents
                    raw_docs = list(collect_case_documents(
                        case, self._download_root(), self._assessees(),
                        extra_paths=self._extra_paths) or [])
                    # Also pull related returns, reports, statements, challans
                    # and filed forms for the same client/year from the rest
                    # of the app. Case documents come first and win on path.
                    try:
                        raw_docs.extend(collect_app_documents(
                            case, self._download_root(), self._assessees()) or [])
                    except Exception:
                        pass
                    # Deduplicate by path, keeping the first (model) document.
                    seen_paths = set()
                    docs = []
                    for doc in raw_docs:
                        path = os.path.normcase(os.path.abspath(
                            str(doc.get("path") or "")))
                        if not path or path in seen_paths:
                            continue
                        seen_paths.add(path)
                        docs.append(dict(doc))
                except Exception as exc:
                    docs = []
                    self._set_save_state(f"Document scan failed: {exc}",
                                         "error")
                self._documents = docs
                self._sync_documents_to_store(docs)
                self._apply_document_statuses(docs)
                self._apply_duplicate_warnings(docs)
                self._sync_source_selection_with_documents()
        finally:
            self._loading = False
        self._render_documents()
        self._sync_controls()

    def _sync_documents_to_store(self, docs):
        """Persist new document records; detect changed files against them."""
        store = self._store()
        if store is None:
            return
        for doc in docs:
            doc_id = doc.get("id")
            if not doc_id:
                continue
            try:
                existing = store.get_source_document(doc_id)
                if existing is None:
                    store.upsert_source_document(doc)
                else:
                    stored_sha = (existing.get("sha256") or "").lower()
                    current_sha = (doc.get("sha256") or "").lower()
                    path = doc.get("path") or ""
                    if not os.path.isfile(path):
                        doc["status"] = "missing"
                        doc["exists"] = False
                        doc["issue"] = "missing"
                        doc["issue_note"] = "File not found at recorded path"
                        store.mark_document_status(
                            doc_id, "missing",
                            note="File not found at recorded path")
                    elif stored_sha and current_sha and stored_sha != current_sha:
                        doc["status"] = "changed"
                        doc["issue"] = "changed"
                        doc["issue_note"] = (
                            "File checksum changed since it was added")
                        store.mark_document_status(
                            doc_id, "changed",
                            note="File checksum changed since it was added")
                    else:
                        doc["status"] = "present"
                        doc["issue"] = ""
                        store.mark_document_status(doc_id, "present", note="")
            except Exception:
                continue

    def _apply_document_statuses(self, docs):
        """Normalise issue metadata and collect warning text."""
        warnings = []
        for doc in docs:
            issue = doc.get("issue") or ""
            if not issue:
                if doc.get("exists") is False or doc.get("status") == "missing":
                    issue = "missing"
                elif doc.get("status") == "changed":
                    issue = "changed"
            doc["issue"] = issue
            if issue == "missing":
                doc["status"] = "missing"
                warnings.append(f"Missing: {doc.get('title') or doc.get('filename')}")
            elif issue == "changed":
                doc["status"] = "changed"
                warnings.append(f"Changed: {doc.get('title') or doc.get('filename')}")
            elif doc.get("exists", True):
                doc["status"] = "present"
        self._doc_issue_list = warnings

    def _apply_duplicate_warnings(self, docs):
        try:
            from core.drafting.sources import duplicate_groups
            groups = duplicate_groups(docs)
        except Exception:
            groups = []
        self._duplicate_ids = set()
        for group in groups:
            names = [d.get("filename") or d.get("title") or "file" for d in group]
            ids = {d.get("id") for d in group}
            self._duplicate_ids.update(ids)
            self._doc_issue_list.append(
                "Duplicate content: " + ", ".join(sorted(str(n) for n in names)))
        for doc in docs:
            doc["duplicate"] = doc.get("id") in self._duplicate_ids

    def _sync_source_selection_with_documents(self):
        """Keep the source set meaningful as documents appear/disappear."""
        present_ids = {d.get("id") for d in self._documents
                       if d.get("id") and d.get("exists", True)}
        if not self._sources_touched:
            # Default source picker selects all present documents.
            self._source_ids = set(present_ids)
        else:
            self._source_ids &= set(present_ids) | set(self._source_ids) & {
                d.get("id") for d in self._documents if d.get("id")}

    def _render_documents(self):
        self._loading = True
        try:
            self._documents_by_id = {d.get("id"): d for d in self._documents}
            self._docs_table.setRowCount(len(self._documents))
            for row, doc in enumerate(self._documents):
                kind = str(doc.get("kind") or doc.get("doc_type") or "document")
                date = str(doc.get("issued") or "—")
                title = str(doc.get("title") or doc.get("filename")
                            or os.path.basename(str(doc.get("path") or "")))
                filename = os.path.basename(str(doc.get("path") or ""))
                pages = doc.get("pages")
                pages_text = str(pages) if pages not in (None, "") else "—"
                size_text = _human_size(doc.get("size"))
                issue = doc.get("issue") or ""
                if issue == "missing":
                    status = "Missing"
                elif issue == "changed":
                    status = "Changed"
                elif doc.get("duplicate"):
                    status = "Duplicate"
                else:
                    status = "Present"
                tooltip = "\n".join(filter(None, [
                    str(doc.get("path") or ""),
                    f"Type: {kind} · Date: {date} · Pages: {pages_text} · Size: {size_text}",
                    f"Status: {status}",
                    str(doc.get("issue_note") or ""),
                    f"SHA-256: {str(doc.get('sha256') or '—')[:16]}…" if doc.get("sha256") else "",
                ]))
                values = (kind, date, title, pages_text, size_text, status)
                for col, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    item.setToolTip(tooltip)
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    if col == _COL_DOC and filename and filename != title:
                        item.setToolTip(f"{tooltip}\nFile: {filename}")
                    self._docs_table.setItem(row, col, item)
                use_item = QTableWidgetItem("")
                use_item.setFlags(Qt.ItemFlag.ItemIsEnabled |
                                  Qt.ItemFlag.ItemIsSelectable |
                                  Qt.ItemFlag.ItemIsUserCheckable)
                use_item.setCheckState(
                    Qt.CheckState.Checked if doc.get("id") in self._source_ids
                    else Qt.CheckState.Unchecked)
                use_item.setToolTip("Include this document in the draft's source set")
                self._docs_table.setItem(row, _COL_USE, use_item)
            if self._documents:
                self._docs_table.selectRow(0)
            self._docs_empty.setVisible(not self._documents)
            warning_text = " · ".join(self._doc_issue_list)
            self._doc_warnings.setText(warning_text)
            self._doc_warnings.setToolTip("\n".join(self._doc_issue_list))
            self._doc_warnings.setVisible(bool(warning_text))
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

    def _show_document(self, row: int, page: int = 1,
                       highlight_bbox=None):
        if row < 0 or row >= len(self._documents):
            return
        doc = self._documents[row]
        path = str(doc.get("path") or "")
        self._viewer.load_document(
            path, page=page, highlight_bbox=highlight_bbox)

    def _on_document_loaded(self, extracted):
        """Cache extracted page/chunk metadata into the local store."""
        store = self._store()
        if store is None or not isinstance(extracted, dict):
            return
        rows = self._docs_table.selectionModel().selectedRows()
        if not rows:
            return
        row = rows[0].row()
        if row < 0 or row >= len(self._documents):
            return
        doc = self._documents[row]
        doc_id = doc.get("id")
        if not doc_id:
            return
        case_uid = getattr(self._selected_case, "uid", "") or ""
        chunks = []
        for page in extracted.get("pages") or []:
            page_no = int(page.get("page_number") or 0)
            source = page.get("source") or "embedded"
            confidence = page.get("ocr_confidence")
            try:
                store.save_document_page(
                    doc_id, page_no, text="\n".join(
                        str(p.get("text") or "")
                        for p in (page.get("paragraphs") or [])),
                    width=page.get("width"), height=page.get("height"),
                    text_source=source, ocr_confidence=confidence,
                    case_uid=case_uid)
            except Exception:
                pass
            for idx, para in enumerate(page.get("paragraphs") or []):
                text = str(para.get("text") or "").strip()
                if not text:
                    continue
                chunks.append({
                    "chunk_id": f"{doc_id}:p{page_no}:para{idx}",
                    "chunk_index": len(chunks),
                    "page_number": page_no,
                    "paragraph_index": idx,
                    "text": text,
                    "bbox": para.get("bbox"),
                    "text_source": source,
                    "ocr_confidence": confidence,
                    "case_uid": case_uid,
                })
        if chunks:
            try:
                store.index_document_chunks(doc_id, chunks, case_uid=case_uid)
            except Exception:
                pass

    def select_document(self, index: int = 0):
        if 0 <= index < len(self._documents):
            self._docs_table.selectRow(index)
            self._show_document(index)

    # -- Phase 9: matter-wide search -------------------------------------

    def search_matter(self, query: str) -> dict:
        """Full-text search across this case's documents and drafts."""
        q = str(query or "").strip()
        if self._selected_case is None:
            return {"query": q, "documents": [], "drafts": [],
                    "document_count": 0, "draft_count": 0}
        store = self._store()
        if store is None:
            return {"query": q, "documents": [], "drafts": [],
                    "document_count": 0, "draft_count": 0,
                    "error": "Drafting storage is unavailable"}
        self.flush_autosave()
        uid = getattr(self._selected_case, "uid", "") or ""
        from core.drafting.search import matter_search
        cache_dir = os.path.join(self._data_dir(), "cache")
        try:
            return matter_search(
                store, uid, q, documents=list(self._documents),
                cache_dir=cache_dir)
        except Exception as exc:
            return {"query": q, "documents": [], "drafts": [],
                    "document_count": 0, "draft_count": 0,
                    "error": str(exc)}

    def open_search_hit(self, hit) -> bool:
        """Jump to a document search hit (selects row, page, highlight)."""
        if not isinstance(hit, dict):
            return False
        doc_id = str(hit.get("doc_id") or "")
        if not doc_id:
            return False
        idx = next(
            (i for i, d in enumerate(self._documents)
             if str(d.get("id") or "") == doc_id), -1)
        if idx < 0:
            self._set_save_state("Document is no longer in this case", "error")
            return False
        page = int(hit.get("page") or 1) or 1
        bbox = hit.get("bbox") or None
        previous_loading = self._loading
        self._loading = True
        try:
            self._docs_table.selectRow(idx)
        finally:
            self._loading = previous_loading
        try:
            if hasattr(self, "_right_tabs"):
                self._right_tabs.setCurrentIndex(0)
        except Exception:
            pass
        self._show_document(idx, page=page, highlight_bbox=bbox)
        return True

    def _search_docs_clicked(self):
        if self._selected_case is None:
            self._set_save_state("Select a case before searching", "error")
            return
        from ui.drafting.search_ui import MatterSearchDialog
        dlg = MatterSearchDialog(self, self)
        dlg.exec()
        self._sync_controls()

    def _add_files_dialog(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Add documents to draft",
            self._download_root() or "",
            "Documents (*.pdf *.png *.jpg *.jpeg *.txt);;All files (*.*)")
        if paths:
            self.add_files(paths)

    def add_files(self, paths):
        if self._selected_case is None:
            return
        added = False
        for path in paths or []:
            if not path:
                continue
            abs_path = os.path.abspath(os.fspath(path))
            if abs_path not in self._extra_paths:
                self._extra_paths.append(abs_path)
                added = True
        if added:
            self.reload_documents()

    def handle_dropped_paths(self, paths):
        """Entry point for drag-and-drop of local files/folders."""
        self.add_files(paths)

    def documents(self):
        return list(self._documents)

    def document_issues(self):
        return list(self._doc_issue_list)

    def source_document_ids(self):
        return sorted(self._source_ids)

    def set_source_document_used(self, doc_id: str, used: bool):
        if not doc_id:
            return
        self._sources_touched = True
        if used:
            self._source_ids.add(doc_id)
        else:
            self._source_ids.discard(doc_id)
        # Reflect in the table checkbox without recursive signals.
        self._loading = True
        try:
            for row, doc in enumerate(self._documents):
                if doc.get("id") == doc_id:
                    item = self._docs_table.item(row, _COL_USE)
                    if item is not None:
                        item.setCheckState(
                            Qt.CheckState.Checked if used
                            else Qt.CheckState.Unchecked)
                    break
        finally:
            self._loading = False
        if self._draft_id:
            self._mark_dirty()

    def _on_doc_item_changed(self, item):
        if self._loading or item is None or item.column() != _COL_USE:
            return
        row = item.row()
        if row < 0 or row >= len(self._documents):
            return
        doc_id = self._documents[row].get("id")
        if not doc_id:
            return
        self.set_source_document_used(
            doc_id, item.checkState() == Qt.CheckState.Checked)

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
        self._sync_controls()

    def _on_draft_combo_changed(self, _index):
        if self._loading:
            return
        draft_id = self._drafts_combo.currentData()
        if draft_id and draft_id != self._draft_id:
            self.flush_autosave()
            self.open_draft(draft_id)
        elif not draft_id and self._draft_id:
            self.flush_autosave()
            self._clear_current_draft()

    def _clear_current_draft(self):
        self._autosave_timer.stop()
        self._snapshot_timer.stop()
        self._draft_id = None
        self._dirty = False
        self._source_ids = set()
        self._sources_touched = False
        self._last_export = None
        self._last_docx_export = None
        self._editor.set_document(new_document(
            f"{getattr(self._selected_case, 'title', 'Draft')} — Draft"))
        self._title_edit.setText(self._editor.document().title)
        if hasattr(self, "_assistant"):
            self._assistant.clear_chat()
        self._refresh_snapshots()
        self._render_sections()
        self._refresh_template_ui()
        self._set_save_state("Ready", "neutral")
        self._sync_controls()

    def _default_draft_doc(self, title: str):
        doc = new_document(title)
        doc.meta["source_documents"] = [
            d.get("id") for d in self._documents
            if d.get("id") and d.get("exists", True)]
        return doc

    def new_draft(self, title: str | None = None):
        case = self._selected_case
        if case is None:
            self._set_save_state("Select a case first", "error")
            return None
        self.flush_autosave()
        store = self._store()
        if store is None:
            return None
        title = (title or f"{getattr(case, 'title', 'Draft')} — Draft").strip()
        doc = self._default_draft_doc(title)
        try:
            draft = store.create_draft(
                getattr(case, "uid", ""), getattr(case, "module", ""),
                title, doc)
            store.record_action(
                "draft.created", case_uid=getattr(case, "uid", ""),
                draft_id=draft["id"])
        except Exception as exc:
            self._set_save_state(f"Could not create draft: {exc}", "error")
            return None
        self._draft_id = draft["id"]
        self._dirty = False
        self._sources_touched = False
        self._source_ids = set(doc.meta.get("source_documents") or [])
        if hasattr(self, "_assistant"):
            self._assistant.clear_chat()
        self._title_edit.setText(title)
        self._editor.set_title(title)
        self._editor.set_document(doc, title)
        self._refresh_documents_use_column()
        self._refresh_drafts()
        self._refresh_snapshots()
        self._render_sections()
        self._refresh_template_ui()
        self._snapshot_timer.start()
        self._set_save_state("Saved", "saved")
        self._sync_controls()
        return draft

    def _new_draft(self):
        self.new_draft()

    def start_draft_for_case(self, case_uid: str | None = None, *,
                             title: str | None = None,
                             template_id: str | None = None):
        """Select a case, import its related documents and open a new draft.

        Used by cross-page entry points (e-Proceedings / GST Proceedings AI
        Draft, Litigation dashboard/views): reloads every notice, reply, order
        and other document related to the case, ticks them as sources, then
        creates a fresh draft scoped to that case.
        """
        if not self._cases:
            self._set_save_state("No case loaded", "error")
            return None
        if case_uid:
            idx = self._case_combo.findData(case_uid)
            if idx < 0:
                self._set_save_state(
                    "That case is not in the Litigation hub yet — refresh "
                    "cases and try again.", "error")
                return None
        else:
            idx = self._case_combo.currentIndex()
        if idx < 0:
            self._set_save_state("Select a case first", "error")
            return None
        # Setting the index while loading suppresses the signal, then we run
        # the normal case-change path once even when the case was already
        # selected (so documents are rescanned and the editor is reset).
        self._loading = True
        try:
            self._case_combo.setCurrentIndex(idx)
        finally:
            self._loading = False
        self._on_case_combo_changed(idx)
        case = self._selected_case
        if case is None:
            return None
        # Keep every present related document ticked as a drafting source.
        self._source_ids = {
            d.get("id") for d in self._documents
            if d.get("id") and d.get("exists", True)}
        self._sources_touched = False
        if template_id:
            draft = self.new_draft_from_template(template_id, title=title)
        else:
            draft = self.new_draft(title=title)
        if draft is not None:
            self._set_save_state(
                f"Draft started · {len(self._documents)} related "
                "document(s) imported", "saved")
        return draft

    def open_draft(self, draft_id: str):
        store = self._store()
        if store is None:
            return False
        if self._dirty and self._draft_id and self._draft_id != draft_id:
            self.flush_autosave()
        try:
            draft = store.get_draft(draft_id)
            doc = store.get_draft_document(draft_id)
        except Exception as exc:
            self._set_save_state(f"Could not open draft: {exc}", "error")
            return False
        if not draft or doc is None:
            self._set_save_state("Draft not found", "error")
            return False
        self._autosave_timer.stop()
        self._draft_id = draft_id
        self._dirty = False
        if hasattr(self, "_assistant"):
            self._assistant.clear_chat()
        title = draft.get("title") or doc.title or "Untitled"
        self._title_edit.setText(title)
        self._editor.set_title(title)
        self._editor.set_document(doc, title)
        meta = getattr(doc, "meta", {}) or {}
        if "source_documents" in meta:
            self._source_ids = {str(x) for x in (meta.get("source_documents") or [])}
            self._sources_touched = True
        else:
            self._source_ids = {
                d.get("id") for d in self._documents
                if d.get("id") and d.get("exists", True)}
            self._sources_touched = False
        self._refresh_documents_use_column()
        self._loading = True
        try:
            idx = self._drafts_combo.findData(draft_id)
            if idx >= 0:
                self._drafts_combo.setCurrentIndex(idx)
        finally:
            self._loading = False
        self._refresh_snapshots()
        self._render_sections()
        self._refresh_template_ui()
        self._snapshot_timer.start()
        # Crash-recovery marker: a dirty row means the previous session ended
        # before its last autosave completed. The last autosaved content is
        # shown and the marker is cleared so the warning is shown once.
        recovered = bool(draft.get("dirty"))
        if recovered:
            try:
                store.set_draft_dirty(draft_id, False)
                store.record_action(
                    "draft.recovered", case_uid=getattr(self._selected_case, "uid", ""),
                    draft_id=draft_id)
            except Exception:
                pass
            self._set_save_state(
                "Recovered last autosaved draft — review and save", "warning")
        else:
            self._set_save_state("Saved", "saved")
        self._sync_controls()
        return True

    def current_draft_id(self):
        return self._draft_id

    def drafts(self):
        return list(self._drafts)

    def rename_draft(self, title: str) -> bool:
        if self._draft_id is None:
            return False
        title = (title or "").strip() or "Untitled draft"
        self._title_edit.setText(title)
        self._editor.set_title(title)
        store = self._store()
        if store is not None:
            try:
                store.set_draft_title(self._draft_id, title)
                store.record_action(
                    "draft.renamed",
                    case_uid=getattr(self._selected_case, "uid", "") or None,
                    draft_id=self._draft_id)
            except Exception:
                return False
        self._refresh_drafts()
        self._set_save_state("Saved", "saved")
        return True

    def delete_draft(self, draft_id: str | None = None) -> bool:
        draft_id = draft_id or self._draft_id
        if not draft_id:
            return False
        store = self._store()
        if store is None:
            return False
        if draft_id == self._draft_id:
            self._autosave_timer.stop()
            self._snapshot_timer.stop()
        try:
            ok = store.delete_draft(draft_id)
            if ok:
                store.record_action(
                    "draft.deleted",
                    case_uid=getattr(self._selected_case, "uid", "") or None,
                    draft_id=None)
        except Exception as exc:
            self._set_save_state(f"Delete failed: {exc}", "error")
            return False
        if ok and draft_id == self._draft_id:
            self._clear_current_draft()
        self._refresh_drafts()
        return bool(ok)

    def _delete_draft_clicked(self):
        if self._draft_id is None:
            return
        answer = QMessageBox.question(
            self, "Delete draft",
            f"Delete the draft “{self._title_edit.text().strip() or 'Untitled'}”?\n"
            "This removes its content and snapshots from this machine.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer == QMessageBox.StandardButton.Yes:
            self.delete_draft(self._draft_id)

    def _on_title_edited(self, text: str):
        self._editor.set_title(text)
        if self._draft_id is None and self._selected_case is not None:
            # Starting a draft by typing a title is only persisted on edit;
            # keep the title ready for the first content edit.
            pass
        self._mark_dirty()

    def _on_editor_edited(self):
        if self._selected_case is None:
            return
        if self._draft_id is None:
            case = self._selected_case
            store = self._store()
            if store is None:
                return
            title = (self._title_edit.text().strip()
                     or f"{getattr(case, 'title', 'Draft')} — Draft")
            doc = self._editor.document()
            doc.title = title
            doc.meta["source_documents"] = sorted(self._source_ids)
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
            self._snapshot_timer.start()
            self._sync_controls()
        self._mark_dirty()

    def _mark_dirty(self):
        if self._draft_id is None:
            return
        self._dirty = True
        store = self._store()
        if store is not None:
            try:
                store.set_draft_dirty(self._draft_id, True)
            except Exception:
                pass
        self._set_save_state("Editing…", "dirty")
        self._autosave_timer.start()

    def _apply_source_ids(self, doc):
        doc.meta["source_documents"] = sorted(self._source_ids)
        return doc

    def _autosave(self):
        if self._dirty:
            self._save(create_snapshot=False)

    def flush_autosave(self):
        """Save immediately (used by tests, tab switches and before closing)."""
        self._autosave_timer.stop()
        if self._dirty and self._draft_id:
            self._save(create_snapshot=False)

    def _save(self, create_snapshot: bool = False):
        if self._draft_id is None:
            return False
        store = self._store()
        if store is None:
            return False
        doc = self._editor.document()
        doc.title = self._title_edit.text().strip() or doc.title or "Untitled"
        self._apply_source_ids(doc)
        try:
            store.save_draft_content(self._draft_id, doc, title=doc.title)
            if create_snapshot:
                store.add_snapshot(
                    self._draft_id, label=doc.title, reason="manual", doc=doc)
            store.record_action(
                "draft.saved" if not create_snapshot else "draft.snapshot",
                case_uid=getattr(self._selected_case, "uid", "") or None,
                draft_id=self._draft_id)
        except Exception as exc:
            self._set_save_state(f"Save failed: {exc}", "error")
            return False
        self._dirty = False
        self._set_save_state(
            f"Autosaved {datetime.now().strftime('%H:%M:%S')}", "saved")
        self._refresh_drafts()
        self._refresh_snapshots()
        self._update_validation_ui()
        return True

    # -- snapshots -------------------------------------------------------

    def snapshots(self):
        store = self._store()
        if store is None or not self._draft_id:
            return []
        try:
            self._snapshots = store.list_snapshots(self._draft_id) or []
        except Exception:
            self._snapshots = []
        return list(self._snapshots)

    def _refresh_snapshots(self):
        snaps = self.snapshots()
        self._loading = True
        try:
            self._history_list.clear()
            for snap in snaps:
                label = snap.get("label") or snap.get("reason") or "Snapshot"
                ts = snap.get("created_at") or ""
                try:
                    raw = str(ts).replace("Z", "+00:00")
                    parsed = datetime.fromisoformat(raw)
                    if parsed.tzinfo is not None:
                        parsed = parsed.astimezone()
                    ts = parsed.strftime("%d-%b-%Y %H:%M")
                except Exception:
                    pass
                item = QListWidgetItem(f"{ts} — {label}")
                item.setData(Qt.ItemDataRole.UserRole, snap.get("id"))
                item.setToolTip(
                    f"Reason: {snap.get('reason') or '—'} · "
                    f"{snap.get('size_bytes') or 0} bytes")
                self._history_list.addItem(item)
            if snaps:
                self._history_list.setCurrentRow(0)
        finally:
            self._loading = False

    def take_snapshot(self, label: str = "", reason: str = "manual"):
        if self._draft_id is None:
            self._set_save_state("Open a draft before saving a snapshot",
                                 "error")
            return None
        store = self._store()
        if store is None:
            return None
        doc = self._editor.document()
        doc.title = self._title_edit.text().strip() or doc.title or "Untitled"
        self._apply_source_ids(doc)
        try:
            store.save_draft_content(self._draft_id, doc, title=doc.title)
            snap = store.add_snapshot(
                self._draft_id,
                label=(label or doc.title),
                reason=reason,
                doc=doc)
            store.record_action(
                "draft.snapshot",
                case_uid=getattr(self._selected_case, "uid", "") or None,
                draft_id=self._draft_id)
        except Exception as exc:
            self._set_save_state(f"Snapshot failed: {exc}", "error")
            return None
        self._dirty = False
        self._refresh_drafts()
        self._refresh_snapshots()
        self._set_save_state(
            f"Snapshot saved {datetime.now().strftime('%H:%M:%S')}", "saved")
        return snap

    def _periodic_snapshot(self):
        if self._draft_id and self._dirty:
            self.take_snapshot(reason="periodic")
        elif self._draft_id:
            # Also keep an end-of-interval snapshot when content changed since
            # the last autosave, without forcing a save on idle drafts.
            pass

    def restore_snapshot(self, snapshot_id: str | None = None):
        if not self._draft_id:
            return False
        store = self._store()
        if store is None:
            return False
        if snapshot_id is None:
            item = self._history_list.currentItem()
            if item is not None:
                snapshot_id = item.data(Qt.ItemDataRole.UserRole)
        if not snapshot_id:
            self._set_save_state("Select a snapshot to restore", "error")
            return False
        # Protect the current content with a safety snapshot before replacing.
        try:
            current_doc = self._editor.document()
            current_doc.title = (self._title_edit.text().strip()
                                 or current_doc.title or "Untitled")
            self._apply_source_ids(current_doc)
            store.add_snapshot(
                self._draft_id, label="Before restore",
                reason="safety_before_restore", doc=current_doc)
            restored = store.restore_snapshot(
                snapshot_id, apply=True, as_draft=True)
        except Exception as exc:
            self._set_save_state(f"Restore failed: {exc}", "error")
            return False
        if restored is None:
            self._set_save_state("Snapshot not found", "error")
            return False
        title = restored.title or self._title_edit.text().strip() or "Untitled"
        self._title_edit.setText(title)
        self._editor.set_title(title)
        self._editor.set_document(restored, title)
        meta = getattr(restored, "meta", {}) or {}
        if "source_documents" in meta:
            self._source_ids = {str(x) for x in (meta.get("source_documents") or [])}
            self._sources_touched = True
            self._refresh_documents_use_column()
        self._dirty = False
        try:
            store.record_action(
                "draft.snapshot_restored",
                case_uid=getattr(self._selected_case, "uid", "") or None,
                draft_id=self._draft_id,
                detail=snapshot_id)
        except Exception:
            pass
        self._refresh_drafts()
        self._refresh_snapshots()
        self._render_sections()
        self._refresh_template_ui()
        self._set_save_state("Restored snapshot", "saved")
        return True

    def _restore_selected_snapshot(self):
        self.restore_snapshot(None)

    def _refresh_documents_use_column(self):
        self._loading = True
        try:
            for row, doc in enumerate(self._documents):
                item = self._docs_table.item(row, _COL_USE)
                if item is not None:
                    item.setCheckState(
                        Qt.CheckState.Checked
                        if doc.get("id") in self._source_ids
                        else Qt.CheckState.Unchecked)
        finally:
            self._loading = False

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

    def _prepare_export_document(self, allow_unresolved: bool = False):
        """Flush, validate and resolve the current draft for PDF/DOCX export."""
        self.flush_autosave()
        doc = self._editor.document()
        doc.title = self._title_edit.text().strip() or doc.title or "Draft"
        self._apply_source_ids(doc)
        try:
            templates = self._templates_mod()
            report = self._combined_validation(doc)
            self._validation_report = report
            self._update_validation_ui(report)
        except Exception:
            report = {"ok": True, "missing_fields": [],
                      "unresolved_fields": [], "missing_sections": [],
                      "unresolved_references": [], "registry_issues": [],
                      "items": []}
        if not report.get("ok") and not allow_unresolved:
            problems = []
            for item in report.get("missing_fields") or []:
                problems.append(f"Missing required field: {item.get('label')}")
            for token in report.get("unresolved_fields") or []:
                problems.append(f"Unresolved merge field: {token}")
            for sec in report.get("missing_sections") or []:
                problems.append(f"Required section needs content: {sec.get('title')}")
            for ref in report.get("unresolved_references") or []:
                problems.append(f"Unresolved reference: {ref.get('token')}")
            raise ValueError("Checklist incomplete — " + "; ".join(problems))
        try:
            numbering = self._numbering()
            doc = numbering.resolve_references(doc)
            if (doc.meta or {}).get("number_paragraphs"):
                doc = numbering.number_paragraphs_for_export(doc)
        except Exception:
            pass
        try:
            doc = templates.visible_document(doc)
        except Exception:
            pass
        return doc, report

    def export_pdf(self, output_path: str | None = None,
                   allow_unresolved: bool = False, **options):
        """Export the current draft. Returns the render result dict or None.

        Excluded sections are omitted and unresolved required fields block the
        export unless ``allow_unresolved=True`` is passed explicitly.
        """
        if output_path is None:
            return None
        doc, report = self._prepare_export_document(allow_unresolved)
        target = self._versioned_path(os.fspath(output_path))
        opts = self._export_options()
        if options:
            opts = PageOptions(**{**opts.__dict__, **options})
        result = render_draft_pdf(doc, target, options=opts)
        result["validation"] = report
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
        result["exported_at"] = datetime.now().isoformat(timespec="seconds")
        self._last_export = result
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

    def export_docx(self, output_path: str | None = None,
                    allow_unresolved: bool = False, **options):
        """Export the current draft as an editable Word (.docx) document."""
        if output_path is None:
            return None
        from core.drafting.export.docx import DocxOptions, render_draft_docx
        doc, report = self._prepare_export_document(allow_unresolved)
        target = self._versioned_path(os.fspath(output_path))
        base = self._export_options()
        opts = DocxOptions(
            title=base.title, header_text=base.header_text,
            footer_text=base.footer_text, page_numbers=base.page_numbers,
            line_spacing=base.line_spacing, justify=base.justify,
            font_family=base.font_family, font_size=base.font_size)
        if options:
            opts = DocxOptions(**{**opts.__dict__, **options})
        result = render_draft_docx(doc, target, options=opts)
        result["validation"] = report
        manifest_path = target + ".manifest.json"
        try:
            manifest = build_export_manifest(
                [{"path": target, "label": os.path.basename(target),
                  "kind": "draft_docx"}],
                name=doc.title)
            write_manifest(manifest_path, manifest)
            result["manifest_path"] = manifest_path
        except Exception:
            pass
        result["exported_at"] = datetime.now().isoformat(timespec="seconds")
        self._last_docx_export = result
        store = self._store()
        if store is not None:
            try:
                store.record_action(
                    "export.docx",
                    case_uid=getattr(self._selected_case, "uid", "") or None,
                    draft_id=self._draft_id,
                    detail=os.path.basename(target))
            except Exception:
                pass
        self._set_save_state(
            f"Exported DOCX · {result['blocks']} block(s)", "saved")
        return result

    def last_export(self):
        return dict(self._last_export) if self._last_export else None

    def last_docx_export(self):
        return dict(self._last_docx_export) if self._last_docx_export else None

    def _export_pdf_clicked(self):
        if self._draft_id is None:
            self._set_save_state("Open a draft before exporting", "error")
            return
        default_name = (self._title_edit.text().strip() or "Draft") + ".pdf"
        start = self._download_root() or self._data_dir()
        path, _ = QFileDialog.getSaveFileName(
            self, "Export draft PDF", os.path.join(start, default_name),
            "PDF files (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        report = self.validation_report()
        allow_unresolved = False
        if not report.get("ok"):
            details = []
            for item in report.get("missing_fields") or []:
                details.append(f"- Missing required field: {item.get('label')}")
            for token in report.get("unresolved_fields") or []:
                details.append(f"- Unresolved merge field: {token}")
            for sec in report.get("missing_sections") or []:
                details.append(f"- Required section needs content: {sec.get('title')}")
            for ref in report.get("unresolved_references") or []:
                details.append(f"- Unresolved reference: {ref.get('token')}")
            for issue in report.get("registry_issues") or []:
                details.append(f"- {issue}")
            answer = QMessageBox.question(
                self, "Checklist incomplete",
                "The draft is not checklist-ready:\n\n" + "\n".join(details[:10])
                + "\n\nExport anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
            allow_unresolved = True
        try:
            result = self.export_pdf(path, allow_unresolved=allow_unresolved)
        except Exception as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        if result:
            self._set_save_state(
                f"Exported {os.path.basename(result['path'])} · "
                f"{result['page_count']} page(s)", "saved")

    def _export_docx_clicked(self):
        if self._draft_id is None:
            self._set_save_state("Open a draft before exporting", "error")
            return
        default_name = (self._title_edit.text().strip() or "Draft") + ".docx"
        start = self._download_root() or self._data_dir()
        path, _ = QFileDialog.getSaveFileName(
            self, "Export editable DOCX", os.path.join(start, default_name),
            "Word documents (*.docx)")
        if not path:
            return
        if not path.lower().endswith(".docx"):
            path += ".docx"
        report = self.validation_report()
        allow_unresolved = False
        if not report.get("ok"):
            details = []
            for item in report.get("missing_fields") or []:
                details.append(f"- Missing required field: {item.get('label')}")
            for token in report.get("unresolved_fields") or []:
                details.append(f"- Unresolved merge field: {token}")
            for sec in report.get("missing_sections") or []:
                details.append(f"- Required section needs content: {sec.get('title')}")
            for ref in report.get("unresolved_references") or []:
                details.append(f"- Unresolved reference: {ref.get('token')}")
            for issue in report.get("registry_issues") or []:
                details.append(f"- {issue}")
            answer = QMessageBox.question(
                self, "Checklist incomplete",
                "The draft is not checklist-ready:\n\n" + "\n".join(details[:10])
                + "\n\nExport anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
            allow_unresolved = True
        try:
            result = self.export_docx(path, allow_unresolved=allow_unresolved)
        except Exception as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        if result:
            self._set_save_state(
                f"Exported {os.path.basename(result['path'])} · "
                f"{result['blocks']} block(s)", "saved")

    # -- state / theme ---------------------------------------------------

    def _set_save_state(self, text: str, kind: str = "neutral"):
        t = _t()
        colors = {
            "saved": t.success,
            "dirty": t.text_muted,
            "warning": t.warning,
            "error": t.error,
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
        self._delete_draft_btn.setEnabled(has_case and self._draft_id is not None)
        self._export_btn.setEnabled(has_case and self._draft_id is not None)
        self._export_docx_btn.setEnabled(has_case and self._draft_id is not None)
        self._drafts_combo.setEnabled(has_case)
        self._add_docs_btn.setEnabled(has_case)
        self._refresh_docs_btn.setEnabled(has_case)
        self._search_docs_btn.setEnabled(has_case)
        self._snapshot_now_btn.setEnabled(has_case and self._draft_id is not None)
        self._restore_btn.setEnabled(has_case and self._draft_id is not None)
        has_draft = has_case and self._draft_id is not None
        self._template_btn.setEnabled(has_case)
        self._case_details_btn.setEnabled(has_draft)
        self._standards_btn.setEnabled(has_draft)
        self._registry_btn.setEnabled(has_draft)
        self._cover_btn.setEnabled(has_draft)
        self._precedent_btn.setEnabled(has_draft)
        self._ai_actions_btn.setEnabled(has_draft)
        self._bundle_btn.setEnabled(has_draft)
        self._duplicate_draft_btn.setEnabled(has_draft)
        self._review_btn.setEnabled(has_draft)
        self._compare_btn.setEnabled(has_draft)
        self._section_add_btn.setEnabled(has_draft or has_case)
        self._update_section_buttons()
        self._update_empty_state()
        self._update_disabled_tooltips(has_case, has_draft)
        if hasattr(self, "_assistant"):
            self._assistant.refresh_context()

    def _action_buttons(self):
        return [
            self._new_btn, self._duplicate_draft_btn, self._delete_draft_btn,
            self._export_btn, self._export_docx_btn, self._workspace_btn,
            self._template_btn, self._case_details_btn,
            self._standards_btn, self._registry_btn, self._cover_btn,
            self._precedent_btn, self._ai_actions_btn, self._bundle_btn,
            self._review_btn, self._compare_btn, self._search_docs_btn,
            self._workspace_btn, self._add_docs_btn, self._refresh_docs_btn,
            self._snapshot_now_btn, self._restore_btn,
            self._refresh_cases_btn,
        ]

    def _update_empty_state(self, t=None):
        if not hasattr(self, "_empty_state"):
            return
        t = t or _t()
        has_case = self._selected_case is not None
        has_draft = has_case and self._draft_id is not None
        if has_draft:
            self._empty_state.setVisible(False)
            return
        if not has_case:
            kind = "warning"
            self._empty_title.setText(
                "No case loaded — drafting is disabled")
            self._empty_title.setStyleSheet(
                f"color:{t.warning}; font-size:12px; font-weight:bold;")
            self._empty_body.setText(
                "Drafting works on cases from the Litigation hub. Add a "
                "client and download their e-Proceedings (or add a tribunal "
                "case), then press Refresh cases. Each draft is linked to a "
                "case so client details, merge fields and source documents "
                "are applied automatically.")
            self._refresh_cases_btn.setVisible(True)
        else:
            kind = "info"
            self._empty_title.setText("No draft open yet")
            self._empty_title.setStyleSheet(
                f"color:{t.info}; font-size:12px; font-weight:bold;")
            self._empty_body.setText(
                "Click New Draft for a blank draft, or Template… to start "
                "from a forum template. Draft-only actions stay disabled "
                "until a draft is open.")
            self._refresh_cases_btn.setVisible(False)
        self._empty_kind = kind
        self._empty_state.setStyleSheet(self._empty_state_qss(t, kind))
        self._empty_state.setVisible(True)

    def _update_disabled_tooltips(self, has_case: bool, has_draft: bool):
        hint = ("No case loaded. Add a client and download e-Proceedings (or "
                "add a tribunal case), then press Refresh cases."
                if not has_case else
                "Create or open a draft to enable this action.")
        for widget in self._action_buttons():
            if not widget.isEnabled() and (not has_case or not has_draft):
                if widget not in self._saved_tooltips:
                    self._saved_tooltips[widget] = widget.toolTip()
                widget.setToolTip(hint)
            elif widget in self._saved_tooltips:
                widget.setToolTip(self._saved_tooltips.pop(widget))

    def repaint_theme(self, t=None):
        t = t or _t()
        self._case_combo.setStyleSheet(self._combo_qss(t))
        self._drafts_combo.setStyleSheet(self._combo_qss(t))
        self._title_edit.setStyleSheet(self._input_qss(t))
        self._docs_table.setStyleSheet(self._table_qss(t))
        self._history_list.setStyleSheet(self._list_qss(t))
        self._assistant.repaint_theme(t)
        self._right_tabs.setStyleSheet(self._tabs_qss(t))
        self._left_tabs.setStyleSheet(self._tabs_qss(t))
        self._sections_list.setStyleSheet(self._list_qss(t))
        self._editor.repaint_theme(t)
        self._viewer.repaint_theme(t)
        # Restyle every themed label and _btn-style button from tokens.
        for label, size, bold, tone in self._themed_labels:
            label.setStyleSheet(
                f"color:{self._tone_color(t, tone)}; font-size:{size}px;"
                + (" font-weight:bold;" if bold else ""))
        for button in self.findChildren(QPushButton):
            style = getattr(button, "_btn_style", None)
            if style:
                _apply_btn_style(button, style, t)
        self._apply_button_icons(t)
        self._update_empty_state(t)
        self._update_validation_ui()
        state = self._save_state.property("state") or "neutral"
        self._set_save_state(self._save_state.text(), str(state))

    def close_store(self):
        try:
            self.flush_autosave()
        except Exception:
            pass
        try:
            self._autosave_timer.stop()
            self._snapshot_timer.stop()
        except Exception:
            pass
        if self._store_obj is not None:
            try:
                self._store_obj.close()
            except Exception:
                pass
            self._store_obj = None
