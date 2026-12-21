"""F-131 Phase 6 — shell/UI integration: case bundle builder and dialog."""

from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
pytest.importorskip("pymupdf")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.drafting.export.manifest import verify_manifest  # noqa: E402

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


def _make_png(path, text="IMAGE"):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (500, 160), "white")
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), text, fill="black")
    img.save(str(path), "PNG")
    return str(path)


def _make_it_tree(tmp_path):
    root = tmp_path / "downloads"
    base = (root / "AABCP1234F-Sample Client" / "AY_2025_26"
            / "e-Proceedings" / "01-Assessment Proceeding u_s 143(3)")
    notice_rel = "notice-01/notice_143(3)_01102026.pdf"
    _make_pdf(base / notice_rel,
              ["Notice u/s 143(3) Sample Client AABCP1234F"])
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


def _setup_bundle_draft(tmp_path):
    from vault import VaultManager
    from ui.litigation.page import LitigationPage
    root = _make_it_tree(tmp_path)
    vault = VaultManager(vault_path=str(tmp_path / "tax_vault.json"))
    vault.update_setting("download_root_dir", root)
    page = LitigationPage(vault, lambda: list(CLIENTS))
    page._switch(6)
    drafting = page._drafting
    drafting.on_shown()
    annex_pdf = _make_pdf(tmp_path / "appeal-order.pdf",
                          ["BUNDLE ANNEXURE ONE", "BUNDLE ANNEXURE TWO"])
    annex_img = _make_png(tmp_path / "receipt.png", "RECEIPT")
    drafting.add_files([annex_pdf, annex_img])
    draft = drafting.new_draft_from_template("itat_form_36")
    assert draft is not None
    drafting.set_case_details({
        "client_name": "Sample Client", "pan": "AABCP1234F",
        "assessment_year": "2025-26", "forum": "ITAT",
        "authority": "Sample Authority", "order_date": "01-Oct-2026",
        "case_number": "ITA/001/2026", "place": "New Delhi",
        "filing_date": "21-Dec-2026",
    })
    drafting.flush_autosave()
    docs = {d["filename"]: d for d in drafting.documents()}
    a1 = drafting.add_annexure(
        "Appeal Order", prefix="A",
        source_document_id=docs["appeal-order.pdf"]["id"])
    a2 = drafting.add_annexure(
        "Receipt", prefix="A",
        source_document_id=docs["receipt.png"]["id"])
    auth = drafting.add_authority("(2024) 1 SCC 1", title="Sample Case")
    drafting.flush_autosave()
    return page, drafting, vault, {"a1": a1, "a2": a2, "auth": auth}


def test_page_build_bundle_manifest_audit_validation_and_allow_unresolved(qapp, tmp_path):
    _page, drafting, _vault, ids = _setup_bundle_draft(tmp_path)
    try:
        out = tmp_path / "case-bundle.pdf"
        result = drafting.build_bundle(out, options={
            "preset": "itat",
            "title": "Sample Case Bundle",
            "include_index": True, "include_toc": True,
            "include_toa": True, "include_chronology": True,
            "include_certificate": True,
            "bates": {"prefix": "UI-", "start": 1, "padding": 4,
                      "position": "bottom-right"},
            "chronology": [
                {"date": "01-Oct-2026", "description": "Notice issued",
                 "source": "Notice"}],
            "place": "New Delhi", "filing_date": "21-Dec-2026",
            "advocate_name": "Sample Advocate",
        })
        assert result["ok"] is True
        assert result["files"] and os.path.isfile(result["files"][0])
        assert drafting.last_bundle()["manifest_path"] == result["manifest_path"]
        assert verify_manifest(result["manifest_path"])["ok"] is True
        rows = drafting._store().list_action_audit(
            case_uid=drafting.current_case().uid, action="export.bundle")
        assert rows
        import pymupdf
        with pymupdf.open(result["files"][0]) as pdf:
            text = "\n".join(p.get_text() for p in pdf)
        assert "INDEX" in text and "Sample Case Bundle" in text
        assert "Annexure A-1" in text and "BUNDLE ANNEXURE ONE" in text
        assert "UI-0001" in text
        assert verify_manifest(result["manifest_path"])["ok"] is True

        # Unresolved reference blocks bundle unless explicitly allowed.
        drafting.insert_reference("annexure", "missing-annexure")
        drafting.flush_autosave()
        blocked = tmp_path / "blocked-bundle.pdf"
        with pytest.raises(ValueError) as excinfo:
            drafting.build_bundle(blocked, options={"preset": "default"})
        assert "Bundle validation failed" in str(excinfo.value)
        assert not blocked.exists()
        allowed = drafting.build_bundle(
            tmp_path / "allowed-bundle.pdf",
            options={"preset": "default", "include_toa": False,
                     "include_chronology": False,
                     "include_certificate": False},
            allow_unresolved=True)
        assert allowed["ok"] is True and allowed["files"]
        assert any("Unresolved reference" in w for w in allowed["warnings"])
    finally:
        drafting.close_store()


