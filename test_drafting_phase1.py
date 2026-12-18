"""F-131 Phase 1 — drafting shell, documents, drafts, autosave, snapshots.

All fixtures use invented placeholder data: Sample Client / AABCP1234F.
"""

from __future__ import annotations

import json
import os
import shutil

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
pytest.importorskip("pymupdf")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

CLIENTS = [{"pan": "AABCP1234F", "name": "Sample Client"}]


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _make_pdf(path, text="Sample notice u/s 143(3) AABCP1234F"):
    import pymupdf
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), text, fontsize=12)
        page.insert_text((72, 100), "Synthetic paragraph for preview and search.",
                         fontsize=11)
        doc.save(str(path))
    finally:
        doc.close()
    return str(path)


def _make_it_tree(tmp_path, *, duplicate=False):
    root = tmp_path / "downloads"
    base = (root / "AABCP1234F-Sample Client" / "AY_2025_26"
            / "e-Proceedings" / "01-Assessment Proceeding u_s 143(3)")
    notice_rel = "notice-01/notice_143(3)_01102026.pdf"
    reply_rel = "response-01/reply_143(3)_15102026.pdf"
    order_rel = "order-01/order_143(3)_30112026.pdf"
    notice_path = _make_pdf(
        base / notice_rel, "Notice u/s 143(3) Sample Client AABCP1234F")
    _make_pdf(base / reply_rel, "Reply for Sample Client AABCP1234F")
    _make_pdf(base / order_rel, "Order u/s 143(3) Sample Client 125000")
    meta = {
        "proceeding": {
            "name": "Assessment Proceeding u/s 143(3)",
            "ay": "2025-26",
            "status": "Open",
        },
        "downloaded_at": "2026-10-02 10:00:00",
        "notices": [{
            "index": 1,
            "ref_id": "REF-001",
            "description": "Notice u/s 143(3)",
            "issued_on": "01-Oct-2026",
            "response_due": "15-Oct-2026",
            "responded": True,
            "section": "143(3)",
            "viewed_by_ao": "",
            "is_order": False,
            "files": [notice_rel],
            "response_files": [reply_rel],
        }],
        "orders": [{
            "title": "Order u/s 143(3)",
            "filename": os.path.basename(order_rel),
            "files": [order_rel],
        }],
        "hearings": [],
    }
    (base / "_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    extra = {}
    if duplicate:
        dup = tmp_path / "Downloads" / "Notice Copy.pdf"
        os.makedirs(dup.parent, exist_ok=True)
        shutil.copyfile(notice_path, dup)
        extra["duplicate"] = str(dup)
    return str(root), str(base), extra


def _vault(tmp_path, root):
    from vault import VaultManager
    vault = VaultManager(vault_path=str(tmp_path / "tax_vault.json"))
    vault.update_setting("download_root_dir", root)
    return vault


def _litigation_page(vault):
    from ui.litigation.page import LitigationPage
    return LitigationPage(vault, lambda: list(CLIENTS))


def _open_drafting(tmp_path, *, duplicate=False):
    root, base, extra = _make_it_tree(tmp_path, duplicate=duplicate)
    vault = _vault(tmp_path, root)
    page = _litigation_page(vault)
    page._switch(6)
    drafting = page._drafting
    drafting.on_shown()
    return page, drafting, vault, root, base, extra


def test_persistent_header_and_matter_context(qapp, tmp_path):
    root, base, _extra = _make_it_tree(tmp_path)
    vault = _vault(tmp_path, root)
    page = _litigation_page(vault)
    drafting = page._drafting
    try:
        # Attach a matter to the synthetic case and refresh through the hub.
        matter = page._store.add_matter(
            "AABCP1234F", "Sample Client", "Sample Appeal Matter")
        case = page._cases[0]
        page._store.link_case(case.uid, matter.id)
        page.refresh()
        page._switch(6)
        drafting.on_shown()
        info = drafting._case_info.text()
        assert "Sample Client" in info
        assert "AABCP1234F" in info
        assert "Income Tax" in info
        assert "AY/Period" in info and "2025-26" in info
        assert "Sample Appeal Matter" in info
        assert "Case ID" in info and case.uid in info
        assert "Status" in info
    finally:
        drafting.close_store()


def test_multiple_drafts_create_switch_rename_delete_flush(qapp, tmp_path):
    _page, drafting, _vault_obj, *_ = _open_drafting(tmp_path)
    try:
        d1 = drafting.new_draft("Reply Draft")
        assert d1 and drafting.current_draft_id() == d1["id"]
        drafting._editor.set_mode("markdown")
        drafting._editor.set_markdown("First draft content for Sample Client.")
        assert drafting._dirty is True
        # Pending edit sets the SQLite dirty/crash-recovery marker.
        store = drafting._store()
        assert store.get_draft(d1["id"])["dirty"] is True
        drafting.flush_autosave()
        assert store.get_draft(d1["id"])["dirty"] is False
        assert "First draft content" in drafting._editor.markdown_text()

        d2 = drafting.new_draft("Appeal Draft")
        assert d2 and d2["id"] != d1["id"]
        drafting._editor.set_markdown("Second draft content.")
        drafting.flush_autosave()
        assert len(drafting.drafts()) == 2

        # Switch to the first draft; content restored and second saved.
        assert drafting.open_draft(d1["id"]) is True
        assert "First draft content" in drafting._editor.markdown_text()
        assert drafting.rename_draft("Reply Draft Renamed") is True
        titles = {d["id"]: d["title"] for d in drafting.drafts()}
        assert titles[d1["id"]] == "Reply Draft Renamed"

        # Switch to second, edit, switch back: pending edits flushed.
        assert drafting.open_draft(d2["id"]) is True
        drafting._editor.set_markdown("Second draft updated.")
        editing_before = drafting.save_state_text()
        assert "Editing" in editing_before
        assert drafting.open_draft(d1["id"]) is True
        store = drafting._store()
        d2_doc = store.get_draft_document(d2["id"])
        assert "Second draft updated." in d2_doc.to_markdown()

        # Delete the current draft; the other remains.
        assert drafting.delete_draft(d1["id"]) is True
        assert drafting.current_draft_id() is None
        remaining = [d["id"] for d in drafting.drafts()]
        assert remaining == [d2["id"]]
        assert store.get_draft(d1["id"]) is None
    finally:
        drafting.close_store()


def test_documents_register_metadata_warnings_sources_and_persistence(qapp, tmp_path):
    page, drafting, _vault_obj, root, base, extra = _open_drafting(
        tmp_path, duplicate=True)
    try:
        docs = drafting.documents()
        assert len(docs) == 3
        headers = [drafting._docs_table.horizontalHeaderItem(i).text()
                   for i in range(drafting._docs_table.columnCount())]
        assert headers == ["Type", "Date", "Document", "Pages", "Size",
                           "Status", "Use"]
        for row in range(drafting._docs_table.rowCount()):
            for col in range(drafting._docs_table.columnCount()):
                assert drafting._docs_table.item(row, col) is not None
        # Present documents are ticked by default as the draft source set.
        present_ids = {d["id"] for d in docs if d.get("exists")}
        assert set(drafting.source_document_ids()) == present_ids

        draft = drafting.new_draft("Documents Draft")
        assert draft
        used_id = docs[0]["id"]
        drafting.set_source_document_used(used_id, False)
        assert used_id not in drafting.source_document_ids()
        drafting.flush_autosave()
        drafting.open_draft(draft["id"])
        assert used_id not in drafting.source_document_ids()

        # Duplicate + added missing path produce visible warnings.
        drafting.add_files([extra["duplicate"], str(tmp_path / "missing-file.pdf")])
        issues = drafting.document_issues()
        assert any("Duplicate content" in text for text in issues)
        assert any("Missing:" in text for text in issues)
        assert not drafting._doc_warnings.isHidden()
        statuses = [drafting._docs_table.item(r, 5).text()
                    for r in range(drafting._docs_table.rowCount())]
        assert "Duplicate" in statuses and "Missing" in statuses

        # Changing a file on disk is detected against the stored checksum.
        notice = next(d for d in drafting.documents()
                      if d.get("kind") == "notice" and d.get("exists"))
        _make_pdf(notice["path"], "CHANGED synthetic notice content")
        drafting.reload_documents()
        changed = next(d for d in drafting.documents()
                       if d.get("id") == notice["id"])
        assert changed["status"] == "changed"
        assert any("Changed:" in text for text in drafting.document_issues())
        changed_rows = [
            r for r in range(drafting._docs_table.rowCount())
            if drafting._docs_table.item(r, 2).text() == changed.get("title")
            and drafting._docs_table.item(r, 5).text() == "Changed"]
        assert changed_rows

        # Drag-and-drop entry point accepts local files and persists them.
        extra_pdf = tmp_path / "Drag Notice.pdf"
        _make_pdf(extra_pdf, "Dragged synthetic document Sample Client")
        assert drafting._docs_table.acceptDrops() is True
        drafting.handle_dropped_paths([str(extra_pdf)])
        assert any(d["filename"] == "Drag Notice.pdf" for d in drafting.documents())

        # A fresh workspace for the same case recovers persisted paths + warnings.
        new_page = _litigation_page(_vault_obj)
        try:
            new_page._switch(6)
            d2 = new_page._drafting
            d2.on_shown()
            filenames = {d["filename"] for d in d2.documents()}
            assert "Drag Notice.pdf" in filenames
            assert "missing-file.pdf" in filenames
            assert any("Missing:" in text for text in d2.document_issues())
            # Viewer selection indexes pages/chunks into the local store.
            notice_row = next(
                i for i, d in enumerate(d2.documents())
                if d.get("kind") == "notice")
            d2.select_document(notice_row)
            doc_id = d2.documents()[notice_row]["id"]
            chunks = d2._store().list_document_chunks(doc_id)
            assert chunks
            hits = d2._store().search_documents(
                "Synthetic", case_uid=d2.current_case().uid)
            assert any(hit.get("doc_id") == doc_id for hit in hits)
        finally:
            new_page._drafting.close_store()
    finally:
        drafting.close_store()


def test_autosave_snapshots_restore_dirty_recovery_and_periodic(qapp, tmp_path):
    _page, drafting, _vault_obj, *_ = _open_drafting(tmp_path)
    try:
        draft = drafting.new_draft("Snapshot Draft")
        assert draft
        draft_id = draft["id"]
        drafting._editor.set_markdown("# Version One\n\nOriginal Sample Client text.")
        snap1 = drafting.take_snapshot("v1")
        assert snap1 and snap1["label"] == "v1"

        drafting._editor.set_markdown("# Version Two\n\nChanged content 125000.")
        drafting.flush_autosave()
        assert len(drafting.snapshots()) == 1
        assert drafting.restore_snapshot(snap1["id"]) is True
        assert "Original Sample Client text." in drafting._editor.markdown_text()
        labels = [s["label"] for s in drafting.snapshots()]
        assert "Before restore" in labels
        assert drafting.save_state_text() == "Restored snapshot"

        # Periodic snapshot saves dirty content.
        drafting._editor.set_markdown("# Version Three\n\nPeriodic content.")
        drafting._dirty = True
        before = len(drafting.snapshots())
        drafting._snapshot_timer.stop()
        drafting._periodic_snapshot()
        assert len(drafting.snapshots()) > before
        assert any(s["reason"] == "periodic" for s in drafting.snapshots())

        # Simulate a session that ended before its final autosave (dirty=1).
        drafting._store().set_draft_dirty(draft_id, True)
        assert drafting._store().get_draft(draft_id)["dirty"] is True
        drafting._clear_current_draft()
        assert drafting.open_draft(draft_id) is True
        assert "Recovered" in drafting.save_state_text()
        assert drafting._store().get_draft(draft_id)["dirty"] is False
    finally:
        drafting.close_store()


def test_export_versioned_manifest_audit_and_theme(qapp, tmp_path):
    from themes import get_theme
    from core.drafting.export.manifest import verify_manifest

    _page, drafting, _vault_obj, *_ = _open_drafting(tmp_path)
    try:
        draft = drafting.new_draft("Export Draft")
        assert draft
        drafting._editor.set_mode("markdown")
        drafting._editor.set_markdown(
            "# Synopsis\n\nSample Client (AABCP1234F) challenges the demand of 125000.\n\n"
            "## Prayer\n\nThe demand may be deleted.")
        drafting.flush_autosave()
        out = tmp_path / "phase1-export.pdf"
        result = drafting.export_pdf(str(out))
        assert result and result["page_count"] >= 1
        assert out.is_file()
        assert result["manifest_path"] and os.path.isfile(result["manifest_path"])
        assert verify_manifest(result["manifest_path"])["ok"] is True
        assert drafting.last_export()["path"] == str(out)
        result2 = drafting.export_pdf(str(out))
        assert result2["path"] == str(tmp_path / "phase1-export-v2.pdf")
        audit = drafting._store().list_action_audit(action="export.pdf")
        assert audit

        # Theme repaint and balanced stylesheets (no Phase 0 brace bug).
        for theme in (get_theme("light"), get_theme("dark")):
            drafting.repaint_theme(theme)
            for qss in (drafting._combo_qss(theme), drafting._input_qss(theme),
                        drafting._table_qss(theme), drafting._tabs_qss(theme),
                        drafting._list_qss(theme)):
                assert qss.count("{") == qss.count("}")
    finally:
        drafting.close_store()
