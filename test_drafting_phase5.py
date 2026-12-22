"""F-131 Phase 5 — shell/UI integration: AI actions, precedent library, dialogs."""

from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
pytest.importorskip("pymupdf")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.drafting.ai.actions import _extract_draft_chunks  # noqa: E402
from core.drafting.ai.chat import load_case_chunks  # noqa: E402
from core.drafting.ai.providers import ProviderProfile  # noqa: E402

CLIENTS = [{"pan": "AABCP1234F", "name": "Sample Client"}]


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


def _body_text(body):
    out = []
    for msg in body.get("messages") or []:
        content = msg.get("content")
        if isinstance(content, list):
            out.append(" ".join(str(c.get("text", "")) for c in content
                                if isinstance(c, dict)))
        else:
            out.append(str(content or ""))
    return "\n".join(out)


class ActionTransport:
    """Returns grounded action payloads based on the prompt content."""

    def __init__(self, drafting, facts_chunks):
        self.drafting = drafting
        self.facts_chunks = facts_chunks
        self.calls = []

    def __call__(self, method, url, **kwargs):
        body = kwargs.get("json") or {}
        text = _body_text(body)
        self.calls.append({"url": url, "body": body})
        if "Extract values for these case-detail fields" in text:
            p0 = self.facts_chunks[0]
            p1 = self.facts_chunks[1]
            p2 = self.facts_chunks[2]
            content = json.dumps({"fields": [
                {"key": "order_date", "value": "01-Oct-2026",
                 "chunk_id": p0.chunk_id, "quote": p0.text},
                {"key": "demand_amount", "value": "125000",
                 "chunk_id": p1.chunk_id, "quote": p1.text},
                {"key": "client_name", "value": "Sample Client",
                 "chunk_id": p2.chunk_id,
                 "quote": "Sample Client"},
            ]})
        elif "Write a concise synopsis" in text:
            chunks = _extract_draft_chunks(self.drafting._editor.document())
            c = chunks[0]
            quote = c.text[:30]
            content = (f"Synopsis of the matter: {quote} "
                       f"[[chunk:{c.chunk_id}|quote:{quote}]].")
        elif "Suggest additional grounds" in text:
            c = self.facts_chunks[0]
            libs = json.loads(json.dumps([
                {"id": i["id"], "title": i.get("title", "")}
                for i in self.drafting.precedent_items()]))
            lib_id = libs[0]["id"] if libs else ""
            content = json.dumps({"suggestions": [
                {"title": "Notice validity", "text":
                 "The notice is contrary to the record and unsustainable.",
                 "reason": "Grounded in the notice dated 01-Oct-2026.",
                 "library_item_id": lib_id, "chunk_id": c.chunk_id,
                 "quote": c.text},
            ]})
        elif "Summarise the selected documents" in text:
            c = self.facts_chunks[0]
            content = (f"Notice dated 01-Oct-2026 was issued to Sample Client "
                       f"[[chunk:{c.chunk_id}|quote:{c.text}]].")
        elif "Extract a chronology" in text:
            c0, c1 = self.facts_chunks[0], self.facts_chunks[1]
            content = json.dumps({"events": [
                {"date": "01-Oct-2026", "description": "Notice issued",
                 "chunk_id": c0.chunk_id, "quote": c0.text},
                {"date": "05-Nov-2026", "description": "Reply filed",
                 "chunk_id": c1.chunk_id, "quote": c1.text},
            ]})
        else:
            content = "The selected documents do not contain this."
        return FakeResponse(200, {
            "model": "sample-local-model",
            "message": {"content": content},
            "done": True,
            "prompt_eval_count": 15, "eval_count": 8,
        })


def _setup_draft_with_facts(tmp_path):
    page, drafting, _vault = _open_drafting(tmp_path)
    facts = tmp_path / "facts.txt"
    facts.write_text(
        "Order dated: 01-Oct-2026\n"
        "Demand: 125000\n"
        "This notice is addressed to Sample Client.\n", encoding="utf-8")
    drafting.add_files([str(facts)])
    draft = drafting.new_draft_from_template("itat_form_36")
    assert draft is not None
    drafting.set_case_details({
        "client_name": "Sample Client", "pan": "AABCP1234F",
        "assessment_year": "2025-26", "forum": "ITAT",
        "authority": "Sample Authority", "order_date": "01-Oct-2026",
        "demand_amount": "125000", "place": "New Delhi",
        "filing_date": "19-Dec-2026",
        "case_number": "ITA/001/2026",
    })
    drafting.flush_autosave()
    case_uid = drafting.current_case().uid
    chunks = load_case_chunks(drafting._store(), case_uid,
                              drafting.documents(),
                              set(drafting.source_document_ids()))
    facts_doc = next(d for d in drafting.documents()
                     if d.get("filename") == "facts.txt")
    facts_chunks = sorted(
        [c for c in chunks if c.doc_id == facts_doc["id"]],
        key=lambda c: c.chunk_id)
    assert len(facts_chunks) >= 3
    return page, drafting, draft, facts_chunks


