"""Grounded assistant panel, consent dialog and audit viewer (Phase 4)."""

from __future__ import annotations

import html
import json
import threading

from PyQt6.QtCore import Qt, QObject, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from core.drafting.ai.grounding import REFUSAL_TEXT
from core.drafting.ai.providers import is_local_profile
from ui._theme import _t
from ui.drafting.template_ui import (
    _INPUT_QSS,
    _LIST_QSS,
    _apply_dialog_theme,
    _balanced_qss,
)
from ui.helpers import _btn, _lbl
from ui.drafting.icons import themed_icon


class _AskBridge(QObject):
    done = pyqtSignal(object)
    failed = pyqtSignal(str)


class CloudConsentDialog(QDialog):
    """Plain-language warning before sending document text to a cloud provider."""

    def __init__(self, profile, document_count: int = 0, parent=None):
        super().__init__(parent)
        self.profile = profile
        self.document_count = int(document_count or 0)
        self.allowed = False
        self.setWindowTitle("Allow cloud AI for this matter?")
        self.setMinimumWidth(520)
        self._build(profile)
        _apply_dialog_theme(self)

    def _build(self, profile):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(10)
        self._title = _lbl("Document text will leave this machine", 13, bold=True)
        outer.addWidget(self._title)
        provider_name = getattr(profile, "name", "") or getattr(profile, "kind", "")
        kind = getattr(profile, "kind", "")
        model = getattr(profile, "model", "")
        self._message = _lbl(
            f"You selected {self.document_count} source document(s) for chained "
            f"grounded answers using the remote provider “{provider_name}” "
            f"({kind}, model {model or '—'}). The text chunks needed for each "
            "question will leave this machine and be sent to that provider. "
            "Nothing is sent until you allow it, and every call is recorded in "
            "the local audit log. You can revoke consent at any time, or use a "
            "local Ollama / OpenAI-compatible model to keep everything offline.",
            11)
        self._message.setWordWrap(True)
        outer.addWidget(self._message)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = _btn("Cancel", "secondary", height=30, icon=themed_icon("close", "secondary"))
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        allow = _btn("Allow Cloud Processing", "primary", height=30, icon=themed_icon("check", "primary"))
        allow.clicked.connect(self.allow)
        btns.addWidget(allow)
        outer.addLayout(btns)

    def message_text(self) -> str:
        return self._message.text()

    def allow(self):
        self.allowed = True
        self.accept()

    def repaint_theme(self, t=None):
        _apply_dialog_theme(self, t)


