"""Phase 0 — Drafting shell, viewer and synthetic end-to-end walking skeleton.

All fixtures are invented sample data: Sample Client / AABCP1234F.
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


def _make_pdf(path, text="Sample notice u/s 143(3) AABCP1234F"):
    import pymupdf
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), text, fontsize=12)
        page.insert_text((72, 100), "Synthetic paragraph for viewer preview.",
                         fontsize=11)
        doc.save(str(path))
    finally:
        doc.close()
    return str(path)


def _make_it_tree(tmp_path):
    root = tmp_path / "downloads"
    base = (root / "AABCP1234F-Sample Client" / "AY_2025_26"
            / "e-Proceedings" / "01-Assessment Proceeding u_s 143(3)")
    notice_rel = "notice-01/notice_143(3)_01102026.pdf"
    reply_rel = "response-01/reply_143(3)_15102026.pdf"
    order_rel = "order-01/order_143(3)_30112026.pdf"
    _make_pdf(base / notice_rel, "Notice u/s 143(3) Sample Client AABCP1234F")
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
    return str(root)


def _vault(tmp_path, root):
    from vault import VaultManager
    vault = VaultManager(vault_path=str(tmp_path / "tax_vault.json"))
    vault.update_setting("download_root_dir", root)
    return vault


def _litigation_page(vault):
    from ui.litigation.page import LitigationPage
    return LitigationPage(vault, lambda: list(CLIENTS))


def test_litigation_has_drafting_tab_and_theme(qapp, tmp_path):
    from themes import get_theme
    from ui.litigation.page import _TABS

    assert "Drafting" in _TABS
    root = _make_it_tree(tmp_path)
    vault = _vault(tmp_path, root)
    page = _litigation_page(vault)
    try:
        assert len(page._tab_btns) == len(_TABS)
        labels = [b.text() for b in page._tab_btns]
        assert labels[-1] == "Drafting"
        # Switching via the tab button enters the drafting shell.
        page._tab_btns[labels.index("Drafting")].click()
        assert page._stack.currentWidget() is page._drafting
        # Light/dark repaint works without raising.
        page.repaint_theme(get_theme("dark"))
        page.repaint_theme(get_theme("light"))
    finally:
        page._drafting.close_store()


def test_drafting_empty_state_and_keyboard(qapp, tmp_path):
    from ui.drafting.page import DraftingPage
    from vault import VaultManager
    vault = VaultManager(vault_path=str(tmp_path / "v.json"))
    drafting = DraftingPage(vault, lambda: [])
    try:
        drafting.set_cases([])
        assert drafting.current_case() is None
        assert drafting._new_btn.isEnabled() is False
        assert drafting._export_btn.isEnabled() is False
        assert drafting.save_state_text() == "Ready"
        # The editor shortcuts exist (Ctrl+S / Ctrl+1 / Ctrl+2).
        assert len(drafting._editor._shortcuts) >= 3
    finally:
        drafting.close_store()


def test_synthetic_end_to_end_walkthrough(qapp, tmp_path):
    from PyQt6.QtGui import QPixmap
    from core.drafting.index import extract_document
    from ui.litigation.page import LitigationPage

    root = _make_it_tree(tmp_path)
    vault = _vault(tmp_path, root)
    page = _litigation_page(vault)
    drafting = page._drafting
    try:
        # 1. Pick the synthetic case from the hub's case list.
        assert drafting._case_combo.count() == 1
        assert drafting.current_case().client_pan == "AABCP1234F"
        page._switch(6)
        drafting.on_shown()
        assert drafting._docs_table.rowCount() == 3
        assert len(drafting.documents()) == 3

        # 2. Preview a source document page and a citation highlight bbox.
        docs = drafting.documents()
        pdf_doc = next(d for d in docs
                       if d.get("format") == "pdf" and d.get("exists"))
        viewer = drafting._viewer
        extracted = extract_document(pdf_doc["path"])
        para = extracted["pages"][0]["paragraphs"][0]
        viewer.load_document(pdf_doc["path"], 1, para["bbox"])
        assert viewer.current_path == pdf_doc["path"]
        assert viewer.page_count == 1
        assert viewer.page == 1
        assert not viewer._canvas.pixmap().isNull()
        assert isinstance(viewer._canvas.pixmap(), QPixmap)
        assert viewer._page_lbl.text() == "1 / 1"

        # 3. Create a draft and edit it in Markdown mode.
        draft = drafting.new_draft("Sample Draft")
        assert draft and drafting.current_draft_id() == draft["id"]
        drafting._editor.set_mode("markdown")
        drafting._editor.set_markdown(
            "# Synopsis\n\nSample Client (AABCP1234F) challenges the order "
            "dated 01-Oct-2026 raising a demand of 125000.\n\n"
            "## Prayer\n\nThe demand may be deleted.")
        assert drafting._dirty is True
        drafting.flush_autosave()
        assert ("Saved" in drafting.save_state_text()
                or "Autosaved" in drafting.save_state_text())
        draft_id = drafting.current_draft_id()

        # 4. Close and reopen the workspace; draft content is restored.
        page._drafting.close_store()
        page2 = LitigationPage(vault, lambda: list(CLIENTS))
        d2 = page2._drafting
        try:
            page2._switch(6)
            d2.on_shown()
            assert d2.open_draft(draft_id) is True
            restored = d2._editor.markdown_text()
            assert "Sample Client" in restored
            assert "125000" in restored
            assert "Prayer" in restored

            # 5. Export a PDF (and versioned second export).
            out1 = tmp_path / "walkthrough.pdf"
            result = d2.export_pdf(str(out1))
            assert result and result["page_count"] >= 1
            assert out1.is_file()
            assert (tmp_path / "walkthrough.pdf.manifest.json").is_file()
            assert os.path.getsize(out1) > 500
            import pymupdf
            with pymupdf.open(str(out1)) as pdf:
                text = "\n".join(p.get_text() for p in pdf)
            assert "Sample Client" in text and "125000" in text
            assert "Page 1 of" in text
            result2 = d2.export_pdf(str(out1))
            assert result2["path"] != str(out1)
            assert (tmp_path / "walkthrough-v2.pdf").is_file()

            # 6. Snapshots/restore and audit trail exist in the store.
            store = d2._store()
            assert store is not None
            assert store.get_draft(draft_id)["title"] == "Sample Draft"
            assert store.list_action_audit()  # saved/export actions
            assert store.add_snapshot(draft_id, label="approved")
            snaps = store.list_snapshots(draft_id)
            assert snaps and snaps[-1]["label"] == "approved"

            # 7. Theme repaint after content is visible.
            from themes import get_theme
            d2.repaint_theme(get_theme("dark"))
            d2.repaint_theme(get_theme("light"))
        finally:
            d2.close_store()
    finally:
        drafting.close_store()
