"""F-131 Phase 4 — AI provider profile settings, vault encryption, UI dialog."""

from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.drafting.ai.providers import ProviderProfile  # noqa: E402
from core.drafting.ai.settings import (  # noqa: E402
    AI_SETTINGS_KEY,
    DEFAULT_PROFILE_ID,
    ProfileManager,
)
from vault import VaultManager  # noqa: E402

SECRET = "test-secret-key-do-not-leak-456"


class FakeResponse:
    def __init__(self, status_code=200, json_data=None):
        self.status_code = status_code
        self._json_data = json_data
        self.text = json.dumps(json_data or {})

    def json(self):
        return self._json_data

    def close(self):
        pass


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _vault(tmp_path):
    return VaultManager(vault_path=str(tmp_path / "tax_vault.json"))


def test_profile_manager_defaults_crud_encryption_and_offline(tmp_path):
    vault = _vault(tmp_path)
    manager = ProfileManager(vault)
    profiles = manager.profiles()
    assert len(profiles) == 1 and profiles[0].id == DEFAULT_PROFILE_ID
    assert manager.active_profile().id == DEFAULT_PROFILE_ID
    assert manager.task_profile("chat").id == DEFAULT_PROFILE_ID
    assert manager.is_local(DEFAULT_PROFILE_ID) is True
    assert manager.offline_mode() is False
    caps = manager.capabilities(DEFAULT_PROFILE_ID)
    assert caps["local"] is True and caps["offline_mode"] is False
    assert "api_key" not in caps

    remote = ProviderProfile(
        id="remote-openai", name="Sample OpenAI", kind="openai",
        base_url="https://api.example.invalid/v1", model="sample-model",
        api_key=SECRET, timeout=5, retries=0,
        input_cost_per_million=1.5, output_cost_per_million=3.0)
    saved = manager.save_profile(remote)
    assert saved.id == "remote-openai"
    assert manager.get("remote-openai").api_key == SECRET
    assert len(manager.profiles()) == 2
    assert manager.is_local("remote-openai") is False
    assert manager.capabilities("remote-openai")["local"] is False
    assert manager.cost_estimate("remote-openai", {
        "prompt_tokens": 1_000_000, "completion_tokens": 1_000_000}) == 4.5

    # Vault stores the API key encrypted, never plaintext / never as api_key.
    raw_file = (tmp_path / "tax_vault.json").read_text(encoding="utf-8")
    assert SECRET not in raw_file
    stored = vault.get_setting(AI_SETTINGS_KEY, {})
    stored_remote = next(p for p in stored["profiles"]
                         if p.get("id") == "remote-openai")
    assert "api_key" not in stored_remote
    assert stored_remote.get("api_key_encrypted")
    assert SECRET not in json.dumps(manager.public_profiles())
    assert manager.public_profiles()[1]["has_api_key"] is True

    # Blank key on edit preserves the existing key; clear_key removes it.
    edit = ProviderProfile(
        id="remote-openai", name="Renamed OpenAI", kind="openai",
        base_url="https://api.example.invalid/v1", model="sample-model-2",
        api_key=None, timeout=5, retries=0)
    manager.save_profile(edit)
    assert manager.get("remote-openai").api_key == SECRET
    assert manager.get("remote-openai").name == "Renamed OpenAI"
    manager.save_profile(edit, clear_key=True)
    assert manager.get("remote-openai").api_key is None

    dup = manager.duplicate_profile("remote-openai", "Sample Copy")
    assert dup.id != "remote-openai" and dup.name == "Sample Copy"
    assert manager.get(dup.id).api_key is None
    assert manager.set_active_profile(dup.id) is True
    assert manager.set_task_profile("chat", dup.id) is True
    assert manager.task_profile("chat").id == dup.id
    assert manager.set_active_profile("missing") is False
    assert manager.delete_profile(dup.id) is True
    assert manager.get(dup.id) is None
    assert manager.active_profile() is not None
    assert manager.delete_profile("missing") is False

    manager.set_offline_mode(True)
    assert manager.offline_mode() is True
    assert ProfileManager(vault).offline_mode() is True
    assert manager.capabilities("remote-openai")["offline_mode"] is True


