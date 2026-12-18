"""Drafting editor prototype (Phase 0).

Two views over one structured ``DraftDocument``:

* Markdown source mode (canonical in Phase 0, lossless structured parse),
* rich-text mode (native ``QTextEdit`` rendered from the model).

Switching modes or asking for the current document goes through the shared
model so no raw HTML is ever stored as the source of truth. Full rich-text
editing mechanics and stable-block editing arrive in Phase 1.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QPlainTextEdit,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.drafting.document import DraftDocument, new_document
from ui._theme import _t
from ui.helpers import _btn, _lbl


class DraftEditor(QWidget):
    """Rich-text + Markdown editor over a DraftDocument."""

    contentEdited = pyqtSignal()
    saveRequested = pyqtSignal()
    modeChanged = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._doc_id = None
        self._title = ""
        self._mode = "rich"
        self._loading = False
        self._build()
        self.set_document(new_document("Untitled"))

    # -- shell -----------------------------------------------------------

    def _build(self):
        t = _t()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self._title_lbl = _lbl("Draft", 12, bold=True)
        bar.addWidget(self._title_lbl, 1)
        self._rich_btn = _btn("Rich text", "outline", height=28, min_width=74)
        self._rich_btn.setCheckable(True)
        self._rich_btn.clicked.connect(lambda: self.set_mode("rich"))
        bar.addWidget(self._rich_btn)
        self._md_btn = _btn("Markdown", "outline", height=28, min_width=74)
        self._md_btn.setCheckable(True)
        self._md_btn.clicked.connect(lambda: self.set_mode("markdown"))
        bar.addWidget(self._md_btn)
        self._save_btn = _btn("Save", "primary", height=28, min_width=56)
        self._save_btn.clicked.connect(self.saveRequested.emit)
        bar.addWidget(self._save_btn)
        outer.addLayout(bar)

        self._stack = QStackedWidget()

        self._rich = QTextEdit()
        self._rich.setAcceptRichText(True)
        self._rich.setStyleSheet(
            f"QTextEdit{{background:{t.bg_input};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:6px;padding:14px 16px;"
            "font-family:'Times New Roman','DejaVu Serif',serif;font-size:14px;}")
        self._rich.textChanged.connect(self._on_rich_edited)
        self._stack.addWidget(self._rich)

        self._md = QPlainTextEdit()
        font = QFont("monospace")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(11)
        self._md.setFont(font)
        self._md.setStyleSheet(
            f"QPlainTextEdit{{background:{t.bg_input};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:6px;padding:12px 14px;}}")
        self._md.textChanged.connect(self._on_md_edited)
        self._stack.addWidget(self._md)
        outer.addWidget(self._stack, 1)

        self._hint = _lbl(
            "Markdown mode is the Phase 0 editing source; rich view renders "
            "the same document. Ctrl+S saves now.", 10, color=t.text_muted)
        self._hint.setWordWrap(True)
        outer.addWidget(self._hint)

        self._shortcuts = []
        save_sc = QShortcut(QKeySequence("Ctrl+S"), self)
        save_sc.activated.connect(self.saveRequested.emit)
        self._shortcuts.append(save_sc)
        rich_sc = QShortcut(QKeySequence("Ctrl+1"), self)
        rich_sc.activated.connect(lambda: self.set_mode("rich"))
        self._shortcuts.append(rich_sc)
        md_sc = QShortcut(QKeySequence("Ctrl+2"), self)
        md_sc.activated.connect(lambda: self.set_mode("markdown"))
        self._shortcuts.append(md_sc)
        self._sync_mode_buttons()

    # -- document API ----------------------------------------------------

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def document_id(self):
        return self._doc_id

    def set_document(self, doc: DraftDocument, title: str = ""):
        """Load ``doc`` into both views and reset the edited flag."""
        self._loading = True
        try:
            if doc is None:
                doc = new_document(title or "Untitled")
            self._doc_id = getattr(doc, "id", None)
            self._title = title or getattr(doc, "title", "") or "Untitled"
            self._title_lbl.setText(self._title)
            self._rich.setHtml(doc.to_html(include_title=False))
            self._md.setPlainText(doc.to_markdown(include_title=False))
            self._stack.setCurrentWidget(
                self._rich if self._mode == "rich" else self._md)
            self._sync_mode_buttons()
        finally:
            self._loading = False

    def document(self) -> DraftDocument:
        """Return the current document model from whichever mode is active."""
        if self._mode == "markdown":
            doc = DraftDocument.from_markdown(
                self._md.toPlainText(), title=self._title)
        else:
            markdown = self._rich_to_markdown()
            doc = DraftDocument.from_markdown(markdown, title=self._title)
        # Keep the draft's stored id and title across parsing.
        if self._doc_id:
            doc.id = self._doc_id
        doc.title = self._title
        return doc

    def set_title(self, title: str):
        self._title = title or "Untitled"
        self._title_lbl.setText(self._title)

    def set_mode(self, mode: str):
        if mode not in ("rich", "markdown"):
            return
        if mode == self._mode:
            self._sync_mode_buttons()
            return
        # Convert current view into the model, then into the other view.
        doc = self.document()
        self._loading = True
        try:
            self._mode = mode
            self._rich.setHtml(doc.to_html(include_title=False))
            self._md.setPlainText(doc.to_markdown(include_title=False))
            self._stack.setCurrentWidget(
                self._rich if mode == "rich" else self._md)
            self._sync_mode_buttons()
        finally:
            self._loading = False
        self.modeChanged.emit(mode)

    def markdown_text(self) -> str:
        return self.document().to_markdown(include_title=False)

    def set_markdown(self, text: str):
        """Replace the Markdown source (used by templates/imports/tests)."""
        self.set_mode("markdown")
        if self._md.toPlainText() != (text or ""):
            self._md.setPlainText(text or "")

    def plain_text(self) -> str:
        if self._mode == "markdown":
            return self._md.toPlainText()
        return self._rich.toPlainText()

    # -- internal --------------------------------------------------------

    def _rich_to_markdown(self) -> str:
        """Best-effort conversion of the rich view's blocks to Markdown."""
        qdoc = self._rich.document()
        lines = []
        block = qdoc.begin()
        while block.isValid():
            text = block.text().strip()
            if not text:
                block = block.next()
                continue
            level = 0
            try:
                level = int(block.blockFormat().headingLevel() or 0)
            except Exception:
                level = 0
            if level > 0:
                lines.append("#" * min(level, 3) + " " + text)
            else:
                # Preserve explicit list markers typed by the user / rendered.
                lines.append(text)
            block = block.next()
        return "\n\n".join(lines)

    def _on_rich_edited(self):
        if not self._loading:
            self.contentEdited.emit()

    def _on_md_edited(self):
        if not self._loading:
            self.contentEdited.emit()

    def _sync_mode_buttons(self):
        self._rich_btn.setChecked(self._mode == "rich")
        self._md_btn.setChecked(self._mode == "markdown")
        self._stack.setCurrentWidget(
            self._rich if self._mode == "rich" else self._md)

    def focus_editor(self):
        target = self._rich if self._mode == "rich" else self._md
        target.setFocus()

    def repaint_theme(self, t=None):
        t = t or _t()
        self._title_lbl.setStyleSheet(
            f"color:{t.text_primary}; font-size:12px; font-weight:bold;")
        self._hint.setStyleSheet(f"color:{t.text_muted}; font-size:10px;")
        self._rich.setStyleSheet(
            f"QTextEdit{{background:{t.bg_input};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:6px;padding:14px 16px;"
            "font-family:'Times New Roman','DejaVu Serif',serif;font-size:14px;}")
        self._md.setStyleSheet(
            f"QPlainTextEdit{{background:{t.bg_input};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:6px;padding:12px 14px;}}")
