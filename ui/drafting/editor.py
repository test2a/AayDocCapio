"""Rich-text + Markdown editor over the structured ``DraftDocument`` model.

Both views are projections of the same model:

* Rich text uses a native ``QTextEdit`` with real bold/italic/code/link
  character formats, headings, lists, ``QTextTable`` tables, image resources and
  visible page-break markers.  Block metadata (ID, kind, section, image/table
  payload) is carried in ``QTextBlockUserData`` / table format properties so
  existing block IDs survive edits.
* Markdown mode remains a first-class source view.  Switching modes converts
  through the shared model so headings, lists, tables, images, captions, page
  breaks and inline marks are preserved.

The editor emits ``contentEdited`` for user edits (and explicit programmatic
content changes such as ``set_markdown``) but stays quiet while documents are
loaded or modes are switched.
"""

from __future__ import annotations

import os
import re

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QKeySequence,
    QShortcut,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextImageFormat,
    QTextListFormat,
)
from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.drafting.document import (
    LIST_KINDS,
    PAGE_BREAK_MARKER,
    DraftDocument,
    Section,
    new_document,
    new_id,
)
from ui._theme import _t
from ui.drafting.richtext_io import (
    BlockMeta,
    CAPTION_SEP,
    PAGE_BREAK_RICH_TEXT,
    USER_PROP,
    add_image_resource,
    clone_document,
    make_table_format,
    populate_rich_document,
    rich_document_to_model,
    section_skeletons,
)
from ui.helpers import _btn, _lbl


