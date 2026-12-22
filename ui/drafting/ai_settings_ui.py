"""AI provider profile settings dialog (Phase 4)."""

from __future__ import annotations

import uuid

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.drafting.ai.providers import PROVIDER_KINDS, ProviderProfile
from ui._theme import _t
from ui.drafting.template_ui import _apply_dialog_theme
from ui.helpers import _btn, _lbl
from ui.drafting.icons import themed_icon


class ProviderSettingsDialog(QDialog):
    """Manage local/remote AI profiles, offline mode and connection tests."""

    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self._manager = manager
        self._current_id: str | None = None
        self._profiles = []
        self._loading = False
        self.setWindowTitle("AI Provider Settings")
        self.setMinimumSize(900, 620)
        self._build()
        self.refresh_profiles()
        _apply_dialog_theme(self)

    # -- shell -----------------------------------------------------------

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        top = QHBoxLayout()
        top.addWidget(_lbl("AI profiles", 14, bold=True))
        top.addStretch(1)
        self._offline_cb = QCheckBox("Offline mode (block all remote calls)")
        self._offline_cb.setChecked(self._manager.offline_mode())
        self._offline_cb.toggled.connect(self.set_offline)
        top.addWidget(self._offline_cb)
        outer.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 6, 0)
        lv.setSpacing(6)
        self._profile_list = QListWidget()
        self._profile_list.currentRowChanged.connect(self._on_row_changed)
        lv.addWidget(self._profile_list, 1)
        lbtn = QHBoxLayout()
        for text, slot in (
            ("Add", self._add_clicked),
            ("Duplicate", self._duplicate_clicked),
            ("Delete", self._delete_clicked),
            ("Set Active", self._set_active_clicked),
        ):
            btn = _btn(text, "outline", height=26)
            btn.clicked.connect(slot)
            lbtn.addWidget(btn)
        lv.addLayout(lbtn)
        self._active_lbl = _lbl("", 10, color=_t().text_muted)
        self._active_lbl.setWordWrap(True)
        lv.addWidget(self._active_lbl)
        splitter.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(6, 0, 0, 0)
        rv.setSpacing(6)
        form = QFormLayout()
        self._name_edit = QLineEdit()
        form.addRow("Profile name", self._name_edit)
        self._kind_combo = QComboBox()
        for kind in PROVIDER_KINDS:
            self._kind_combo.addItem(kind, kind)
        form.addRow("Provider kind", self._kind_combo)
        self._base_url_edit = QLineEdit()
        self._base_url_edit.setPlaceholderText(
            "e.g. http://127.0.0.1:11434 (Ollama) or provider base URL")
        form.addRow("Base URL", self._base_url_edit)
        self._model_edit = QLineEdit()
        form.addRow("Model", self._model_edit)
        self._api_key_edit = QLineEdit()
        self._api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._api_key_edit.setPlaceholderText(
            "Stored encrypted in vault — leave blank to keep existing key")
        form.addRow("API key", self._api_key_edit)
        limits = QHBoxLayout()
        self._context_spin = QSpinBox()
        self._context_spin.setRange(256, 1000000)
        self._context_spin.setValue(8192)
        self._output_spin = QSpinBox()
        self._output_spin.setRange(64, 200000)
        self._output_spin.setValue(2048)
        limits.addWidget(QLabel("Context"))
        limits.addWidget(self._context_spin)
        limits.addWidget(QLabel("Output"))
        limits.addWidget(self._output_spin)
        form.addRow("Limits", limits)
        gen = QHBoxLayout()
        self._temp_spin = QDoubleSpinBox()
        self._temp_spin.setRange(0.0, 2.0)
        self._temp_spin.setSingleStep(0.1)
        self._temp_spin.setDecimals(2)
        self._timeout_spin = QDoubleSpinBox()
        self._timeout_spin.setRange(1.0, 600.0)
        self._timeout_spin.setValue(60.0)
        self._retries_spin = QSpinBox()
        self._retries_spin.setRange(0, 10)
        self._retries_spin.setValue(2)
        gen.addWidget(QLabel("Temp"))
        gen.addWidget(self._temp_spin)
        gen.addWidget(QLabel("Timeout"))
        gen.addWidget(self._timeout_spin)
        gen.addWidget(QLabel("Retries"))
        gen.addWidget(self._retries_spin)
        form.addRow("Generation", gen)
        options = QHBoxLayout()
        self._stream_cb = QCheckBox("Stream responses")
        self._fallback_edit = QLineEdit()
        self._fallback_edit.setPlaceholderText("Fallback model (optional)")
        options.addWidget(self._stream_cb)
        options.addWidget(self._fallback_edit, 1)
        form.addRow("Options", options)
        pricing = QHBoxLayout()
        self._input_cost_edit = QLineEdit()
        self._input_cost_edit.setPlaceholderText("Input / million")
        self._output_cost_edit = QLineEdit()
        self._output_cost_edit.setPlaceholderText("Output / million")
        self._currency_edit = QLineEdit("USD")
        self._currency_edit.setMaximumWidth(70)
        pricing.addWidget(self._input_cost_edit)
        pricing.addWidget(self._output_cost_edit)
        pricing.addWidget(self._currency_edit)
        form.addRow("Pricing (optional)", pricing)
        rv.addLayout(form)

        self._caps_label = _lbl("", 10, color=_t().text_muted)
        self._caps_label.setWordWrap(True)
        rv.addWidget(self._caps_label)
        self._status_lbl = _lbl("", 10, color=_t().text_muted)
        self._status_lbl.setWordWrap(True)
        rv.addWidget(self._status_lbl)

        btns = QHBoxLayout()
        save_btn = _btn("Save Profile", "primary", height=30, icon=themed_icon("save", "primary"))
        save_btn.clicked.connect(self.save_current_profile)
        btns.addWidget(save_btn)
        test_btn = _btn("Test Connection", "outline", height=30, icon=themed_icon("refresh"))
        test_btn.clicked.connect(lambda: self.test_selected())
        btns.addWidget(test_btn)
        btns.addStretch(1)
        close_btn = _btn("Close", "secondary", height=30, icon=themed_icon("close", "secondary"))
        close_btn.clicked.connect(self.accept)
        btns.addWidget(close_btn)
        rv.addLayout(btns)
        splitter.addWidget(right)
        splitter.setSizes([300, 560])
        outer.addWidget(splitter, 1)

    # -- profile list ----------------------------------------------------

    def refresh_profiles(self, select_id: str | None = None):
        self._loading = True
        try:
            self._profiles = self._manager.profiles()
            current = select_id or self._current_id
            self._profile_list.clear()
            selected_row = 0
            for row, profile in enumerate(self._profiles):
                local = "Local" if self._manager.is_local(profile) else "Remote"
                item = QListWidgetItem(
                    f"{profile.name} · {profile.kind} · {profile.model} · {local}")
                item.setData(Qt.ItemDataRole.UserRole, profile.id)
                self._profile_list.addItem(item)
                if profile.id == current:
                    selected_row = row
            if self._profiles:
                self._profile_list.setCurrentRow(selected_row)
            else:
                self._current_id = None
            active = self._manager.active_profile()
            chat_profile = self._manager.task_profile("chat")
            self._active_lbl.setText(
                f"Active: {active.name if active else '—'} · "
                f"Chat agent: {chat_profile.name if chat_profile else '—'}")
        finally:
            self._loading = False
        if self._profiles:
            self._on_row_changed(selected_row)

    def _on_row_changed(self, row: int):
        if self._loading or row < 0 or row >= len(self._profiles):
            return
        profile = self._profiles[row]
        self._current_id = profile.id
        self._load_form(profile)

    def _load_form(self, profile: ProviderProfile):
        self._loading = True
        try:
            self._name_edit.setText(profile.name)
            idx = self._kind_combo.findData(profile.kind)
            if idx >= 0:
                self._kind_combo.setCurrentIndex(idx)
            self._base_url_edit.setText(profile.base_url or "")
            self._model_edit.setText(profile.model or "")
            self._api_key_edit.setText("")
            self._api_key_edit.setPlaceholderText(
                "Stored encrypted in vault — leave blank to keep existing key"
                if profile.api_key else "API key (optional for local models)")
            self._context_spin.setValue(int(profile.context_limit or 8192))
            self._output_spin.setValue(int(profile.output_limit or 2048))
            self._temp_spin.setValue(float(profile.temperature or 0.0))
            self._timeout_spin.setValue(float(profile.timeout or 60.0))
            self._retries_spin.setValue(int(profile.retries or 0))
            self._stream_cb.setChecked(bool(profile.stream))
            self._fallback_edit.setText(profile.fallback_model or "")
            self._input_cost_edit.setText(
                "" if profile.input_cost_per_million is None
                else str(profile.input_cost_per_million))
            self._output_cost_edit.setText(
                "" if profile.output_cost_per_million is None
                else str(profile.output_cost_per_million))
            self._currency_edit.setText(profile.currency or "USD")
            caps = self._manager.capabilities(profile)
            caps_bits = [
                f"{k}: {'yes' if caps.get(k) else 'no'}"
                for k in ("local", "streaming", "vision", "embeddings", "tools")
            ]
            caps_bits.append(f"context {caps.get('context_limit', profile.context_limit)}")
            self._caps_label.setText(
                "Capabilities: " + " · ".join(caps_bits)
                + f" · key stored: {'yes' if caps.get('has_api_key') else 'no'}")
        finally:
            self._loading = False

    # -- programmatic helpers --------------------------------------------

    def profiles(self):
        return list(self._manager.profiles())

    def select_profile(self, profile_id: str) -> bool:
        for row in range(self._profile_list.count()):
            item = self._profile_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == profile_id:
                self._profile_list.setCurrentRow(row)
                self._on_row_changed(row)
                return True
        return False

    def set_form(self, **fields):
        mapping = {
            "name": self._name_edit, "base_url": self._base_url_edit,
            "model": self._model_edit, "api_key": self._api_key_edit,
            "fallback_model": self._fallback_edit,
            "currency": self._currency_edit,
            "input_cost": self._input_cost_edit,
            "output_cost": self._output_cost_edit,
        }
        for key, value in fields.items():
            if key in mapping:
                mapping[key].setText("" if value is None else str(value))
            elif key == "kind":
                idx = self._kind_combo.findData(str(value))
                if idx >= 0:
                    self._kind_combo.setCurrentIndex(idx)
            elif key == "context_limit":
                self._context_spin.setValue(int(value))
            elif key == "output_limit":
                self._output_spin.setValue(int(value))
            elif key == "temperature":
                self._temp_spin.setValue(float(value))
            elif key == "timeout":
                self._timeout_spin.setValue(float(value))
            elif key == "retries":
                self._retries_spin.setValue(int(value))
            elif key == "stream":
                self._stream_cb.setChecked(bool(value))

    def _profile_from_form(self) -> ProviderProfile:
        def _float_or_none(text: str):
            text = (text or "").strip()
            if not text:
                return None
            try:
                return float(text)
            except ValueError:
                return None

        return ProviderProfile(
            id=self._current_id or f"profile-{uuid.uuid4().hex[:10]}",
            name=self._name_edit.text().strip() or "Sample Profile",
            kind=self._kind_combo.currentData() or "ollama",
            base_url=self._base_url_edit.text().strip(),
            model=self._model_edit.text().strip(),
            api_key=self._api_key_edit.text().strip() or None,
            context_limit=self._context_spin.value(),
            output_limit=self._output_spin.value(),
            temperature=self._temp_spin.value(),
            timeout=self._timeout_spin.value(),
            retries=self._retries_spin.value(),
            stream=self._stream_cb.isChecked(),
            fallback_model=self._fallback_edit.text().strip() or None,
            input_cost_per_million=_float_or_none(
                self._input_cost_edit.text()),
            output_cost_per_million=_float_or_none(
                self._output_cost_edit.text()),
            currency=self._currency_edit.text().strip() or "USD",
        )

    def save_current_profile(self, clear_key: bool = False):
        try:
            profile = self._profile_from_form()
            saved = self._manager.save_profile(profile, clear_key=clear_key)
        except Exception as exc:
            self._status_lbl.setText(f"Could not save profile: {exc}")
            return None
        self._current_id = saved.id
        self._status_lbl.setText(f"Saved profile “{saved.name}” (key encrypted in vault).")
        self.refresh_profiles(select_id=saved.id)
        return saved

    def _add_clicked(self):
        self._current_id = None
        self._name_edit.setText("New Profile")
        self._kind_combo.setCurrentIndex(0)
        self._base_url_edit.setText("http://127.0.0.1:11434")
        self._model_edit.setText("")
        self._api_key_edit.setText("")
        self._base_url_edit.setFocus()

    def add_profile(self, profile: ProviderProfile, *, clear_key: bool = False):
        saved = self._manager.save_profile(profile, clear_key=clear_key)
        self._current_id = saved.id
        self.refresh_profiles(select_id=saved.id)
        return saved

    def duplicate_selected(self, new_name: str | None = None):
        if not self._current_id:
            return None
        try:
            dup = self._manager.duplicate_profile(self._current_id, new_name)
        except Exception as exc:
            self._status_lbl.setText(str(exc))
            return None
        self.refresh_profiles(select_id=dup.id)
        return dup

    def _duplicate_clicked(self):
        self.duplicate_selected()

    def delete_selected(self) -> bool:
        if not self._current_id:
            return False
        ok = self._manager.delete_profile(self._current_id)
        if ok:
            self._current_id = None
            self.refresh_profiles()
            self._status_lbl.setText("Profile deleted.")
        else:
            self._status_lbl.setText("This profile cannot be deleted.")
        return ok

    def _delete_clicked(self):
        if not self._current_id:
            return
        answer = QMessageBox.question(
            self, "Delete profile", "Delete the selected AI profile?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer == QMessageBox.StandardButton.Yes:
            self.delete_selected()

    def set_active_selected(self) -> bool:
        if not self._current_id:
            return False
        ok = self._manager.set_active_profile(self._current_id)
        self._manager.set_task_profile("chat", self._current_id)
        self.refresh_profiles(select_id=self._current_id)
        return ok

    def _set_active_clicked(self):
        self.set_active_selected()

    def set_offline(self, enabled: bool):
        if hasattr(self, "_offline_cb") and \
                self._offline_cb.isChecked() != bool(enabled):
            self._loading = True
            self._offline_cb.setChecked(bool(enabled))
            self._loading = False
        self._manager.set_offline_mode(bool(enabled))

    def offline(self) -> bool:
        return self._manager.offline_mode()

    def test_selected(self, *, transport=None, session=None, timeout=None):
        try:
            profile = self._profile_from_form()
            existing = self._manager.get(profile.id)
            if profile.api_key is None and existing is not None:
                from dataclasses import replace
                profile = replace(profile, api_key=existing.api_key)
            result = self._manager.test_connection(
                profile, transport=transport, session=session, timeout=timeout)
        except Exception as exc:
            self._status_lbl.setText(f"Connection test failed: {exc}")
            return None
        if result.ok:
            self._status_lbl.setText(
                f"Connection OK · {result.model or profile.model} · "
                f"{result.latency_ms:.0f} ms")
        else:
            self._status_lbl.setText(f"Connection test: {result.error}")
        return result

    def capabilities_text(self) -> str:
        return self._caps_label.text()

    def repaint_theme(self, t=None):
        _apply_dialog_theme(self, t)