class AuditLogDialog(QDialog):
    """Read-only viewer for persisted AI audit rows of a case/draft."""

    def __init__(self, store, case_uid: str | None = None,
                 draft_id: str | None = None, parent=None):
        super().__init__(parent)
        self._store = store
        self._case_uid = case_uid
        self._draft_id = draft_id
        self._entries = []
        self.setWindowTitle("AI Audit Log")
        self.setMinimumSize(900, 480)
        self._build()
        self.refresh()
        _apply_dialog_theme(self)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        outer.addWidget(_lbl(
            "Every assistant call is recorded locally: provider, model, "
            "documents/chunks sent, citations, consent and errors. API keys "
            "are never recorded.", 10, color=_t().text_muted))
        self._table = QTableWidget(0, 9)
        self._table.setHorizontalHeaderLabels([
            "Time", "Provider", "Model", "Status", "Docs", "Chunks",
            "Citations", "Consent", "Error"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.horizontalHeader().setStretchLastSection(True)
        outer.addWidget(self._table, 1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        close_btn = _btn("Close", "secondary", height=30, icon=themed_icon("close", "secondary"))
        close_btn.clicked.connect(self.accept)
        btns.addWidget(close_btn)
        outer.addLayout(btns)

    def refresh(self):
        try:
            rows = self._store.list_ai_audit(
                case_uid=self._case_uid, draft_id=self._draft_id, limit=200)
        except Exception:
            rows = []
        self._entries = []
        for row in rows:
            meta = row.get("meta") or {}
            if isinstance(meta, str):
                try:
                    meta = json.loads(meta)
                except ValueError:
                    meta = {}
            entry = meta.get("audit_entry") if isinstance(meta, dict) else None
            entry = entry if isinstance(entry, dict) else {}
            self._entries.append({
                "id": row.get("id"), "created_at": row.get("created_at") or "",
                "provider": row.get("provider") or entry.get("provider") or "",
                "model": row.get("model") or entry.get("model") or "",
                "status": row.get("status") or "",
                "document_ids": entry.get("document_ids") or [],
                "chunk_ids": row.get("chunk_ids") or entry.get("chunk_ids") or [],
                "citations": row.get("citations") or entry.get("citations") or [],
                "consent": bool(entry.get("consent", False)),
                "error": entry.get("error") or "",
                "audit_entry": entry,
            })
        self._table.setRowCount(len(self._entries))
        for r, item in enumerate(self._entries):
            vals = (
                item["created_at"], item["provider"], item["model"],
                item["status"], str(len(item["document_ids"])),
                str(len(item["chunk_ids"])), str(len(item["citations"])),
                "yes" if item["consent"] else "no", item["error"] or "",
            )
            for c, value in enumerate(vals):
                cell = QTableWidgetItem(str(value))
                cell.setToolTip(str(value))
                self._table.setItem(r, c, cell)
        self._table.resizeColumnsToContents()
        self._table.horizontalHeader().setStretchLastSection(True)

    def entries(self):
        return list(self._entries)

    def repaint_theme(self, t=None):
        _apply_dialog_theme(self, t)


class AssistantPanel(QWidget):
    """Grounded chat UI scoped to the current case's selected source docs."""

    openSourceRequested = pyqtSignal(dict)
    answerReceived = pyqtSignal(object)
    chatCleared = pyqtSignal()

    def __init__(self, profile_manager, ask_callback, context_provider=None,
                 consent_handler=None, settings_opener=None,
                 audit_opener=None, parent=None):
        super().__init__(parent)
        self._manager = profile_manager
        self._ask_callback = ask_callback
        self._context_provider = context_provider or (lambda: {})
        self._consent_handler = consent_handler
        self._settings_opener = settings_opener
        self._audit_opener = audit_opener
        self._messages: list[dict] = []
        self._sources: list[dict] = []
        self._last_answer = None
        self._busy = False
        self._bridge = None
        self._thread = None
        self._build()
        self.refresh_profiles()
        self.refresh_context()

    # -- shell -----------------------------------------------------------

    def _build(self):
        t = _t()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(4)
        self._profile_combo = QComboBox()
        self._profile_combo.setStyleSheet(_balanced_qss(_INPUT_QSS, t))
        self._profile_combo.currentIndexChanged.connect(
            lambda _i: self._update_badge())
        top.addWidget(self._profile_combo, 1)
        self._settings_btn = _btn("Settings…", "outline", height=26,
                                  min_width=66)
        self._settings_btn.clicked.connect(self._open_settings)
        top.addWidget(self._settings_btn)
        self._audit_btn = _btn("Audit", "outline", height=26, min_width=44)
        self._audit_btn.clicked.connect(self._open_audit)
        top.addWidget(self._audit_btn)
        outer.addLayout(top)

        meta_row = QHBoxLayout()
        self._offline_badge = _lbl("Local model", 10, bold=True,
                                   color=t.success)
        meta_row.addWidget(self._offline_badge)
        meta_row.addStretch(1)
        self._source_lbl = _lbl("0 source documents selected", 10,
                                color=t.text_muted)
        meta_row.addWidget(self._source_lbl)
        outer.addLayout(meta_row)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self._transcript = QTextBrowser()
        self._transcript.setOpenExternalLinks(False)
        self._transcript.setStyleSheet(
            _balanced_qss(
                "QTextBrowser{{background:{bg_panel};color:{text_primary};"
                "border:1px solid {border};border-radius:6px;padding:8px;"
                "font-size:11px;}}", t))
        self._transcript.setHtml(
            f"<p style='color:{t.text_muted}'>Ask a question about the documents ticked "
            "under Use in the Documents tab. Answers cite the exact document "
            "page and paragraph.</p>")
        splitter.addWidget(self._transcript)

        sources_widget = QWidget()
        sl = QVBoxLayout(sources_widget)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(3)
        self._sources_lbl = _lbl("Sources / citations", 11, bold=True)
        sl.addWidget(self._sources_lbl)
        self._sources_list = QListWidget()
        self._sources_list.setStyleSheet(_balanced_qss(_LIST_QSS, t))
        self._sources_list.setToolTip(
            "Double-click a citation to open the document page and highlight")
        self._sources_list.itemDoubleClicked.connect(
            lambda item: self._activate_source(item))
        sl.addWidget(self._sources_list, 1)
        splitter.addWidget(sources_widget)
        splitter.setSizes([260, 140])
        outer.addWidget(splitter, 1)

        input_row = QHBoxLayout()
        input_row.setSpacing(4)
        self._input_edit = QLineEdit()
        self._input_edit.setPlaceholderText(
            "Ask about the selected documents (e.g. What is the demand amount?)")
        self._input_edit.setStyleSheet(_balanced_qss(_INPUT_QSS, t))
        self._input_edit.returnPressed.connect(self._on_ask_clicked)
        input_row.addWidget(self._input_edit, 1)
        self._ask_btn = _btn("Ask", "primary", height=28, min_width=52)
        self._ask_btn.clicked.connect(self._on_ask_clicked)
        input_row.addWidget(self._ask_btn)
        outer.addLayout(input_row)
        self._status_lbl = _lbl("", 10, color=t.text_muted)
        self._status_lbl.setWordWrap(True)
        outer.addWidget(self._status_lbl)

        # Compatibility aliases used by older page tests/code.
        self._ai_badge = self._offline_badge
        self._ai_input = self._input_edit

    # -- profiles / context ----------------------------------------------

    def refresh_profiles(self):
        current = self.selected_profile_id()
        self._profile_combo.blockSignals(True)
        self._profile_combo.clear()
        for profile in self._manager.profiles():
            kind = "local" if is_local_profile(profile) else "remote"
            self._profile_combo.addItem(
                f"{profile.name} ({profile.model or '—'}, {kind})", profile.id)
        task = self._manager.task_profile("chat")
        if task is not None:
            idx = self._profile_combo.findData(task.id)
            if idx >= 0:
                self._profile_combo.setCurrentIndex(idx)
        if current:
            idx = self._profile_combo.findData(current)
            if idx >= 0:
                self._profile_combo.setCurrentIndex(idx)
        self._profile_combo.blockSignals(False)
        self._profile_combo.setToolTip(self._profile_combo.currentText())
        self._update_badge()
        self._update_enabled()

    def selected_profile_id(self):
        return self._profile_combo.currentData()

    def selected_profile(self):
        pid = self.selected_profile_id()
        return self._manager.get(pid) if pid else None

    def _update_badge(self):
        profile = self.selected_profile()
        offline = self._manager.offline_mode()
        t = _t()
        if offline:
            text = "Offline mode — local models only"
            color = t.warning
        elif profile is None:
            text = "No profile configured"
            color = t.text_muted
        elif is_local_profile(profile):
            text = "Local model — stays on this machine"
            color = t.success
        else:
            text = "Remote provider — per-matter consent required"
            color = t.warning
        self._offline_badge.setText(text)
        self._offline_badge.setStyleSheet(
            f"color:{color}; font-size:10px; font-weight:bold;")

    def badge_text(self) -> str:
        return self._offline_badge.text()

    def refresh_context(self):
        try:
            ctx = self._context_provider() or {}
        except Exception:
            ctx = {}
        selected = ctx.get("selected_doc_ids") or []
        self._source_lbl.setText(
            f"{len(selected)} source document(s) selected")
        self._update_enabled()

    def _update_enabled(self):
        try:
            ctx = self._context_provider() or {}
        except Exception:
            ctx = {}
        has_case = bool(ctx.get("case_uid"))
        has_profile = self.selected_profile() is not None
        enabled = has_case and has_profile and not self._busy
        self._ask_btn.setEnabled(enabled)
        self._input_edit.setEnabled(enabled)
        self._profile_combo.setEnabled(not self._busy)

    # -- asking ----------------------------------------------------------

    def set_busy(self, busy: bool):
        self._busy = bool(busy)
        self._update_enabled()

    def ask_sync(self, question: str, *, profile=None,
                 allow_cloud: bool = False):
        question = (question or "").strip()
        if not question:
            return None
        profile = profile or self.selected_profile()
        answer = self._ask_callback(
            question, profile, allow_cloud=allow_cloud)
        if answer is not None and answer.status == "consent_required" \
                and not allow_cloud:
            if self._consent_handler is not None:
                if self._consent_handler(profile):
                    answer = self._ask_callback(
                        question, profile, allow_cloud=True)
        return self._finalize_answer(question, answer)

    def _finalize_answer(self, question: str, answer):
        if answer is None:
            return None
        self._last_answer = answer
        self._messages.append({"role": "user", "text": question})
        self._messages.append({
            "role": "assistant", "text": answer.answer_text,
            "status": answer.status, "answer": answer})
        self._sources = list(answer.citations or [])
        self._render_sources()
        self._render_transcript()
        if answer.status == "answered":
            self._status_lbl.setText(
                f"Answered from {len(answer.retrieved_chunk_ids)} retrieved "
                f"chunk(s) with {len(answer.citations)} citation(s).")
        elif answer.status == "conflict":
            self._status_lbl.setText(
                "Conflicting information was found in the selected documents — "
                "review the citations and conflict details.")
        elif answer.status == "not_found":
            self._status_lbl.setText(
                "The selected documents do not contain enough evidence for this answer.")
        elif answer.status == "consent_required":
            self._status_lbl.setText(
                "Cloud consent is required before sending document text to a remote provider.")
        elif answer.status == "offline_refused":
            self._status_lbl.setText(answer.answer_text)
        else:
            self._status_lbl.setText(answer.error or answer.answer_text)
        self.answerReceived.emit(answer)
        return answer

    def messages(self):
        return list(self._messages)

    def last_answer(self):
        return self._last_answer

    def sources(self):
        return list(self._sources)

    def transcript_text(self) -> str:
        return self._transcript.toPlainText()

    def clear_chat(self):
        self._messages = []
        self._sources = []
        self._last_answer = None
        self._sources_list.clear()
        self._transcript.setHtml(
            f"<p style='color:{_t().text_muted}'>Conversation cleared.</p>")
        self._status_lbl.setText("")
        self.chatCleared.emit()

    def _render_sources(self):
        self._sources_list.clear()
        for idx, cit in enumerate(self._sources, start=1):
            title = cit.get("doc_title") or cit.get("filename") or cit.get("doc_id") or "Document"
            quote = (cit.get("quote") or "").replace("\n", " ")
            if len(quote) > 90:
                quote = quote[:87] + "…"
            item = QListWidgetItem(
                f"[{idx}] {title} · p.{cit.get('page')} · "
                f"para {cit.get('paragraph')} — “{quote}”")
            item.setData(Qt.ItemDataRole.UserRole, dict(cit))
            self._sources_list.addItem(item)

    def open_source(self, index: int):
        if 0 <= index < len(self._sources):
            cit = dict(self._sources[index])
            self.openSourceRequested.emit(cit)
            return cit
        return None

    def _activate_source(self, item):
        cit = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(cit, dict):
            self.openSourceRequested.emit(dict(cit))

    def _render_transcript(self):
        t = _t()
        parts = []
        for msg in self._messages:
            text = html.escape(str(msg.get("text") or "")).replace("\n", "<br>")
            if msg.get("role") == "user":
                parts.append(
                    f"<p><b>You:</b> {text}</p>")
            else:
                status = msg.get("status") or ""
                prefix = ""
                if status == "conflict":
                    prefix = ("<p style='color:#B45309'><b>Conflict warning:</b> "
                              "selected documents contain conflicting values; "
                              "both sides are cited below.</p>")
                elif status == "not_found":
                    prefix = ("<p style='color:#64748B'><i>No grounded answer "
                              "found in the selected documents.</i></p>")
                parts.append(
                    f"{prefix}<p><b>Assistant:</b> {text}</p>")
        self._transcript.setHtml(
            f"<div style='color:{t.text_primary}'>" + "".join(parts) + "</div>")

    # -- threaded UI ask --------------------------------------------------

    def submit_question(self, question: str | None = None):
        if self._busy:
            return None
        question = (question if question is not None
                    else self._input_edit.text()).strip()
        if not question:
            return None
        if self._input_edit.text().strip() == question:
            self._input_edit.clear()
        profile = self.selected_profile()
        if profile is None:
            self._status_lbl.setText("No provider profile selected.")
            return None
        self.set_busy(True)
        self._status_lbl.setText("Thinking…")
        self._bridge = _AskBridge(self)
        self._bridge.done.connect(
            lambda answer, q=question, p=profile:
            self._on_thread_done(q, p, False, answer))
        self._bridge.failed.connect(self._on_thread_failed)

        def work():
            try:
                answer = self._ask_callback(
                    question, profile, allow_cloud=False)
                self._bridge.done.emit(answer)
            except Exception as exc:  # noqa: BLE001
                self._bridge.failed.emit(str(exc))

        self._thread = threading.Thread(target=work, daemon=True)
        self._thread.start()
        return True

    def _on_thread_done(self, question, profile, allow_cloud, answer):
        if answer is not None and answer.status == "consent_required" \
                and not allow_cloud and self._consent_handler is not None:
            # Consent dialog must run on the main thread.
            self.set_busy(False)
            if self._consent_handler(profile):
                self._retry_with_consent(question, profile)
            else:
                self._finalize_answer(question, answer)
                self.set_busy(False)
            return
        self.set_busy(False)
        self._finalize_answer(question, answer)

    def _retry_with_consent(self, question, profile):
        self.set_busy(True)
        self._status_lbl.setText("Thinking…")
        bridge = _AskBridge(self)
        self._bridge = bridge
        bridge.done.connect(
            lambda answer, q=question, p=profile:
            self._on_thread_done(q, p, True, answer))
        bridge.failed.connect(self._on_thread_failed)

        def work():
            try:
                answer = self._ask_callback(
                    question, profile, allow_cloud=True)
                bridge.done.emit(answer)
            except Exception as exc:  # noqa: BLE001
                bridge.failed.emit(str(exc))

        self._thread = threading.Thread(target=work, daemon=True)
        self._thread.start()

    def _on_thread_failed(self, message: str):
        self.set_busy(False)
        self._status_lbl.setText(f"Assistant error: {message}")

    def _on_ask_clicked(self):
        self.submit_question()

    def _open_settings(self):
        if self._settings_opener is not None:
            self._settings_opener()
            self.refresh_profiles()
            self.refresh_context()

    def _open_audit(self):
        if self._audit_opener is not None:
            self._audit_opener()

    def repaint_theme(self, t=None):
        t = t or _t()
        qss_input = _balanced_qss(_INPUT_QSS, t)
        self._profile_combo.setStyleSheet(qss_input)
        self._input_edit.setStyleSheet(qss_input)
        self._sources_list.setStyleSheet(_balanced_qss(_LIST_QSS, t))
        self._transcript.setStyleSheet(_balanced_qss(
            "QTextBrowser{{background:{bg_panel};color:{text_primary};"
            "border:1px solid {border};border-radius:6px;padding:8px;"
            "font-size:11px;}}", t))
        self._source_lbl.setStyleSheet(
            f"color:{t.text_muted}; font-size:10px;")
        self._status_lbl.setStyleSheet(
            f"color:{t.text_muted}; font-size:10px;")
        self._sources_lbl.setStyleSheet(
            f"color:{t.text_primary}; font-size:11px; font-weight:bold;")
        if self._messages:
            self._render_transcript()
        else:
            self._transcript.setHtml(
                f"<p style='color:{t.text_muted}'>Ask a question about the documents ticked "
                "under Use in the Documents tab. Answers cite the exact document "
                "page and paragraph.</p>")
        self._update_badge()