class _ElidedLabel(QLabel):
    """Single-line label that elides long text with an ellipsis and tooltip."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._full_text = str(text or "")
        super().setText(self._full_text)
        self.setToolTip(self._full_text)

    def setFullText(self, text: str):
        self._full_text = str(text or "")
        self.setToolTip(self._full_text)
        self._apply_elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_elide()

    def _apply_elide(self):
        width = max(20, self.width())
        try:
            elided = self.fontMetrics().elidedText(
                self._full_text, Qt.TextElideMode.ElideRight, width)
        except Exception:
            elided = self._full_text
        if super().text() != elided:
            super().setText(elided)


class DraftEditor(QWidget):
    """Rich-text + Markdown editor over a DraftDocument."""

    contentEdited = pyqtSignal()
    saveRequested = pyqtSignal()
    modeChanged = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._doc_id = None
        self._title = ""
        self._doc_meta: dict = {}
        self._schema_version = 1
        self._mode = "rich"
        self._loading = False
        self._theme = _t()
        self._base_sections: list[dict] = []
        self._default_section_id: str | None = None
        self._md_snapshot_doc: DraftDocument | None = None
        self._md_loaded_text: str | None = None
        self._rich_edit_seq = 0
        self._md_edit_seq = 0
        self._all_tool_buttons: list[QPushButton] = []
        self._format_buttons: list[QPushButton] = []
        self._build()
        self.set_document(new_document("Untitled"))

    # -- shell -----------------------------------------------------------

    @staticmethod
    def _rich_qss(t) -> str:
        return (
            f"QTextEdit{{background:{t.bg_input};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:6px;padding:14px 16px;"
            "font-family:'Times New Roman','DejaVu Serif',serif;font-size:14px;"
            f"selection-background-color:{t.accent_light};}}"
        )

    @staticmethod
    def _md_qss(t) -> str:
        return (
            f"QPlainTextEdit{{background:{t.bg_input};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:6px;padding:12px 14px;"
            f"selection-background-color:{t.accent_light};}}"
        )

    @staticmethod
    def _tool_qss(t) -> str:
        return (
            f"QPushButton{{background:{t.bg_table_alt};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:4px;padding:3px 7px;"
            "font-size:11px;font-weight:bold;}"
            f"QPushButton:hover{{background:{t.accent_light};}}"
            f"QPushButton:pressed{{background:{t.bg_input};}}"
            f"QPushButton:focus{{border:2px solid {t.border_focus};}}"
            f"QPushButton:disabled{{background:{t.bg_panel};"
            f"color:{t.text_disabled};border-color:{t.border};}}"
        )

    @staticmethod
    def _primary_qss(t) -> str:
        return (
            f"QPushButton{{background:{t.accent};color:{t.accent_text};"
            "border:none;border-radius:6px;padding:6px 14px;"
            "font-weight:bold;font-size:12px;}"
            f"QPushButton:hover{{background:{t.accent_hover};}}"
            f"QPushButton:focus{{border:2px solid {t.border_focus};}}"
            f"QPushButton:disabled{{background:{t.border};"
            f"color:{t.text_muted};}}"
        )

    @staticmethod
    def _input_qss(t) -> str:
        return (
            f"QLineEdit{{background:{t.bg_input};color:{t.text_primary};"
            f"border:1px solid {t.border};border-radius:5px;padding:3px 7px;"
            "font-size:11px;}"
            f"QLineEdit:focus{{border-color:{t.border_focus};}}"
        )

    def _make_tool_btn(
        self,
        text: str,
        tooltip: str,
        slot,
        *,
        rich_only: bool = True,
        min_width: int = 0,
    ) -> QPushButton:
        btn = QPushButton(text)
        btn.setToolTip(tooltip)
        btn.setMinimumHeight(24)
        if min_width:
            btn.setMinimumWidth(min_width)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.clicked.connect(lambda _checked=False, fn=slot: fn())
        btn.setStyleSheet(self._tool_qss(self._theme))
        self._all_tool_buttons.append(btn)
        if rich_only:
            self._format_buttons.append(btn)
        return btn

    def _build(self):
        t = self._theme
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self._title_lbl = _ElidedLabel("Draft")
        self._title_lbl.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._title_lbl.setMinimumWidth(0)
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

        # Formatting toolbar row.
        row1 = QHBoxLayout()
        row1.setSpacing(3)
        self._undo_btn = self._make_tool_btn(
            "Undo", "Undo (Ctrl+Z)", self.undo, rich_only=False
        )
        self._redo_btn = self._make_tool_btn(
            "Redo", "Redo (Ctrl+Y)", self.redo, rich_only=False
        )
        self._bold_btn = self._make_tool_btn(
            "B", "Bold (Ctrl+B)", self.toggle_bold
        )
        self._italic_btn = self._make_tool_btn(
            "I", "Italic (Ctrl+I)", self.toggle_italic
        )
        self._code_btn = self._make_tool_btn(
            "Code", "Inline code", self.toggle_inline_code
        )
        self._h1_btn = self._make_tool_btn(
            "H1", "Heading 1", lambda: self.set_heading(1)
        )
        self._h2_btn = self._make_tool_btn(
            "H2", "Heading 2", lambda: self.set_heading(2)
        )
        self._h3_btn = self._make_tool_btn(
            "H3", "Heading 3", lambda: self.set_heading(3)
        )
        self._paragraph_btn = self._make_tool_btn(
            "Paragraph", "Paragraph", self.set_paragraph
        )
        self._bullet_btn = self._make_tool_btn(
            "Bullet list", "Bullet list", self.toggle_bullet_list
        )
        self._numbered_btn = self._make_tool_btn(
            "Numbered list", "Numbered list", self.toggle_numbered_list
        )
        for btn in (
            self._undo_btn,
            self._redo_btn,
            self._bold_btn,
            self._italic_btn,
            self._code_btn,
            self._h1_btn,
            self._h2_btn,
            self._h3_btn,
            self._paragraph_btn,
            self._bullet_btn,
            self._numbered_btn,
        ):
            row1.addWidget(btn)
        row1.addStretch(1)
        outer.addLayout(row1)

        # Insert / find toolbar row.
        row2 = QHBoxLayout()
        row2.setSpacing(3)
        self._table_btn = self._make_tool_btn(
            "Insert table", "Insert a 2x2 table", self.insert_table
        )
        self._image_btn = self._make_tool_btn(
            "Insert image", "Insert an image file",
            self._prompt_insert_image,
        )
        self._link_btn = self._make_tool_btn(
            "Insert link", "Insert a link", self._prompt_insert_link
        )
        self._pagebreak_btn = self._make_tool_btn(
            "Page break", "Insert a page break", self.insert_page_break
        )
        self._find_btn = self._make_tool_btn(
            "Find / Replace", "Find and replace (Ctrl+F)",
            self.show_find_bar, rich_only=False,
        )
        for btn in (
            self._table_btn,
            self._image_btn,
            self._link_btn,
            self._pagebreak_btn,
            self._find_btn,
        ):
            row2.addWidget(btn)
        row2.addStretch(1)
        outer.addLayout(row2)

        # Find / replace bar.
        self._find_bar = QWidget()
        fh = QHBoxLayout(self._find_bar)
        fh.setContentsMargins(0, 0, 0, 0)
        fh.setSpacing(4)
        self._find_lbl = _lbl("Find", 10, color=t.text_muted)
        fh.addWidget(self._find_lbl)
        self._find_input = QLineEdit()
        self._find_input.setPlaceholderText("Find text")
        self._find_input.setStyleSheet(self._input_qss(t))
        self._find_input.setMinimumWidth(110)
        self._find_input.returnPressed.connect(self.find_next)
        fh.addWidget(self._find_input, 1)
        self._replace_lbl = _lbl("Replace", 10, color=t.text_muted)
        fh.addWidget(self._replace_lbl)
        self._replace_input = QLineEdit()
        self._replace_input.setPlaceholderText("Replace with")
        self._replace_input.setStyleSheet(self._input_qss(t))
        self._replace_input.setMinimumWidth(110)
        self._replace_input.returnPressed.connect(self.replace_current)
        fh.addWidget(self._replace_input, 1)
        self._find_next_btn = self._make_tool_btn(
            "Next", "Find next", self.find_next, rich_only=False,
            min_width=44,
        )
        self._replace_btn = self._make_tool_btn(
            "Replace", "Replace current match",
            self.replace_current, rich_only=False,
        )
        self._replace_all_btn = self._make_tool_btn(
            "Replace all", "Replace all matches",
            self.replace_all, rich_only=False,
        )
        fh.addWidget(self._find_next_btn)
        fh.addWidget(self._replace_btn)
        fh.addWidget(self._replace_all_btn)
        self._find_status_lbl = QLabel("")
        self._find_status_lbl.setStyleSheet(
            f"color:{t.text_muted}; font-size:10px;"
        )
        fh.addWidget(self._find_status_lbl)
        self._find_bar.setVisible(False)
        outer.addWidget(self._find_bar)

        self._stack = QStackedWidget()

        self._rich = QTextEdit()
        self._rich.setAcceptRichText(True)
        self._rich.setStyleSheet(self._rich_qss(t))
        self._rich.textChanged.connect(self._on_rich_edited)
        self._stack.addWidget(self._rich)

        self._md = QPlainTextEdit()
        font = QFont("monospace")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(11)
        self._md.setFont(font)
        self._md.setStyleSheet(self._md_qss(t))
        self._md.textChanged.connect(self._on_md_edited)
        self._stack.addWidget(self._md)
        outer.addWidget(self._stack, 1)

        self._hint = _lbl(
            "Rich text and Markdown edit the same structured draft. "
            "Ctrl+S saves now; Ctrl+1 rich, Ctrl+2 Markdown, Ctrl+F find.",
            10, color=t.text_muted,
        )
        self._hint.setWordWrap(True)
        outer.addWidget(self._hint)

        self._shortcuts = []
        self._add_shortcut("Ctrl+S", self.saveRequested.emit)
        self._add_shortcut("Ctrl+1", lambda: self.set_mode("rich"))
        self._add_shortcut("Ctrl+2", lambda: self.set_mode("markdown"))
        self._add_shortcut("Ctrl+B", self.toggle_bold)
        self._add_shortcut("Ctrl+I", self.toggle_italic)
        self._add_shortcut("Ctrl+Z", self.undo)
        self._add_shortcut("Ctrl+Y", self.redo)
        self._add_shortcut("Ctrl+F", self.show_find_bar)
        self._apply_theme(t)
        self._sync_mode_buttons()

    def _add_shortcut(self, sequence: str, callback) -> QShortcut:
        sc = QShortcut(QKeySequence(sequence), self)
        sc.activated.connect(callback)
        self._shortcuts.append(sc)
        return sc

    def _apply_theme(self, t) -> None:
        self._title_lbl.setStyleSheet(
            f"color:{t.text_primary}; font-size:12px; font-weight:bold;"
        )
        self._hint.setStyleSheet(
            f"color:{t.text_muted}; font-size:10px;"
        )
        self._find_lbl.setStyleSheet(
            f"color:{t.text_muted}; font-size:10px;"
        )
        self._replace_lbl.setStyleSheet(
            f"color:{t.text_muted}; font-size:10px;"
        )
        self._find_status_lbl.setStyleSheet(
            f"color:{t.text_muted}; font-size:10px;"
        )
        self._rich.setStyleSheet(self._rich_qss(t))
        self._md.setStyleSheet(self._md_qss(t))
        self._find_input.setStyleSheet(self._input_qss(t))
        self._replace_input.setStyleSheet(self._input_qss(t))
        tool_qss = self._tool_qss(t)
        for btn in self._all_tool_buttons:
            btn.setStyleSheet(tool_qss)
        bar_qss = self._tool_qss(t)
        self._rich_btn.setStyleSheet(bar_qss)
        self._md_btn.setStyleSheet(bar_qss)
        self._save_btn.setStyleSheet(self._primary_qss(t))

    # -- document API ----------------------------------------------------

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def document_id(self):
        return self._doc_id

    def set_document(self, doc: DraftDocument, title: str = ""):
        """Load ``doc`` into both views without emitting contentEdited."""
        self._loading = True
        try:
            if doc is None:
                doc = new_document(title or "Untitled")
            self._doc_id = getattr(doc, "id", None)
            self._title = (
                title or getattr(doc, "title", "") or "Untitled"
            )
            self._doc_meta = dict(getattr(doc, "meta", {}) or {})
            self._schema_version = int(
                getattr(doc, "schema_version", 1) or 1
            )
            self._base_sections = section_skeletons(doc)
            self._default_section_id = (
                self._base_sections[0]["id"]
                if self._base_sections else None
            )
            self._title_lbl.setFullText(self._title)
            populate_rich_document(
                self._rich.document(), doc, theme=self._theme
            )
            self._rich.setTextCursor(
                QTextCursor(self._rich.document())
            )
            md = doc.to_markdown(include_title=False)
            if self._md.toPlainText() != md:
                self._md.setPlainText(md)
            self._md_snapshot_doc = clone_document(doc)
            self._md_loaded_text = md
            self._stack.setCurrentWidget(
                self._rich if self._mode == "rich" else self._md
            )
            self._sync_mode_buttons()
        finally:
            self._loading = False

    def document(self) -> DraftDocument:
        """Return the current document model from whichever mode is active."""
        if self._mode == "markdown":
            return self._document_from_markdown()
        return self._document_from_rich()

    def _document_from_rich(self) -> DraftDocument:
        doc = rich_document_to_model(
            self._rich.document(),
            doc_id=self._doc_id,
            title=self._title,
            meta=self._doc_meta,
            schema_version=self._schema_version,
            sections=self._base_sections,
            default_section_id=self._default_section_id,
        )
        if not self._doc_id:
            self._doc_id = doc.id
        self._base_sections = section_skeletons(doc)
        if self._base_sections:
            self._default_section_id = self._base_sections[0]["id"]
        return doc

    def _document_from_markdown(self) -> DraftDocument:
        md_text = self._md.toPlainText()
        if (
            self._md_snapshot_doc is not None
            and md_text == self._md_loaded_text
        ):
            doc = clone_document(self._md_snapshot_doc)
            doc.title = self._title
            if self._doc_id:
                doc.id = self._doc_id
            return doc

        old_doc = self._md_snapshot_doc
        old_blocks = (
            list(old_doc.iter_blocks()) if old_doc is not None else []
        )
        if old_doc is not None and old_doc.sections:
            sid = old_doc.sections[0].id
            smeta = dict(old_doc.sections[0].meta)
        elif self._base_sections:
            sid = self._base_sections[0]["id"]
            smeta = dict(self._base_sections[0].get("meta") or {})
        else:
            sid = new_id("sec")
            smeta = {}

        parsed = DraftDocument.from_markdown(
            md_text,
            title=self._title,
            meta=self._doc_meta,
            doc_id=self._doc_id,
        )
        fresh_blocks = list(parsed.iter_blocks())
        for index, blk in enumerate(fresh_blocks):
            if index < len(old_blocks) and old_blocks[index].kind == blk.kind:
                old = old_blocks[index]
                blk.id = old.id
                if old.meta:
                    blk.meta = dict(old.meta)
                if blk.kind == "image":
                    blk.width = old.width
        doc = DraftDocument(
            title=self._title,
            sections=[
                Section(
                    title="",
                    blocks=fresh_blocks,
                    id=sid,
                    meta=smeta,
                )
            ],
            id=self._doc_id or new_id("doc"),
            schema_version=self._schema_version,
            meta=dict(self._doc_meta),
        )
        self._md_snapshot_doc = clone_document(doc)
        self._md_loaded_text = md_text
        self._base_sections = [
            {"id": sid, "title": "", "meta": smeta}
        ]
        self._default_section_id = sid
        return doc

    def set_title(self, title: str):
        self._title = title or "Untitled"
        self._title_lbl.setFullText(self._title)

    def _render_model(self, doc: DraftDocument) -> None:
        populate_rich_document(
            self._rich.document(), doc, theme=self._theme
        )
        self._rich.setTextCursor(QTextCursor(self._rich.document()))
        md = doc.to_markdown(include_title=False)
        if self._md.toPlainText() != md:
            self._md.setPlainText(md)
        self._md_snapshot_doc = clone_document(doc)
        self._md_loaded_text = md
        self._base_sections = section_skeletons(doc)
        if self._base_sections:
            self._default_section_id = self._base_sections[0]["id"]
        self._stack.setCurrentWidget(
            self._rich if self._mode == "rich" else self._md
        )
        self._sync_mode_buttons()

    def set_mode(self, mode: str):
        if mode not in ("rich", "markdown"):
            return
        if mode == self._mode:
            self._sync_mode_buttons()
            return
        doc = self.document()
        self._loading = True
        try:
            self._mode = mode
            self._render_model(doc)
        finally:
            self._loading = False
        self._sync_mode_buttons()
        self.modeChanged.emit(mode)

    def markdown_text(self) -> str:
        return self.document().to_markdown(include_title=False)

    def set_markdown(self, text: str):
        """Replace the Markdown source (used by templates/imports/tests)."""
        self.set_mode("markdown")
        text = text or ""
        if self._md.toPlainText() != text:
            self._md_snapshot_doc = None
            self._md_loaded_text = None
            self._md.setPlainText(text)

    def plain_text(self) -> str:
        if self._mode == "markdown":
            return self._md.toPlainText()
        return self._rich.toPlainText()

    def focus_editor(self):
        target = self._rich if self._mode == "rich" else self._md
        target.setFocus()

    def _sync_mode_buttons(self):
        self._rich_btn.setChecked(self._mode == "rich")
        self._md_btn.setChecked(self._mode == "markdown")
        self._stack.setCurrentWidget(
            self._rich if self._mode == "rich" else self._md
        )
        rich_mode = self._mode == "rich"
        for btn in self._format_buttons:
            btn.setEnabled(rich_mode)
        self._undo_btn.setEnabled(True)
        self._redo_btn.setEnabled(True)
        self._find_btn.setEnabled(True)

    # -- edit signalling ------------------------------------------------

    def _on_rich_edited(self):
        if self._loading:
            return
        self._rich_edit_seq += 1
        self.contentEdited.emit()

    def _on_md_edited(self):
        if self._loading:
            return
        self._md_edit_seq += 1
        self.contentEdited.emit()

    def _start_edit(self) -> int:
        if self._mode == "markdown":
            return self._md_edit_seq
        return self._rich_edit_seq

    def _finish_edit(self, before: int) -> None:
        if self._loading:
            return
        current = (
            self._md_edit_seq
            if self._mode == "markdown"
            else self._rich_edit_seq
        )
        if current != before:
            return
        if self._mode == "markdown":
            self._md_edit_seq += 1
        else:
            self._rich_edit_seq += 1
        self.contentEdited.emit()

    # -- rich-text cursor / block helpers -------------------------------

    def _selected_blocks(self, cursor: QTextCursor):
        doc = self._rich.document()
        start_pos = cursor.selectionStart()
        end_pos = cursor.selectionEnd()
        start_block = doc.findBlock(start_pos)
        end_block = doc.findBlock(end_pos)
        if (
            end_block.isValid()
            and end_block.position() == end_pos
            and end_pos > start_pos
            and end_block.position() > start_block.position()
        ):
            end_block = end_block.previous()
        blocks = []
        block = start_block
        while block.isValid():
            blocks.append(block)
            if block.position() >= end_block.position():
                break
            block = block.next()
        return blocks

    def _payload_for_block(self, block) -> dict:
        ud = block.userData()
        payload = None
        if isinstance(ud, BlockMeta):
            payload = dict(ud.payload)
        elif ud is not None and isinstance(
            getattr(ud, "payload", None), dict
        ):
            payload = dict(ud.payload)
        if payload is None:
            kind = "paragraph"
            level = 0
            if block.textList() is not None:
                style = block.textList().format().style()
                kind = (
                    "numbered_item"
                    if style == QTextListFormat.Style.ListDecimal
                    else "bullet_item"
                )
                level = max(
                    0, block.textList().format().indent() - 1
                )
            elif block.blockFormat().headingLevel() > 0:
                kind = "heading"
                level = int(block.blockFormat().headingLevel())
            payload = {"kind": kind, "meta": {}}
            if kind == "heading":
                payload["level"] = level
            elif kind in LIST_KINDS:
                payload["level"] = level
        if not payload.get("id"):
            payload["id"] = new_id("blk")
        return payload

    @staticmethod
    def _set_payload(block, payload: dict) -> None:
        block.setUserData(BlockMeta(payload))

    # -- formatting toolbar actions -------------------------------------

    def _apply_inline_mark(self, kind: str):
        if self._mode == "markdown":
            return self._markdown_wrap(kind)
        before = self._start_edit()
        cursor = self._rich.textCursor()
        if not cursor.hasSelection():
            cursor.select(
                QTextCursor.SelectionType.WordUnderCursor
            )
        if not cursor.hasSelection():
            probe = self._rich.currentCharFormat()
            fmt = QTextCharFormat()
            if kind == "bold":
                is_on = (
                    int(probe.fontWeight()) >= int(QFont.Weight.Bold)
                )
                fmt.setFontWeight(
                    QFont.Weight.Normal if is_on else QFont.Weight.Bold
                )
            elif kind == "italic":
                fmt.setFontItalic(not probe.fontItalic())
            elif kind == "code":
                is_on = probe.property(USER_PROP) == "code"
                if is_on:
                    fmt.setProperty(USER_PROP, None)
                    fmt.setFontFamilies([])
                else:
                    fmt.setProperty(USER_PROP, "code")
                    fmt.setFontFamilies(["monospace"])
            self._rich.mergeCurrentCharFormat(fmt)
            self._finish_edit(before)
            return

        probe = QTextCursor(self._rich.document())
        probe.setPosition(cursor.selectionStart())
        current = probe.charFormat()
        fmt = QTextCharFormat()
        if kind == "bold":
            is_on = int(current.fontWeight()) >= int(QFont.Weight.Bold)
            fmt.setFontWeight(
                QFont.Weight.Normal if is_on else QFont.Weight.Bold
            )
        elif kind == "italic":
            fmt.setFontItalic(not current.fontItalic())
        elif kind == "code":
            is_on = current.property(USER_PROP) == "code"
            if is_on:
                fmt.setProperty(USER_PROP, None)
                fmt.setFontFamilies([])
            else:
                fmt.setProperty(USER_PROP, "code")
                fmt.setFontFamilies(["monospace"])
                if self._theme and getattr(
                    self._theme, "bg_table_alt", ""
                ):
                    fmt.setBackground(
                        QColor(self._theme.bg_table_alt)
                    )
        cursor.mergeCharFormat(fmt)
        self._rich.setTextCursor(cursor)
        self._finish_edit(before)

    def toggle_bold(self):
        self._apply_inline_mark("bold")

    def toggle_italic(self):
        self._apply_inline_mark("italic")

    def toggle_inline_code(self):
        self._apply_inline_mark("code")

    def toggle_code(self):
        self._apply_inline_mark("code")

    def set_heading(self, level: int):
        level = int(level or 0)
        level = max(0, min(6, level))
        if self._mode == "markdown":
            self._markdown_set_heading(level)
            return
        before = self._start_edit()
        cursor = self._rich.textCursor()
        cursor.beginEditBlock()
        for block in self._selected_blocks(cursor):
            payload = self._payload_for_block(block)
            c = QTextCursor(block)
            existing = block.textList()
            if existing is not None:
                existing.remove(block)
            bf = QTextBlockFormat()
            bf.setHeadingLevel(level)
            c.setBlockFormat(bf)
            c.select(QTextCursor.SelectionType.BlockUnderCursor)
            cf = QTextCharFormat()
            if level > 0:
                size = {1: 18.0, 2: 15.0, 3: 13.0}.get(level, 12.0)
                cf.setFontPointSize(size)
                payload["kind"] = "heading"
                payload["level"] = level
            else:
                cf.setFontPointSize(11.0)
                payload["kind"] = "paragraph"
                payload.pop("level", None)
            c.mergeCharFormat(cf)
            self._set_payload(c.block(), payload)
        cursor.endEditBlock()
        self._finish_edit(before)

    def set_paragraph(self):
        self.set_heading(0)

    def _toggle_list(self, kind: str):
        if self._mode == "markdown":
            self._markdown_toggle_list(kind)
            return
        before = self._start_edit()
        cursor = self._rich.textCursor()
        blocks = self._selected_blocks(cursor)
        style = (
            QTextListFormat.Style.ListDecimal
            if kind == "numbered_item"
            else QTextListFormat.Style.ListDisc
        )
        cursor.beginEditBlock()
        for block in blocks:
            payload = self._payload_for_block(block)
            c = QTextCursor(block)
            existing = block.textList()
            same = False
            if existing is not None:
                try:
                    same = existing.format().style() == style
                except Exception:
                    same = False
            if same:
                existing.remove(block)
                c.setBlockFormat(QTextBlockFormat())
                payload["kind"] = "paragraph"
                payload.pop("level", None)
            else:
                if existing is not None:
                    existing.remove(block)
                c.setBlockFormat(QTextBlockFormat())
                level = (
                    int(payload.get("level") or 0)
                    if payload.get("kind") in LIST_KINDS
                    else 0
                )
                lf = QTextListFormat()
                lf.setStyle(style)
                lf.setIndent(max(1, level + 1))
                c.createList(lf)
                payload["kind"] = kind
                payload["level"] = level
            self._set_payload(c.block(), payload)
        cursor.endEditBlock()
        self._finish_edit(before)

    def toggle_bullet_list(self):
        self._toggle_list("bullet_item")

    def toggle_numbered_list(self):
        self._toggle_list("numbered_item")

    def insert_table(self, rows: int = 2, cols: int = 2) -> str:
        rows = max(1, int(rows or 1))
        cols = max(1, int(cols or 1))
        if self._mode == "markdown":
            return self._markdown_insert_table(rows, cols)
        before = self._start_edit()
        cursor = self._rich.textCursor()
        if cursor.hasSelection():
            cursor.removeSelectedText()
        if cursor.block().text().strip():
            cursor.insertBlock()
            block = cursor.block()
            if block.textList() is not None:
                block.textList().remove(block)
            cursor.setBlockFormat(QTextBlockFormat())
        block_id = new_id("blk")
        payload = {"id": block_id, "kind": "table", "meta": {}}
        fmt = make_table_format(payload, self._theme)
        table = cursor.insertTable(rows, cols, fmt)
        for c_idx in range(cols):
            cell_cur = table.cellAt(0, c_idx).firstCursorPosition()
            cell_cur.insertText(f"Column {c_idx + 1}")
        after = QTextCursor(self._rich.document())
        after.setPosition(table.lastPosition())
        after.movePosition(QTextCursor.MoveOperation.NextBlock)
        self._rich.setTextCursor(after)
        self._finish_edit(before)
        return block_id

    def insert_image(
        self, path: str, alt: str = "", caption: str = ""
    ) -> str:
        path = os.fspath(path) if path else ""
        if not path:
            return ""
        alt = "" if alt is None else str(alt)
        caption = "" if caption is None else str(caption)
        if self._mode == "markdown":
            return self._markdown_insert_image(path, alt, caption)
        before = self._start_edit()
        cursor = self._rich.textCursor()
        if cursor.hasSelection():
            cursor.removeSelectedText()
        if cursor.block().text().strip():
            cursor.insertBlock()
        block = cursor.block()
        if block.textList() is not None:
            block.textList().remove(block)
        cursor.setBlockFormat(QTextBlockFormat())
        block_id = new_id("blk")
        payload = {
            "id": block_id,
            "kind": "image",
            "meta": {},
            "src": path,
            "alt": alt,
            "caption": caption,
            "width": None,
        }
        block.setUserData(BlockMeta(payload))
        key = add_image_resource(
            self._rich.document(), path,
            alt or os.path.basename(path), self._theme,
        )
        img_fmt = QTextImageFormat()
        img_fmt.setName(key)
        cursor.insertImage(img_fmt)
        if caption:
            cap_fmt = QTextCharFormat()
            if self._theme and getattr(self._theme, "text_muted", ""):
                cap_fmt.setForeground(
                    QColor(self._theme.text_muted)
                )
            cap_fmt.setFontPointSize(10.0)
            caption_text = (
                caption.replace("\r", " ").replace("\n", " ")
            )
            cursor.insertText(CAPTION_SEP, cap_fmt)
            cursor.insertText(caption_text, cap_fmt)
        cursor.insertBlock()
        cursor.setBlockFormat(QTextBlockFormat())
        self._rich.setTextCursor(cursor)
        self._finish_edit(before)
        return block_id

    def insert_page_break(self) -> str:
        if self._mode == "markdown":
            return self._markdown_insert_page_break()
        before = self._start_edit()
        cursor = self._rich.textCursor()
        if cursor.hasSelection():
            cursor.removeSelectedText()
        if cursor.block().text().strip():
            cursor.insertBlock()
        block = cursor.block()
        if block.textList() is not None:
            block.textList().remove(block)
        block_id = new_id("blk")
        payload = {"id": block_id, "kind": "page_break", "meta": {}}
        block.setUserData(BlockMeta(payload))
        bf = QTextBlockFormat()
        bf.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cursor.setBlockFormat(bf)
        marker_fmt = QTextCharFormat()
        marker_fmt.setFontItalic(True)
        marker_fmt.setFontPointSize(10.0)
        if self._theme and getattr(self._theme, "text_muted", ""):
            marker_fmt.setForeground(QColor(self._theme.text_muted))
        cursor.insertText(PAGE_BREAK_RICH_TEXT, marker_fmt)
        cursor.insertBlock()
        cursor.setBlockFormat(QTextBlockFormat())
        self._rich.setTextCursor(cursor)
        self._finish_edit(before)
        return block_id

    def insert_link(self, label=None, href=None) -> bool:
        if href is None:
            href = "" if label is None else str(label)
            label = None
        href = str(href or "").strip()
        if not href:
            return False
        label = None if label is None else str(label)
        if self._mode == "markdown":
            return self._markdown_insert_link(label, href)
        before = self._start_edit()
        cursor = self._rich.textCursor()
        link_fmt = QTextCharFormat()
        link_fmt.setAnchor(True)
        link_fmt.setAnchorHref(href)
        link_fmt.setFontUnderline(True)
        if self._theme and getattr(self._theme, "info", ""):
            link_fmt.setForeground(QColor(self._theme.info))
        if cursor.hasSelection() and not label:
            cursor.mergeCharFormat(link_fmt)
            self._rich.setTextCursor(cursor)
            self._finish_edit(before)
            return True
        if cursor.hasSelection():
            cursor.removeSelectedText()
        text = label or href
        cursor.insertText(text, link_fmt)
        self._rich.setTextCursor(cursor)
        self._finish_edit(before)
        return True

    def _prompt_insert_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Insert image", "",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;"
            "All files (*.*)",
        )
        if path:
            self.insert_image(
                path, alt=os.path.basename(path), caption=""
            )

    def _prompt_insert_link(self):
        selected = ""
        if self._mode == "rich":
            selected = self._rich.textCursor().selectedText()
        else:
            selected = self._md.textCursor().selectedText()
        selected = selected.replace("\u2028", " ").strip()
        label, ok = QInputDialog.getText(
            self, "Insert link", "Link text:", text=selected
        )
        if not ok:
            return
        href, ok = QInputDialog.getText(
            self, "Insert link", "Link address (href):"
        )
        if not ok or not href.strip():
            return
        if (
            self._mode == "rich"
            and selected
            and label == selected
            and self._rich.textCursor().hasSelection()
        ):
            self.insert_link(None, href.strip())
        else:
            self.insert_link(label.strip(), href.strip())

    # -- markdown-mode fallbacks for toolbar actions --------------------

    def _markdown_wrap(self, kind: str):
        markers = {
            "bold": ("**", "**"),
            "italic": ("*", "*"),
            "code": ("`", "`"),
        }
        prefix, suffix = markers.get(kind, ("", ""))
        if not prefix:
            return
        before = self._start_edit()
        cursor = self._md.textCursor()
        if cursor.hasSelection():
            selected = cursor.selectedText().replace("\u2028", "\n")
            cursor.insertText(f"{prefix}{selected}{suffix}")
        else:
            cursor.insertText(f"{prefix}{suffix}")
            pos = cursor.position() - len(suffix)
            cursor.setPosition(pos)
        self._md.setTextCursor(cursor)
        self._finish_edit(before)

    def _markdown_set_heading(self, level: int):
        before = self._start_edit()
        cursor = self._md.textCursor()
        if not cursor.hasSelection():
            cursor.select(QTextCursor.SelectionType.LineUnderCursor)
        selected = cursor.selectedText().replace("\u2028", "\n")
        lines = selected.split("\n")
        out = []
        for line in lines:
            stripped = re.sub(r"^#{1,6}\s+", "", line)
            out.append(
                ("#" * level + " " + stripped) if level else stripped
            )
        cursor.insertText("\n".join(out))
        self._md.setTextCursor(cursor)
        self._finish_edit(before)

    def _markdown_toggle_list(self, kind: str):
        before = self._start_edit()
        cursor = self._md.textCursor()
        if not cursor.hasSelection():
            cursor.select(QTextCursor.SelectionType.LineUnderCursor)
        selected = cursor.selectedText().replace("\u2028", "\n")
        lines = selected.split("\n")
        pattern = (
            r"^\s*\d+[.)]\s+"
            if kind == "numbered_item"
            else r"^\s*[-*+]\s+"
        )
        all_present = bool(lines) and all(
            re.match(pattern, line) for line in lines if line.strip()
        )
        out = []
        for line in lines:
            if all_present:
                out.append(re.sub(pattern, "", line))
            else:
                cleaned = re.sub(pattern, "", line)
                marker = "1. " if kind == "numbered_item" else "- "
                out.append(marker + cleaned.lstrip())
        cursor.insertText("\n".join(out))
        self._md.setTextCursor(cursor)
        self._finish_edit(before)

    def _markdown_insert_table(self, rows: int, cols: int) -> str:
        before = self._start_edit()
        header = [f"Column {i + 1}" for i in range(cols)]
        lines = [
            "| " + " | ".join(header) + " |",
            "| " + " | ".join("---" for _ in range(cols)) + " |",
        ]
        for _ in range(max(0, rows - 1)):
            lines.append(
                "| " + " | ".join("" for _ in range(cols)) + " |"
            )
        cursor = self._md.textCursor()
        if cursor.block().text().strip():
            cursor.insertText("\n\n")
        cursor.insertText("\n".join(lines) + "\n")
        self._md.setTextCursor(cursor)
        self._finish_edit(before)
        return ""

    def _markdown_insert_image(
        self, path: str, alt: str, caption: str
    ) -> str:
        before = self._start_edit()
        target = path + (f' "{caption}"' if caption else "")
        safe_alt = alt.replace("]", "\\]")
        snippet = f"![{safe_alt}]({target})"
        cursor = self._md.textCursor()
        if cursor.block().text().strip():
            cursor.insertText("\n\n")
        cursor.insertText(snippet)
        self._md.setTextCursor(cursor)
        self._finish_edit(before)
        return ""

    def _markdown_insert_page_break(self) -> str:
        before = self._start_edit()
        cursor = self._md.textCursor()
        if cursor.block().text().strip():
            cursor.insertText("\n\n")
        cursor.insertText(PAGE_BREAK_MARKER + "\n\n")
        self._md.setTextCursor(cursor)
        self._finish_edit(before)
        return ""

    def _markdown_insert_link(self, label, href: str) -> bool:
        before = self._start_edit()
        cursor = self._md.textCursor()
        selected = cursor.selectedText().replace("\u2028", " ")
        if cursor.hasSelection() and not label:
            cursor.insertText(f"[{selected}]({href})")
        else:
            if cursor.hasSelection():
                cursor.removeSelectedText()
            text = label or href
            cursor.insertText(f"[{text}]({href})")
        self._md.setTextCursor(cursor)
        self._finish_edit(before)
        return True

    # -- undo / redo ----------------------------------------------------

    def undo(self):
        target = self._md if self._mode == "markdown" else self._rich
        target.undo()

    def redo(self):
        target = self._md if self._mode == "markdown" else self._rich
        target.redo()

    # -- find / replace -------------------------------------------------

    def show_find_bar(self):
        self._find_bar.setVisible(True)
        self._find_input.setFocus()
        self._find_input.selectAll()

    def hide_find_bar(self):
        self._find_bar.setVisible(False)

    def _set_find_status(self, text: str) -> None:
        self._find_status_lbl.setText(text)

    def _sync_find_inputs(self, text=None):
        if text is not None and self._find_input.text() != text:
            self._find_input.blockSignals(True)
            self._find_input.setText(text)
            self._find_input.blockSignals(False)

    def find_text(self, text: str) -> bool:
        text = "" if text is None else str(text)
        if not text:
            return False
        self._sync_find_inputs(text)
        if self._mode == "markdown":
            plain = self._md.toPlainText()
            cursor = self._md.textCursor()
            start = (
                cursor.selectionEnd()
                if cursor.hasSelection()
                else cursor.position()
            )
            haystack = plain.lower()
            needle = text.lower()
            index = haystack.find(needle, start)
            if index < 0:
                index = haystack.find(needle)
            if index < 0:
                self._set_find_status("Not found")
                return False
            found = self._md.textCursor()
            found.setPosition(index)
            found.setPosition(
                index + len(text),
                QTextCursor.MoveMode.KeepAnchor,
            )
            self._md.setTextCursor(found)
            self._set_find_status("Found")
            return True
        qdoc = self._rich.document()
        cursor = self._rich.textCursor()
        start = (
            cursor.selectionEnd()
            if cursor.hasSelection()
            else cursor.position()
        )
        search = QTextCursor(qdoc)
        search.setPosition(
            max(0, min(start, qdoc.characterCount() - 1))
        )
        found = qdoc.find(text, search)
        if found.isNull():
            wrap = QTextCursor(qdoc)
            wrap.setPosition(0)
            found = qdoc.find(text, wrap)
        if found.isNull():
            self._set_find_status("Not found")
            return False
        self._rich.setTextCursor(found)
        self._set_find_status("Found")
        return True

    def find_next(self) -> bool:
        return self.find_text(self._find_input.text())

    def replace_current(self, replacement=None) -> bool:
        if replacement is None:
            replacement = self._replace_input.text()
        replacement = "" if replacement is None else str(replacement)
        if self._mode == "markdown":
            cursor = self._md.textCursor()
            if not cursor.hasSelection():
                if not self.find_next():
                    return False
                cursor = self._md.textCursor()
            before = self._start_edit()
            cursor.insertText(replacement)
            self._md.setTextCursor(cursor)
            self._finish_edit(before)
            self._set_find_status("Replaced 1")
            return True
        cursor = self._rich.textCursor()
        if not cursor.hasSelection():
            if not self.find_next():
                return False
            cursor = self._rich.textCursor()
        before = self._start_edit()
        cursor.insertText(replacement, cursor.charFormat())
        self._rich.setTextCursor(cursor)
        self._finish_edit(before)
        self._set_find_status("Replaced 1")
        return True

    def replace_all(self, search=None, replacement=None) -> int:
        if search is None:
            search = self._find_input.text()
        if replacement is None:
            replacement = self._replace_input.text()
        search = "" if search is None else str(search)
        replacement = "" if replacement is None else str(replacement)
        if not search:
            self._set_find_status("Enter text to replace")
            return 0
        self._sync_find_inputs(search)
        if self._mode == "markdown":
            plain = self._md.toPlainText()
            pattern = re.compile(re.escape(search), re.IGNORECASE)
            new_text, count = pattern.subn(
                lambda _m: replacement, plain
            )
            if not count:
                self._set_find_status("Not found")
                return 0
            before = self._start_edit()
            cursor = self._md.textCursor()
            cursor.beginEditBlock()
            cursor.select(QTextCursor.SelectionType.Document)
            cursor.insertText(new_text)
            cursor.endEditBlock()
            self._md.setTextCursor(cursor)
            self._finish_edit(before)
            self._set_find_status(f"Replaced {count}")
            return count
        qdoc = self._rich.document()
        before = self._start_edit()
        edit_cursor = QTextCursor(qdoc)
        edit_cursor.beginEditBlock()
        search_cursor = QTextCursor(qdoc)
        search_cursor.setPosition(0)
        count = 0
        while True:
            found = qdoc.find(search, search_cursor)
            if found.isNull():
                break
            start = found.selectionStart()
            fmt = found.charFormat()
            found.insertText(replacement, fmt)
            search_cursor = QTextCursor(qdoc)
            search_cursor.setPosition(start + len(replacement))
            count += 1
        edit_cursor.endEditBlock()
        if not count:
            self._set_find_status("Not found")
            return 0
        self._finish_edit(before)
        self._set_find_status(f"Replaced {count}")
        return count

    # -- theme ----------------------------------------------------------

    def repaint_theme(self, t=None):
        t = t or _t()
        self._theme = t
        self._apply_theme(t)
        self._loading = True
        try:
            doc = self.document()
            populate_rich_document(
                self._rich.document(), doc, theme=t
            )
            self._rich.setTextCursor(
                QTextCursor(self._rich.document())
            )
            self._base_sections = section_skeletons(doc)
        except Exception:
            pass
        finally:
            self._loading = False
