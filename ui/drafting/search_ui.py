"""Matter-wide search dialog for draft documents and drafts (Phase 9)."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ui._theme import _t
from ui.drafting.template_ui import (
    _INPUT_QSS,
    _LIST_QSS,
    _TAB_QSS,
    _apply_dialog_theme,
    _balanced_qss,
)
from ui.helpers import _btn, _lbl
from ui.drafting.icons import themed_icon


class MatterSearchDialog(QDialog):
    """Search across all indexed documents and drafts in the current matter."""

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self._page = page
        self._results = {"query": "", "documents": [], "drafts": [],
                         "document_count": 0, "draft_count": 0}
        self.setWindowTitle("Search Matter")
        self.setMinimumSize(860, 600)
        self._build()
        _apply_dialog_theme(self)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        outer.addWidget(_lbl("Search Documents & Drafts in This Matter", 14,
                             bold=True))
        outer.addWidget(_lbl(
            "Full-text search runs only over the selected case's documents "
            "and drafts. Double-click a hit to open it at the matching page.",
            10, color=_t().text_muted))

        row = QHBoxLayout()
        self._query_edit = QLineEdit()
        self._query_edit.setPlaceholderText(
            "Search notice, order, demand, assessment year, section…")
        self._query_edit.setStyleSheet(_balanced_qss(_INPUT_QSS, _t()))
        self._query_edit.returnPressed.connect(self._search_clicked)
        row.addWidget(self._query_edit, 1)
        self._search_btn = _btn("Search", "primary", height=28,
                                icon=themed_icon("search", "primary"))
        self._search_btn.clicked.connect(self._search_clicked)
        row.addWidget(self._search_btn)
        outer.addLayout(row)

        self._status_lbl = _lbl("Enter a word or phrase to search.", 10,
                                color=_t().text_muted)
        self._status_lbl.setWordWrap(True)
        outer.addWidget(self._status_lbl)

        self._tabs = QTabWidget()
        self._tabs.setStyleSheet(_balanced_qss(_TAB_QSS, _t()))
        self._doc_list = QListWidget()
        self._doc_list.setStyleSheet(_balanced_qss(_LIST_QSS, _t()))
        self._doc_list.itemDoubleClicked.connect(
            lambda _item: self._activate_current_document())
        self._draft_list = QListWidget()
        self._draft_list.setStyleSheet(_balanced_qss(_LIST_QSS, _t()))
        self._draft_list.itemDoubleClicked.connect(
            lambda _item: self._activate_current_draft())
        self._tabs.addTab(self._doc_list, "Documents (0)")
        self._tabs.addTab(self._draft_list, "Drafts (0)")
        outer.addWidget(self._tabs, 1)

        btns = QHBoxLayout()
        open_doc_btn = _btn("Open Document Hit", "outline", height=28)
        open_doc_btn.clicked.connect(self._activate_current_document)
        btns.addWidget(open_doc_btn)
        open_draft_btn = _btn("Open Draft Hit", "outline", height=28)
        open_draft_btn.clicked.connect(self._activate_current_draft)
        btns.addWidget(open_draft_btn)
        btns.addStretch(1)
        close_btn = _btn("Close", "secondary", height=28,
                         icon=themed_icon("close", "secondary"))
        close_btn.clicked.connect(self.reject)
        btns.addWidget(close_btn)
        outer.addLayout(btns)

    # -- programmatic API -------------------------------------------------

    def results(self) -> dict:
        out = dict(self._results)
        out["documents"] = list(self._results.get("documents") or [])
        out["drafts"] = list(self._results.get("drafts") or [])
        return out

    def document_results(self) -> list[dict]:
        return list(self._results.get("documents") or [])

    def draft_results(self) -> list[dict]:
        return list(self._results.get("drafts") or [])

    def search(self, query: str | None = None) -> dict:
        q = query if query is not None else self._query_edit.text()
        q = (q or "").strip()
        if query is not None:
            self._query_edit.setText(q)
        if not q:
            self._results = {"query": "", "documents": [], "drafts": [],
                             "document_count": 0, "draft_count": 0}
            self._populate()
            self._status_lbl.setText("Enter a word or phrase to search.")
            return self.results()
        self._results = self._page.search_matter(q)
        self._populate()
        if self._results.get("error"):
            self._status_lbl.setText(
                f"Search failed: {self._results.get('error')}")
        else:
            self._status_lbl.setText(
                f"{self._results.get('document_count', 0)} document hit(s) · "
                f"{self._results.get('draft_count', 0)} draft hit(s)")
        return self.results()

    def _populate(self):
        self._doc_list.clear()
        for hit in self._results.get("documents") or []:
            title = hit.get("doc_title") or hit.get("filename") or "Document"
            page = int(hit.get("page") or 0)
            snippet = str(hit.get("snippet") or "").replace("\n", " ")
            item = QListWidgetItem(
                f"{title}  ·  p.{page}  —  {snippet[:180]}")
            item.setData(Qt.ItemDataRole.UserRole, hit)
            item.setToolTip(
                f"{title}\nPage {page}\n{hit.get('text') or snippet}")
            self._doc_list.addItem(item)
        self._draft_list.clear()
        for hit in self._results.get("drafts") or []:
            title = hit.get("title") or "Draft"
            snippet = str(hit.get("snippet") or "").replace("\n", " ")
            item = QListWidgetItem(f"{title}  —  {snippet[:200]}")
            item.setData(Qt.ItemDataRole.UserRole, hit)
            item.setToolTip(f"{title}\n{snippet}")
            self._draft_list.addItem(item)
        self._tabs.setTabText(0, f"Documents ({len(self._doc_results_list())})")
        self._tabs.setTabText(1, f"Drafts ({len(self._draft_list_data())})")

    def _doc_results_list(self):
        return self._results.get("documents") or []

    def _draft_list_data(self):
        return self._results.get("drafts") or []

    def activate_document(self, index: int) -> bool:
        hits = self._doc_results_list()
        if index < 0 or index >= len(hits):
            return False
        ok = bool(self._page.open_search_hit(hits[index]))
        if ok:
            self.accept()
        return ok

    def activate_draft(self, index: int) -> bool:
        hits = self._draft_list_data()
        if index < 0 or index >= len(hits):
            return False
        ok = bool(self._page.open_draft(hits[index].get("draft_id") or ""))
        if ok:
            self.accept()
        return ok

    def _activate_current_document(self):
        self.activate_document(self._doc_list.currentRow())

    def _activate_current_draft(self):
        self.activate_draft(self._draft_list.currentRow())

    def select_tab(self, name: str) -> bool:
        names = ["documents", "drafts"]
        key = str(name or "").lower()
        if key not in names:
            return False
        self._tabs.setCurrentIndex(names.index(key))
        return True

    def _search_clicked(self):
        self.search()

    def repaint_theme(self, t=None):
        t = t or _t()
        _apply_dialog_theme(self, t)
        self._tabs.setStyleSheet(_balanced_qss(_TAB_QSS, t))
        self._doc_list.setStyleSheet(_balanced_qss(_LIST_QSS, t))
        self._draft_list.setStyleSheet(_balanced_qss(_LIST_QSS, t))
        self._query_edit.setStyleSheet(_balanced_qss(_INPUT_QSS, t))