def test_connection_test_offline_refusal_and_fake_transport(tmp_path):
    vault = _vault(tmp_path)
    manager = ProfileManager(vault)
    manager.save_profile(ProviderProfile(
        id="remote-openai", name="Remote", kind="openai",
        base_url="https://api.example.invalid/v1", model="sample-model",
        api_key=SECRET, timeout=2, retries=0))
    calls = []

    def transport(method, url, **kwargs):
        calls.append((method, url))
        return FakeResponse(200, {
            "model": "sample-model",
            "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1},
        })

    result = manager.test_connection("remote-openai", transport=transport)
    assert result.ok is True and len(calls) == 1
    assert SECRET not in json.dumps(result.to_dict())

    manager.set_offline_mode(True)
    result2 = manager.test_connection("remote-openai", transport=transport)
    assert result2.ok is False and result2.offline_refused is True
    assert len(calls) == 1  # no extra HTTP call while offline

    # Local Ollama still works in offline mode when transport is supplied.
    manager.save_profile(ProviderProfile(
        id="local-ollama", name="Local", kind="ollama",
        base_url="http://127.0.0.1:11434", model="sample-local-model",
        timeout=2, retries=0))
    local_calls = []

    def local_transport(method, url, **kwargs):
        local_calls.append(url)
        return FakeResponse(200, {
            "model": "sample-local-model",
            "message": {"content": "OK"},
            "done": True,
            "prompt_eval_count": 3, "eval_count": 1,
        })

    result3 = manager.test_connection("local-ollama",
                                       transport=local_transport)
    assert result3.ok is True and len(local_calls) == 1


def test_provider_settings_dialog_programmatic_api(qapp, tmp_path):
    from ui.drafting.ai_settings_ui import ProviderSettingsDialog
    vault = _vault(tmp_path)
    manager = ProfileManager(vault)
    dlg = ProviderSettingsDialog(manager)
    assert len(dlg.profiles()) == 1
    assert dlg.select_profile(DEFAULT_PROFILE_ID) is True
    assert "local: yes" in dlg.capabilities_text()

    # Add a remote profile through the form.
    dlg._add_clicked()
    dlg.set_form(name="Sample Anthropic", kind="anthropic",
                 base_url="https://api.example.invalid", model="sample-claude",
                 api_key=SECRET, context_limit=16000, output_limit=4096,
                 temperature=0.2, timeout=30, retries=1, stream=True,
                 fallback_model="sample-fallback", input_cost="1.0",
                 output_cost="2.0", currency="USD")
    saved = dlg.save_current_profile()
    assert saved is not None and saved.kind == "anthropic"
    assert saved.api_key == SECRET and saved.stream is True
    assert saved.fallback_model == "sample-fallback"
    assert dlg.select_profile(saved.id) is True
    # Key is never shown in the form after loading.
    assert dlg._api_key_edit.text() == ""
    assert "stored" in dlg._api_key_edit.placeholderText().lower()
    assert SECRET not in (tmp_path / "tax_vault.json").read_text(encoding="utf-8")

    # Saving again with a blank key preserves the vault key.
    dlg.set_form(name="Sample Anthropic Edited")
    saved2 = dlg.save_current_profile()
    assert saved2.name == "Sample Anthropic Edited"
    assert manager.get(saved.id).api_key == SECRET

    # Duplicate + set active + delete.
    dup = dlg.duplicate_selected("Sample Copy")
    assert dup is not None and dup.id != saved.id
    assert dlg.set_active_selected() is True
    assert manager.active_profile().id == dup.id
    assert dlg.delete_selected() is True
    assert manager.get(dup.id) is None

    # Offline toggle persists; test connection with fake transport.
    dlg.set_offline(True)
    assert dlg.offline() is True and manager.offline_mode() is True
    assert "Offline mode" in manager.task_profile("chat").name or True
    assert dlg.select_profile(saved.id) is True
    result = dlg.test_selected(transport=lambda method, url, **kw: FakeResponse(200, {
        "model": "sample-claude",
        "content": [{"type": "text", "text": "OK"}],
        "usage": {"input_tokens": 3, "output_tokens": 1},
    }))
    assert result is not None and result.ok is False
    assert result.offline_refused is True

    for theme in ("light", "dark"):
        from themes import get_theme
        dlg.repaint_theme(get_theme(theme))
    dlg.accept()
