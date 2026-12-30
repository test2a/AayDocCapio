"""F-131 Phase 9 — matter-wide search across documents and drafts.

Synthetic placeholder data only: Sample Client / AABCP1234F.
"""

from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
pytest.importorskip("pymupdf")

from PyQt6.QtWidgets import QApplication  # noqa: E402

CLIENTS = [{"pan": "AABCP1234F", "name": "Sample Client"}]


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _make_pdf(path, pages_text):
    import pymupdf
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    doc = pymupdf.open()
    try:
        for text in pages_text:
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
    _make_pdf(base / notice_rel, [
        "Notice u/s 143(3) Sample Client AABCP1234F",
        "UNIQUE_NOTICE_TOKEN demand of 125000 on 01-Oct-2026",
    ])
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


def test_matter_search_is_case_scoped_and_finds_docs_and_drafts(tmp_path):
    from core.drafting.document import Block, DraftDocument, Section
    from core.drafting.search import matter_search
    from core.drafting.store import DraftStore

    db_path = str(tmp_path / "drafting.db")
    with DraftStore(db_path) as store:
        store.upsert_source_document({
            "id": "doc-a1", "case_uid": "case-A", "title": "Notice A",
            "path": str(tmp_path / "a.pdf"), "filename": "a.pdf",
            "status": "present"})
        store.index_document_chunks("doc-a1", [{
            "chunk_id": "c-a1", "page_number": 2, "paragraph_index": 0,
            "text": "UNIQUE_TOKEN notice demand 125000"}], case_uid="case-A")
        store.upsert_source_document({
            "id": "doc-b1", "case_uid": "case-B", "title": "Notice B",
            "path": str(tmp_path / "b.pdf"), "filename": "b.pdf",
            "status": "present"})
        store.index_document_chunks("doc-b1", [{
            "chunk_id": "c-b1", "page_number": 1, "paragraph_index": 0,
            "text": "UNIQUE_TOKEN belongs to another case"}],
            case_uid="case-B")
        store.create_draft(
            "case-A", "it", "Sample Draft A",
            DraftDocument(title="Sample Draft A", sections=[
                Section(title="Facts", blocks=[
                    Block.paragraph("UNIQUE_DRAFT_TOKEN demand disputed.")],
                    meta={"included": True})]))

        res = matter_search(
            store, "case-A", "UNIQUE_TOKEN",
            documents=[{"id": "doc-a1", "case_uid": "case-A",
                        "title": "Notice A", "path": str(tmp_path / "a.pdf")}])
        assert res["document_count"] == 1
        hit = res["documents"][0]
        assert hit["doc_id"] == "doc-a1" and hit["page"] == 2
        assert hit["doc_title"] == "Notice A"
        assert "UNIQUE_TOKEN" in (hit["snippet"] or hit["text"])
        assert all(h["doc_id"] != "doc-b1" for h in res["documents"])

        drafts = matter_search(store, "case-A", "UNIQUE_DRAFT_TOKEN")
        assert drafts["draft_count"] == 1
        assert drafts["drafts"][0]["title"] == "Sample Draft A"
        assert all(d["title"] != "Other" for d in drafts["drafts"])
        assert matter_search(store, "case-A", "   ")["document_count"] == 0
        assert matter_search(None, "case-A", "token")["error"]


def test_drafting_page_search_dialog_activation_and_shortcut(qapp, tmp_path):
    from themes import get_theme
    from core.drafting.document import Block
    from vault import VaultManager
    from ui.drafting.search_ui import MatterSearchDialog
    from ui.litigation.page import LitigationPage

    root = _make_it_tree(tmp_path)
    vault = VaultManager(vault_path=str(tmp_path / "tax_vault.json"))
    vault.update_setting("download_root_dir", root)
    page = LitigationPage(vault, lambda: list(CLIENTS))
    page._switch(6)
    drafting = page._drafting
    drafting.on_shown()
    draft = drafting.new_draft_from_template("itat_form_36")
    assert draft is not None
    drafting.set_case_details({
        "client_name": "Sample Client", "pan": "AABCP1234F",
        "assessment_year": "2025-26", "forum": "ITAT",
        "authority": "Sample Authority", "order_date": "01-Oct-2026",
        "case_number": "ITA/001/2026", "place": "New Delhi",
        "filing_date": "21-Dec-2026",
    })
    doc = drafting._editor.document()
    doc.sections[0].blocks.append(Block.paragraph(
        "UNIQUE_DRAFT_TOKEN in the synopsis."))
    drafting._apply_edited_document(doc)
    drafting.flush_autosave()
    try:
        assert "Ctrl+Shift+F" in set(drafting.shortcut_sequences())
        assert drafting._search_docs_btn.isEnabled()
        assert drafting._search_docs_btn.accessibleName()
        assert not drafting._search_docs_btn.icon().isNull()

        res = drafting.search_matter("UNIQUE_NOTICE_TOKEN")
        assert res["document_count"] >= 1
        hit = res["documents"][0]
        assert hit["page"] == 2
        assert drafting.open_search_hit(hit) is True
        assert drafting._viewer.current_path.endswith(
            "notice_143(3)_01102026.pdf")
        assert drafting._viewer.page == 2

        dlg = MatterSearchDialog(drafting, drafting)
        out = dlg.search("UNIQUE_NOTICE_TOKEN")
        assert out["document_count"] >= 1
        assert dlg.select_tab("documents") is True
        assert dlg.document_results()
        assert dlg.activate_document(0) is True

        out2 = dlg.search("UNIQUE_DRAFT_TOKEN")
        assert out2["draft_count"] >= 1
        assert dlg.select_tab("drafts") is True
        assert dlg.draft_results()[0]["title"]
        assert dlg.activate_draft(0) is True
        dlg.repaint_theme(get_theme("dark"))
        dlg.repaint_theme(get_theme("light"))
        dlg.accept()

        empty = MatterSearchDialog(drafting, drafting)
        assert empty.search("   ")["document_count"] == 0
        assert "Enter a word or phrase" in empty._status_lbl.text()
        empty.accept()
    finally:
        drafting.close_store()
