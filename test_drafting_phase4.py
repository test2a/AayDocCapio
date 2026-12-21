"""F-131 Phase 4 — shell/UI integration: grounded assistant, consent, offline, audit."""

from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
pytest.importorskip("pymupdf")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.drafting.ai.chat import load_case_chunks  # noqa: E402
from core.drafting.ai.grounding import REFUSAL_TEXT  # noqa: E402
from core.drafting.ai.providers import ProviderProfile  # noqa: E402

CLIENTS = [{"pan": "AABCP1234F", "name": "Sample Client"}]
SECRET = "test-secret-key-do-not-leak-321"


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _make_pdf(path, text="Notice u/s 143(3) Sample Client AABCP1234F"):
    import pymupdf
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), text, fontsize=12)
        doc.save(str(path))
    finally:
        doc.close()
    return str(path)


def _make_it_tree(tmp_path):
    root = tmp_path / "downloads"
    base = (root / "AABCP1234F-Sample Client" / "AY_2025_26"
            / "e-Proceedings" / "01-Assessment Proceeding u_s 143(3)")
    notice_rel = "notice-01/notice_143(3)_01102026.pdf"
    _make_pdf(base / notice_rel,
              "Notice u/s 143(3) Sample Client AABCP1234F")
    meta = {
        "proceeding": {
            "name": "Assessment Proceeding u/s 143(3)",
            "ay": "2025-26", "status": "Open",
        },
        "downloaded_at": "2026-10-02 10:00:00",
        "notices": [{
            "index": 1, "ref_id": "REF-001",
            "description": "Notice u/s 143(3)",
            "issued_on": "01-Oct-2026", "response_due": "15-Oct-2026",
            "responded": False, "section": "143(3)", "viewed_by_ao": "",
            "is_order": False, "files": [notice_rel], "response_files": [],
        }],
        "orders": [], "hearings": [],
    }
    (base / "_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return str(root)


def _open_drafting(tmp_path):
    from vault import VaultManager
    from ui.litigation.page import LitigationPage
    root = _make_it_tree(tmp_path)
    vault = VaultManager(vault_path=str(tmp_path / "tax_vault.json"))
    vault.update_setting("download_root_dir", root)
    page = LitigationPage(vault, lambda: list(CLIENTS))
    page._switch(6)
    drafting = page._drafting
    drafting.on_shown()
    return page, drafting, vault


class FakeResponse:
    def __init__(self, status_code=200, json_data=None):
        self.status_code = status_code
        self._json_data = json_data
        self.text = json.dumps(json_data or {})

    def json(self):
        return self._json_data

    def close(self):
        pass


class RouterTransport:
    """Returns Ollama or OpenAI payloads depending on the target URL."""

    def __init__(self, content):
        self.content = content
        self.calls = []

    def __call__(self, method, url, **kwargs):
        self.calls.append({"url": url, "body": kwargs.get("json")})
        if "11434" in url:
            return FakeResponse(200, {
                "model": "sample-local-model",
                "message": {"content": self.content},
                "done": True,
                "prompt_eval_count": 10, "eval_count": 5,
            })
        return FakeResponse(200, {
            "model": "sample-remote-model",
            "choices": [{"message": {"content": self.content},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5,
                      "total_tokens": 15},
        })


def test_grounded_assistant_panel_ask_sources_audit_and_theme(qapp, tmp_path):
    from themes import get_theme
    from ui.drafting.ai_chat import AuditLogDialog

    _page, drafting, _vault = _open_drafting(tmp_path)
    try:
        draft = drafting.new_draft("Assistant Draft")
        assert draft
        case_uid = drafting.current_case().uid
        selected_ids = set(drafting.source_document_ids())
        chunks = load_case_chunks(drafting._store(), case_uid,
                                  drafting.documents(), selected_ids)
        assert chunks
        chunk = next(c for c in chunks if "Notice" in c.text)
        quote = chunk.text.strip()[:28]
        answer_text = f"{chunk.text.strip()} [[chunk:{chunk.chunk_id}|quote:{quote}]]."
        transport = RouterTransport(answer_text)
        drafting._ai_transport = transport

        panel = drafting.assistant_panel()
        panel.refresh_profiles()
        panel.refresh_context()
        assert panel.selected_profile().id == "local-ollama"
        assert "Local" in panel.badge_text() or "Offline" in panel.badge_text()
        assert "1 source document" in panel._source_lbl.text() or \
            "source document" in panel._source_lbl.text()

        answer = panel.ask_sync("What is this notice about?")
        assert answer is not None and answer.status == "answered"
        assert answer.citations and answer.citations[0]["doc_id"] == chunk.doc_id
        assert panel.sources()
        assert chunk.text.strip()[:20] in panel.transcript_text()
        assert len(panel.messages()) == 2
        assert len(transport.calls) == 1

        # Source pane opens the exact document page with highlight in viewer.
        cit = answer.citations[0]
        panel.open_source(0)
        assert drafting._right_tabs.currentWidget() is drafting._viewer
        assert drafting._viewer.current_path == next(
            d["path"] for d in drafting.documents()
            if d["id"] == cit["doc_id"])
        assert drafting._viewer.page == cit["page"]
        assert drafting._viewer._highlight == cit["bbox"]
        assert not drafting._viewer._canvas.pixmap().isNull()

        # Audit log persisted and viewable.
        rows = drafting.ai_audit_log()
        assert rows
        entry = rows[0]["meta"]["audit_entry"]
        assert entry["provider"] == "ollama"
        assert entry["document_ids"] and entry["chunk_ids"]
        assert entry["citations"]
        dlg = AuditLogDialog(drafting._store(), case_uid=case_uid,
                             draft_id=draft["id"], parent=drafting)
        assert len(dlg.entries()) >= 1
        assert SECRET not in json.dumps(rows)
        dlg.repaint_theme(get_theme("dark"))
        dlg.accept()

        # Theme repaint of panel.
        panel.repaint_theme(get_theme("dark"))
        panel.repaint_theme(get_theme("light"))

        # Clear chat resets transcript/sources.
        panel.clear_chat()
        assert panel.messages() == [] and panel.sources() == []
        assert panel.last_answer() is None
    finally:
        drafting.close_store()


def test_cloud_consent_gate_offline_mode_and_badge(qapp, tmp_path):
    from core.drafting.ai.providers import ProviderProfile
    _page, drafting, vault = _open_drafting(tmp_path)
    try:
        drafting.new_draft("Consent Draft")
        manager = drafting.profile_manager()
        remote = manager.save_profile(ProviderProfile(
            id="remote-openai", name="Remote OpenAI", kind="openai",
            base_url="https://api.example.invalid/v1", model="sample-remote-model",
            api_key=SECRET, timeout=5, retries=0))
        case_uid = drafting.current_case().uid
        selected_ids = set(drafting.source_document_ids())
        chunks = load_case_chunks(drafting._store(), case_uid,
                                  drafting.documents(), selected_ids)
        chunk = next(c for c in chunks if "Notice" in c.text)
        quote = chunk.text.strip()[:28]
        answer_text = f"{chunk.text.strip()} [[chunk:{chunk.chunk_id}|quote:{quote}]]."
        transport = RouterTransport(answer_text)
        drafting._ai_transport = transport

        # Direct remote ask without consent -> blocked, no HTTP call.
        ans = drafting.ask_assistant(
            "What is this notice about?", profile=remote, transport=transport)
        assert ans.status == "consent_required"
        assert transport.calls == []
        assert drafting.has_cloud_consent(remote) is False
        assert SECRET not in (tmp_path / "tax_vault.json").read_text(
            encoding="utf-8")

        # Panel flow: consent handler grants consent then retries.
        panel = drafting.assistant_panel()
        panel.refresh_profiles()
        idx = panel._profile_combo.findData("remote-openai")
        assert idx >= 0
        panel._profile_combo.setCurrentIndex(idx)
        consent_prompts = []

        def handler(profile):
            consent_prompts.append(profile.id)
            return bool(drafting.grant_cloud_consent(profile))

        panel._consent_handler = handler
        panel.refresh_context()
        answer = panel.ask_sync("What is this notice about?")
        assert consent_prompts == ["remote-openai"]
        assert answer.status == "answered"
        assert len(transport.calls) == 1
        assert drafting.has_cloud_consent(remote) is True
        assert answer.consent is True
        rows = drafting.ai_audit_log()
        assert any(r["meta"]["audit_entry"].get("consent") is True
                   for r in rows)
        assert SECRET not in json.dumps(rows)

        # Revoke -> direct ask blocked again, no extra call.
        drafting.revoke_cloud_consent(remote)
        assert drafting.has_cloud_consent(remote) is False
        calls_before = len(transport.calls)
        blocked = drafting.ask_assistant(
            "Question", profile=remote, transport=transport)
        assert blocked.status == "consent_required"
        assert len(transport.calls) == calls_before

        # Offline mode: badge changes, remote blocked even with consent=True.
        manager.set_offline_mode(True)
        panel.refresh_profiles()
        panel.refresh_context()
        assert "Offline" in panel.badge_text()
        offline_ans = drafting.ask_assistant(
            "Question", profile=remote, transport=transport, allow_cloud=True)
        assert offline_ans.status == "offline_refused"
        assert len(transport.calls) == calls_before
        # Local model still answers while offline.
        local = manager.get("local-ollama")
        panel._profile_combo.setCurrentIndex(
            panel._profile_combo.findData("local-ollama"))
        panel._consent_handler = lambda profile: False
        local_ans = panel.ask_sync("What is this notice about?")
        assert local_ans.status == "answered"
        assert len(transport.calls) == calls_before + 1
        manager.set_offline_mode(False)
        panel.refresh_profiles()
        assert "Local" in panel.badge_text()
    finally:
        drafting.close_store()


def test_cloud_consent_dialog_and_empty_sources_refusal(qapp, tmp_path):
    from ui.drafting.ai_chat import CloudConsentDialog
    _page, drafting, _vault = _open_drafting(tmp_path)
    try:
        drafting.new_draft("No Sources Draft")
        panel = drafting.assistant_panel()
        panel.refresh_profiles()
        panel.refresh_context()
        remote = ProviderProfile(
            id="remote-x", name="Sample Remote", kind="anthropic",
            base_url="https://api.example.invalid", model="sample-claude")
        dlg = CloudConsentDialog(remote, 3)
        text = dlg.message_text()
        assert "3 source document" in text
        assert "Sample Remote" in text and "sample-claude" in text
        assert "leave this machine" in text
        assert dlg.allowed is False
        dlg.allow()
        assert dlg.allowed is True

        # Unselect all docs -> assistant refuses without any provider call.
        for doc_id in list(drafting.source_document_ids()):
            drafting.set_source_document_used(doc_id, False)
        panel.refresh_context()
        drafting._ai_transport = RouterTransport("should not be called")
        ans = panel.ask_sync("Anything in the selected documents?")
        assert ans.status == "not_found"
        assert ans.answer_text == REFUSAL_TEXT
        assert drafting._ai_transport.calls == []
    finally:
        drafting.close_store()