def test_bundle_builder_dialog_flow_validation_and_theme(qapp, tmp_path):
    from ui.drafting.bundle_ui import BundleBuilderDialog
    from themes import get_theme
    _page, drafting, _vault, ids = _setup_bundle_draft(tmp_path)
    try:
        dlg = BundleBuilderDialog(drafting, drafting)
        assert dlg._items_list.count() == 2
        assert dlg._items_list.dragDropMode() == \
            dlg._items_list.DragDropMode.InternalMove
        assert dlg.annexure_order() == [ids["a1"], ids["a2"]]
        assert dlg.move_annexure(ids["a2"], -1) is True
        assert dlg.annexure_order() == [ids["a2"], ids["a1"]]
        dlg.set_annexure_order([ids["a1"], ids["a2"]])
        assert dlg.annexure_order() == [ids["a1"], ids["a2"]]

        assert dlg.set_preset("gst") is True
        assert dlg.preset() == "gst"
        dlg.set_options(
            volume_max_pages=0, include_index=True, include_toc=True,
            include_toa=True, include_chronology=True,
            include_certificate=True, separator_sheets=True,
            bookmarks=True, page_numbering=True,
            bates={"prefix": "DLG-", "start": 1, "padding": 4,
                   "position": "bottom-right"},
            place="New Delhi", filing_date="21-Dec-2026",
            advocate_name="Sample Advocate")
        opts = dlg.options()
        assert opts.preset == "gst"
        assert opts.bates and opts.bates["prefix"] == "DLG-"
        assert opts.place == "New Delhi" and opts.filing_date == "21-Dec-2026"
        report = dlg.validate()
        assert report["ok"] is True, report

        out = tmp_path / "dialog-bundle.pdf"
        result = dlg.build(str(out))
        assert result["ok"] is True and os.path.isfile(result["files"][0])
        assert dlg.last_result()["files"] == result["files"]
        assert "Built" in dlg._log.toPlainText()
        assert "Built" in dlg._status_lbl.text()
        assert verify_manifest(result["manifest_path"])["ok"] is True

        # Missing annexure source doc -> validation blocks and reports error.
        bad_doc = drafting._editor.document()
        from core.drafting import numbering
        bad_doc, bad_id = numbering.add_annexure(
            bad_doc, "No Document", prefix="A",
            source_document_id="doc-missing")
        drafting._apply_edited_document(bad_doc)
        dlg.refresh()
        rep2 = dlg.validate()
        assert rep2["ok"] is False
        assert any("no source document" in e or "not in this case" in e
                   for e in rep2["errors"])
        assert dlg.build(str(tmp_path / "fail.pdf")) == {}
        assert "Build failed" in dlg._status_lbl.text()

        dlg.repaint_theme(get_theme("dark"))
        dlg.repaint_theme(get_theme("light"))
        dlg.accept()
    finally:
        drafting.close_store()
