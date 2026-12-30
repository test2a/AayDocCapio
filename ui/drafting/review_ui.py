"""Review/comments/suggestions/citation/redaction dialog and compare dialog (Phase 7)."""

from __future__ import annotations

import os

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
    QPlainTextEdit,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from core.drafting.document import DraftDocument
from core.drafting import citation_check, compare, redaction, review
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


class ReviewDialog(QDialog):
    """Comments, suggested changes, citation statuses and redaction for a draft."""

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self._page = page
        self._doc = DraftDocument.from_dict(page._editor.document().to_dict())
        self._changed = False
        self._loading = False
        self.setWindowTitle("Review & Redaction")
        self.setMinimumSize(940, 640)
        self._build()
        self.refresh()
        _apply_dialog_theme(self)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        outer.addWidget(_lbl("Review, Suggestions, Citations and Redaction", 14, bold=True))
        self._tabs = QTabWidget()
        self._tabs.setStyleSheet(_balanced_qss(_TAB_QSS, _t()))
        self._tabs.addTab(self._build_comments_tab(), "Comments")
        self._tabs.addTab(self._build_suggestions_tab(), "Suggestions")
        self._tabs.addTab(self._build_citations_tab(), "Citations")
        self._tabs.addTab(self._build_redaction_tab(), "Redaction")
        outer.addWidget(self._tabs, 1)
        self._status_lbl = _lbl("", 10, color=_t().text_muted)
        self._status_lbl.setWordWrap(True)
        outer.addWidget(self._status_lbl)
        btns = QHBoxLayout()
        btns.addStretch(1)
        apply_btn = _btn("Apply Changes to Draft", "primary", height=30, icon=themed_icon("save", "primary"))
        apply_btn.clicked.connect(self.accept)
        btns.addWidget(apply_btn)
        close_btn = _btn("Close", "secondary", height=30, icon=themed_icon("close", "secondary"))
        close_btn.clicked.connect(self.reject)
        btns.addWidget(close_btn)
        outer.addLayout(btns)

    def _block_options(self):
        options = []
        for section in self._doc.sections:
            for block in section.blocks:
                preview = review._block_preview(self._doc, block.id)
                if not preview:
                    preview = block.kind
                if len(preview) > 45:
                    preview = preview[:42] + "…"
                options.append((f"[{section.title or 'Section'}] {preview}",
                                block.id))
        return options

    def _build_comments_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self._comment_block_combo = QComboBox()
        lay.addWidget(_lbl("Block", 10, color=_t().text_muted))
        lay.addWidget(self._comment_block_combo)
        self._comment_text = QLineEdit()
        self._comment_text.setPlaceholderText("Comment text")
        lay.addWidget(self._comment_text)
        self._comment_author = QLineEdit("User")
        self._comment_author.setMaximumWidth(140)
        lay.addWidget(self._comment_author)
        row = QHBoxLayout()
        add_btn = _btn("Add Comment", "primary", height=26, icon=themed_icon("add", "primary"))
        add_btn.clicked.connect(self._add_comment_clicked)
        row.addWidget(add_btn)
        resolve_btn = _btn("Toggle Resolved", "outline", height=26, icon=themed_icon("check"))
        resolve_btn.clicked.connect(self._toggle_selected_comment)
        row.addWidget(resolve_btn)
        delete_btn = _btn("Delete", "outline", height=26, icon=themed_icon("delete"))
        delete_btn.clicked.connect(self._delete_selected_comment)
        row.addWidget(delete_btn)
        reply_btn = _btn("Reply…", "outline", height=26, icon=themed_icon("review"))
        reply_btn.clicked.connect(self._reply_clicked)
        row.addWidget(reply_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self._comments_list = QListWidget()
        lay.addWidget(self._comments_list, 1)
        return w

    def _build_suggestions_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self._suggestion_block_combo = QComboBox()
        lay.addWidget(_lbl("Block", 10, color=_t().text_muted))
        lay.addWidget(self._suggestion_block_combo)
        self._suggestion_proposed = QPlainTextEdit()
        self._suggestion_proposed.setPlaceholderText("Proposed replacement text")
        self._suggestion_proposed.setMaximumHeight(90)
        lay.addWidget(self._suggestion_proposed)
        self._suggestion_reason = QLineEdit()
        self._suggestion_reason.setPlaceholderText("Reason / change note")
        lay.addWidget(self._suggestion_reason)
        row = QHBoxLayout()
        add_btn = _btn("Add Suggestion", "outline", height=26, icon=themed_icon("add"))
        add_btn.clicked.connect(self._add_suggestion_clicked)
        row.addWidget(add_btn)
        accept_btn = _btn("Accept Selected", "primary", height=26, icon=themed_icon("check", "primary"))
        accept_btn.clicked.connect(self.accept_selected_suggestion)
        row.addWidget(accept_btn)
        reject_btn = _btn("Reject Selected", "outline", height=26, icon=themed_icon("close"))
        reject_btn.clicked.connect(self.reject_selected_suggestion)
        row.addWidget(reject_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self._suggestions_list = QListWidget()
        lay.addWidget(self._suggestions_list, 1)
        return w

    def _build_citations_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self._citation_list = QListWidget()
        lay.addWidget(self._citation_list, 1)
        row = QHBoxLayout()
        row.addWidget(_lbl("Status", 10, color=_t().text_muted))
        self._citation_status_combo = QComboBox()
        for status in citation_check.CITATION_STATUSES:
            self._citation_status_combo.addItem(status, status)
        row.addWidget(self._citation_status_combo)
        self._citation_note = QLineEdit()
        self._citation_note.setPlaceholderText("Note")
        row.addWidget(self._citation_note, 1)
        set_btn = _btn("Set Status", "primary", height=26, icon=themed_icon("check", "primary"))
        set_btn.clicked.connect(self._set_status_clicked)
        row.addWidget(set_btn)
        lay.addLayout(row)
        self._citation_report_lbl = _lbl("", 10, color=_t().text_muted)
        self._citation_report_lbl.setWordWrap(True)
        lay.addWidget(self._citation_report_lbl)
        return w

    def _build_redaction_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        lay.addWidget(_lbl(
            "Redaction replaces matches with a marker. Presets cover common "
            "Indian identifiers; type additional terms separated by commas.",
            10, color=_t().text_muted))
        row = QHBoxLayout()
        self._redaction_presets = {}
        for name in ("pan", "tan", "gstin", "aadhaar", "email", "phone",
                     "bank_account", "dob"):
            cb = QCheckBox(name.upper())
            self._redaction_presets[name] = cb
            row.addWidget(cb)
        row.addStretch(1)
        lay.addLayout(row)
        terms_row = QHBoxLayout()
        terms_row.addWidget(_lbl("Terms", 10, color=_t().text_muted))
        self._redaction_terms = QLineEdit()
        self._redaction_terms.setPlaceholderText(
            "Comma-separated literal terms to redact")
        terms_row.addWidget(self._redaction_terms, 1)
        terms_row.addWidget(_lbl("Replace with", 10, color=_t().text_muted))
        self._redaction_replacement = QLineEdit("[REDACTED]")
        self._redaction_replacement.setMaximumWidth(150)
        terms_row.addWidget(self._redaction_replacement)
        lay.addLayout(terms_row)
        btns = QHBoxLayout()
        apply_btn = _btn("Apply Redaction to Draft", "primary", height=28, icon=themed_icon("check", "primary"))
        apply_btn.clicked.connect(self._apply_redaction_clicked)
        btns.addWidget(apply_btn)
        pdf_btn = _btn("Redact PDF File…", "outline", height=28, icon=themed_icon("delete"))
        pdf_btn.clicked.connect(self._redact_pdf_clicked)
        btns.addWidget(pdf_btn)
        btns.addStretch(1)
        lay.addLayout(btns)
        self._redaction_status = _lbl("", 10, color=_t().text_muted)
        self._redaction_status.setWordWrap(True)
        lay.addWidget(self._redaction_status)
        lay.addStretch(1)
        return w

    # -- refresh ---------------------------------------------------------

    def _populate_block_combos(self):
        options = self._block_options()
        for combo in (self._comment_block_combo, self._suggestion_block_combo):
            current = combo.currentData()
            combo.clear()
            for label, bid in options:
                combo.addItem(label, bid)
            if current:
                idx = combo.findData(current)
                if idx >= 0:
                    combo.setCurrentIndex(idx)

    def refresh(self, *_args):
        self._loading = True
        try:
            self._populate_block_combos()
            self._comments_list.clear()
            for c in review.list_comments(self._doc):
                mark = "✓" if c.get("resolved") else "○"
                li = QListWidgetItem(
                    f"{mark} {c.get('author')} — {c.get('text')} "
                    f"[{c.get('block_preview')}]")
                li.setData(Qt.ItemDataRole.UserRole, c.get("id"))
                li.setToolTip(f"Block: {c.get('block_id')}\nReplies: {len(c.get('replies') or [])}")
                self._comments_list.addItem(li)
            self._suggestions_list.clear()
            for s in review.list_suggestions(self._doc):
                li = QListWidgetItem(
                    f"[{s.get('status')}] {s.get('block_preview')} → "
                    f"{str(s.get('proposed') or '')[:60]}")
                li.setData(Qt.ItemDataRole.UserRole, s.get("id"))
                li.setToolTip(f"Reason: {s.get('reason') or '—'}\nOld: "
                              f"{str(s.get('original') or '')[:200]}")
                self._suggestions_list.addItem(li)
            self._refresh_citations()
            summary = review.review_summary(self._doc)
            self._status_lbl.setText(
                f"Comments: {summary['comments']} "
                f"({summary['open_comments']} open) · "
                f"Suggestions: {summary['pending_suggestions']} pending")
        finally:
            self._loading = False

    def _refresh_citations(self):
        report = citation_check.citation_report(self._doc)
        self._citation_list.clear()
        for item in report["items"]:
            li = QListWidgetItem(
                f"{item.get('citation')} · {item.get('status')} · "
                f"{'cited' if item.get('cited') else 'not cited'}"
                + (f" · {item.get('note')}" if item.get("note") else ""))
            li.setData(Qt.ItemDataRole.UserRole, item.get("citation"))
            self._citation_list.addItem(li)
        if report["issues"]:
            self._citation_report_lbl.setText(
                "Issues: " + "; ".join(report["issues"][:3]))
            self._citation_report_lbl.setStyleSheet(
                f"color:{_t().warning}; font-size:10px;")
        else:
            self._citation_report_lbl.setText("No citation issues.")
            self._citation_report_lbl.setStyleSheet(
                f"color:{_t().success}; font-size:10px;")

    # -- programmatic API ------------------------------------------------

    def blocks(self):
        return self._block_options()

    def comments(self, include_resolved: bool = True):
        return review.list_comments(self._doc,
                                    include_resolved=include_resolved)

    def add_comment(self, block_id: str, text: str, author: str = "User"):
        self._doc, cid = review.add_comment(self._doc, block_id, text, author)
        self._changed = True
        self.refresh()
        return cid

    def select_comment(self, comment_id: str) -> bool:
        for row in range(self._comments_list.count()):
            if self._comments_list.item(row).data(Qt.ItemDataRole.UserRole) == comment_id:
                self._comments_list.setCurrentRow(row)
                return True
        return False

    def resolve_selected(self, resolved: bool = True):
        item = self._comments_list.currentItem()
        if item is None:
            return None
        cid = item.data(Qt.ItemDataRole.UserRole)
        self._doc = review.resolve_comment(self._doc, cid, resolved)
        self._changed = True
        self.refresh()
        return self._doc

    def delete_selected_comment(self):
        item = self._comments_list.currentItem()
        if item is None:
            return False
        cid = item.data(Qt.ItemDataRole.UserRole)
        self._doc = review.delete_comment(self._doc, cid)
        self._changed = True
        self.refresh()
        return True

    def suggestions(self, status: str | None = None):
        return review.list_suggestions(self._doc, status=status)

    def add_suggestion(self, block_id: str, proposed: str,
                       original: str | None = None, reason: str = ""):
        self._doc, sid = review.add_suggestion(
            self._doc, block_id, proposed, original=original, reason=reason)
        self._changed = True
        self.refresh()
        return sid

    def select_suggestion(self, suggestion_id: str) -> bool:
        for row in range(self._suggestions_list.count()):
            if self._suggestions_list.item(row).data(
                    Qt.ItemDataRole.UserRole) == suggestion_id:
                self._suggestions_list.setCurrentRow(row)
                return True
        return False

    def accept_selected_suggestion(self):
        item = self._suggestions_list.currentItem()
        if item is None:
            return None
        sid = item.data(Qt.ItemDataRole.UserRole)
        try:
            self._doc = review.accept_suggestion(self._doc, sid)
        except (KeyError, ValueError) as exc:
            self._status_lbl.setText(str(exc))
            return None
        self._changed = True
        self.refresh()
        return self._doc

    def reject_selected_suggestion(self):
        item = self._suggestions_list.currentItem()
        if item is None:
            return None
        sid = item.data(Qt.ItemDataRole.UserRole)
        try:
            self._doc = review.reject_suggestion(self._doc, sid)
        except (KeyError, ValueError) as exc:
            self._status_lbl.setText(str(exc))
            return None
        self._changed = True
        self.refresh()
        return self._doc

    def citation_report(self):
        return citation_check.citation_report(self._doc)

    def set_citation_status(self, citation: str, status: str, note: str = ""):
        self._doc = citation_check.set_citation_status(
            self._doc, citation, status, note)
        self._changed = True
        self.refresh()
        return self._doc

    def redact(self, terms=None, presets=None, replacement="[REDACTED]"):
        self._doc = redaction.redact_document(
            self._doc, terms=terms, presets=presets,
            replacement=replacement)
        self._changed = True
        info = (self._doc.meta or {}).get("redaction") or {}
        self._redaction_status.setText(
            f"Redacted {info.get('replacements', 0)} match(es) in the draft.")
        self.refresh()
        return info

    def redact_pdf_file(self, input_path: str, output_path: str, *,
                        terms=None, presets=None):
        result = self._page.redact_pdf_file(
            input_path, output_path, terms=terms, presets=presets)
        self._redaction_status.setText(
            f"Redacted PDF: {result.get('matched', 0)} match(es) -> {output_path}")
        return result

    def document_changed(self) -> bool:
        return self._changed

    def result_document(self):
        return DraftDocument.from_dict(self._doc.to_dict())

    # -- UI handlers -----------------------------------------------------

    def _add_comment_clicked(self):
        block_id = self._comment_block_combo.currentData()
        text = self._comment_text.text().strip()
        if block_id and text:
            self.add_comment(block_id, text,
                             self._comment_author.text().strip() or "User")
            self._comment_text.clear()

    def _toggle_selected_comment(self):
        extra = self._comments_list.currentItem()
        if extra is None:
            return
        cid = extra.data(Qt.ItemDataRole.UserRole)
        current = next((c for c in self.comments() if c["id"] == cid), None)
        if current is not None:
            self.resolve_selected(not current.get("resolved"))

    def _delete_selected_comment(self):
        self.delete_selected_comment()

    def _reply_clicked(self):
        item = self._comments_list.currentItem()
        if item is None:
            return
        cid = item.data(Qt.ItemDataRole.UserRole)
        text, ok = QInputDialog.getText(self, "Reply to comment", "Reply:")
        if ok and text.strip():
            self._doc = review.reply_comment(self._doc, cid, text.strip())
            self._changed = True
            self.refresh()

    def _add_suggestion_clicked(self):
        block_id = self._suggestion_block_combo.currentData()
        proposed = self._suggestion_proposed.toPlainText().strip()
        if block_id and proposed:
            self.add_suggestion(block_id, proposed,
                                reason=self._suggestion_reason.text().strip())
            self._suggestion_proposed.clear()
            self._suggestion_reason.clear()

    def _set_status_clicked(self):
        item = self._citation_list.currentItem()
        if item is None:
            return
        citation = item.data(Qt.ItemDataRole.UserRole)
        self.set_citation_status(
            citation, self._citation_status_combo.currentData(),
            self._citation_note.text().strip())

    def _apply_redaction_clicked(self):
        presets = [name for name, cb in self._redaction_presets.items()
                   if cb.isChecked()]
        terms = [t.strip() for t in self._redaction_terms.text().split(",")
                 if t.strip()]
        if not presets and not terms:
            self._redaction_status.setText(
                "Select at least one preset or enter a term to redact.")
            return
        replacement = self._redaction_replacement.text() or "[REDACTED]"
        self.redact(terms=terms, presets=presets, replacement=replacement)

    def _redact_pdf_clicked(self):
        in_path, _ = QFileDialog.getOpenFileName(
            self, "Select PDF to redact", "", "PDF files (*.pdf)")
        if not in_path:
            return
        default_out = os.path.splitext(in_path)[0] + "-redacted.pdf"
        out_path, _ = QFileDialog.getSaveFileName(
            self, "Save redacted PDF", default_out, "PDF files (*.pdf)")
        if not out_path:
            return
        presets = [name for name, cb in self._redaction_presets.items()
                   if cb.isChecked()]
        terms = [t.strip() for t in self._redaction_terms.text().split(",")
                 if t.strip()]
        self.redact_pdf_file(in_path, out_path, terms=terms, presets=presets)

    def select_tab(self, name: str) -> bool:
        names = ["comments", "suggestions", "citations", "redaction"]
        key = str(name or "").lower()
        if key not in names:
            return False
        self._tabs.setCurrentIndex(names.index(key))
        return True

    def repaint_theme(self, t=None):
        t = t or _t()
        _apply_dialog_theme(self, t)
        self._tabs.setStyleSheet(_balanced_qss(_TAB_QSS, t))
        self._comments_list.setStyleSheet(_balanced_qss(_LIST_QSS, t))
        self._suggestions_list.setStyleSheet(_balanced_qss(_LIST_QSS, t))
        self._citation_list.setStyleSheet(_balanced_qss(_LIST_QSS, t))
        self._suggestion_proposed.setStyleSheet(_balanced_qss(_INPUT_QSS, t))


class CompareDialog(QDialog):
    """Display block/word redline between two versions."""

    def __init__(self, diff_result: dict, parent=None):
        super().__init__(parent)
        self._diff = dict(diff_result or {})
        self.setWindowTitle("Compare Versions")
        self.setMinimumSize(860, 600)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        outer.addWidget(_lbl("Redline Comparison", 14, bold=True))
        self._browser = QTextBrowser()
        self._browser.setHtml(compare.render_redline_html(self._diff))
        outer.addWidget(self._browser, 1)
        self._unified = QPlainTextEdit()
        self._unified.setReadOnly(True)
        self._unified.setPlainText(self._diff.get("unified_text") or "")
        self._unified.setMaximumHeight(170)
        outer.addWidget(self._unified)
        btns = QHBoxLayout()
        btns.addStretch(1)
        close_btn = _btn("Close", "secondary", height=30, icon=themed_icon("close", "secondary"))
        close_btn.clicked.connect(self.accept)
        btns.addWidget(close_btn)
        outer.addLayout(btns)
        _apply_dialog_theme(self)

    def diff(self):
        return dict(self._diff)

    def html(self) -> str:
        return compare.render_redline_html(self._diff)

    def unified_text(self) -> str:
        return self._unified.toPlainText()

    def repaint_theme(self, t=None):
        _apply_dialog_theme(self, t)