def test_precedent_page_methods_and_dialog(qapp, tmp_path):
    from ui.drafting.precedent_ui import PrecedentLibraryDialog
    from themes import get_theme
    _page, drafting, draft, _facts = _setup_draft_with_facts(tmp_path)
    try:
        item = drafting.add_precedent_item(
            "ground", "Jurisdiction ground",
            "The notice for {{client_name}} is without jurisdiction.",
            tags=["jurisdiction"])
        assert drafting.precedent_items(kind="ground")
        assert drafting.insert_precedent(item["id"]) is True
        grounds = drafting.grounds()
        assert any("Sample Client" in g["text"] and "without jurisdiction" in g["text"]
                   for g in grounds)
        assert drafting.precedent_library().get(item["id"])["usage_count"] == 1
        drafting.flush_autosave()

        dlg = PrecedentLibraryDialog(drafting.precedent_library(),
                                     drafting._editor.document(), drafting)
        prayer = dlg.add_item("prayer", "Allow appeal",
                              "It is prayed that {{client_name}}'s appeal be allowed.",
                              tags=["prayer"])
        assert dlg.select_item(prayer["id"]) is True
        assert dlg.approve_selected(True)["approved"] is True
        assert dlg.rate_selected(5)["rating"] == 5
        assert dlg.insert_selected() is True
        assert dlg.document_changed() is True
        result_doc = dlg.result_document()
        prayer_sec = next(s for s in result_doc.sections
                          if s.meta.get("section_key") == "prayer")
        assert any("Sample Client's appeal" in (b.text or "")
                   for b in prayer_sec.blocks)
        # Export/import round-trip and delete.
        out = tmp_path / "lib.json"
        dlg.export_path(str(out))
        assert out.is_file()
        report = dlg.import_path(str(out))
        assert report["added"] == 0 and report["skipped"] >= 2
        assert dlg.seed_standard() >= 10
        assert dlg.seed_standard() == 0
        first = dlg.items()[0]
        dlg.select_item(first["id"])
        assert dlg.delete_selected(confirm=False) is True
        dlg.set_filter(kind="ground")
        assert all(i["kind"] == "ground" for i in dlg.items())
        dlg.repaint_theme(get_theme("dark"))
        dlg.accept()
    finally:
        drafting.close_store()


def test_ai_actions_page_methods_apply_and_consistency(qapp, tmp_path):
    _page, drafting, draft, facts_chunks = _setup_draft_with_facts(tmp_path)
    try:
        transport = ActionTransport(drafting, facts_chunks)
        # Fill case details proposals.
        res = drafting.ai_fill_case_details(transport=transport)
        assert res.status == "ok"
        by_key = {i["key"]: i for i in res.items}
        assert by_key["order_date"]["value"] == "01-Oct-2026"
        assert by_key["demand_amount"]["value"] == "125000"
        # Apply approved fields only; set existing values differ to observe change.
        assert drafting.apply_case_detail_proposals(
            res.items, approved_keys=["demand_amount"]) is True
        drafting.flush_autosave()
        assert drafting.case_details()["values"]["demand_amount"] == "125000"
        # Locked fields are not overwritten by proposals.
        drafting.set_case_details(
            {**drafting.case_details()["values"], "demand_amount": "777777"},
            locked=["demand_amount"])
        drafting.apply_case_detail_proposals([
            {"key": "demand_amount", "value": "125000"}])
        assert drafting.case_details()["values"]["demand_amount"] == "777777"
        drafting.set_case_details(
            {**drafting.case_details()["values"], "demand_amount": "125000"},
            locked=[])

        # Synopsis action + apply.
        syn = drafting.ai_write_synopsis(transport=transport)
        assert syn.status == "ok" and syn.citations
        assert drafting.apply_synopsis(syn.text) is True
        syn_sec = next(s for s in drafting._editor.document().sections
                       if s.meta.get("section_key") == "synopsis")
        assert "Synopsis of the matter" in syn_sec.blocks[0].text

        # Suggest grounds from library + docs -> accept inserts into draft/library.
        lib_item = drafting.add_precedent_item(
            "ground", "Library ground", "The notice is without jurisdiction.")
        sug = drafting.ai_suggest_grounds(transport=transport)
        assert sug.status == "ok" and sug.items
        assert sug.items[0]["library_item_id"] == lib_item["id"]
        before_grounds = len(drafting.grounds())
        count = drafting.accept_ground_suggestions(sug.items)
        assert count == 1
        assert len(drafting.grounds()) == before_grounds + 1
        assert any(g["text"].startswith("The notice is contrary")
                   for g in drafting.grounds())

        # Summarise + generic section apply.
        summary = drafting.ai_summarise(transport=transport)
        assert summary.status == "ok"
        assert drafting.apply_section_text("Summary", summary.text,
                                           "summary") is True
        assert any(s.get("key") == "summary" for s in drafting.sections())

        # Chronology + apply table to Timeline section.
        chrono = drafting.ai_extract_chronology(transport=transport)
        assert chrono.status == "ok" and len(chrono.items) == 2
        assert drafting.apply_chronology(chrono.items) is True
        timeline = next(s for s in drafting._editor.document().sections
                        if s.meta.get("section_key") == "timeline")
        assert timeline.meta.get("included") is True
        assert timeline.blocks[0].kind == "table"
        assert any("01-Oct-2026" in row for row in timeline.blocks[0].rows)

        # Consistency check matching vs mismatch.
        drafting.meta_placeholder = None
        report_ok = drafting.consistency_check()
        assert "issues" in report_ok
        drafting.set_case_details(
            {**drafting.case_details()["values"], "demand_amount": "999999"})
        report_bad = drafting.consistency_check()
        assert report_bad["ok"] is False
        assert any(i["field"] == "demand_amount" and i["kind"] == "draft_mismatch"
                   for i in report_bad["issues"])

        # Audit rows recorded for AI actions.
        rows = drafting.ai_audit_log()
        purposes = {r["purpose"] for r in rows}
        assert {"fill_case_details", "write_synopsis", "suggest_grounds",
                "summarise", "extract_chronology"} <= purposes
    finally:
        drafting.close_store()


def test_ai_actions_dialog_review_apply_and_consent(qapp, tmp_path):
    from ui.drafting.ai_actions_ui import AIActionsDialog
    from themes import get_theme
    _page, drafting, draft, facts_chunks = _setup_draft_with_facts(tmp_path)
    try:
        transport = ActionTransport(drafting, facts_chunks)
        drafting._ai_transport = transport
        panel = drafting.assistant_panel()
        panel.refresh_profiles()
        panel._profile_combo.setCurrentIndex(
            panel._profile_combo.findData("local-ollama"))

        dlg = AIActionsDialog(drafting)
        res = dlg.run_fill_case_details()
        assert res.status == "ok" and dlg.proposals()
        # Default unchecked: apply does nothing until user ticks.
        assert dlg.checked_indices() == []
        assert dlg.apply_checked() is False
        dlg.set_checked([0], True)
        assert dlg.checked_indices() == [0]
        first = dlg.proposals()[0]
        assert dlg.apply_checked() is True
        assert drafting.case_details()["values"][first["key"]] == first["value"]

        syn = dlg.run_write_synopsis()
        assert syn.status == "ok"
        dlg.set_text_value("Edited synopsis text.")
        assert dlg.apply_checked() is True
        assert any("Edited synopsis text" in (b.text or "")
                   for s in drafting._editor.document().sections
                   for b in s.blocks)

        sug = dlg.run_suggest_grounds()
        assert sug.status == "ok"
        dlg.select_all()
        assert dlg.apply_checked() is True

        chrono = dlg.run_extract_chronology()
        assert chrono.status == "ok"
        dlg.select_all()
        assert dlg.apply_checked() is True

        report = dlg.run_consistency()
        assert "issues" in report
        assert dlg.apply_checked() is None
        assert "Consistency check" in dlg.text_value()
        dlg.repaint_theme(get_theme("dark"))
        dlg.accept()

        # Remote action without consent -> consent_required, no call.
        manager = drafting.profile_manager()
        remote = manager.save_profile(ProviderProfile(
            id="remote-action", name="Remote Action", kind="openai",
            base_url="https://api.example.invalid/v1", model="sample-remote",
            api_key="test-secret-key-abc", timeout=5, retries=0))
        calls_before = len(transport.calls)
        blocked = drafting.ai_summarise(profile=remote)
        assert blocked.status == "consent_required"
        assert len(transport.calls) == calls_before
    finally:
        drafting.close_store()
