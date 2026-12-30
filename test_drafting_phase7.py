"""F-131 Phase 7 — shell/UI integration: review, compare, citation, redaction, polish."""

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


def _setup_draft(tmp_path):
    from vault import VaultManager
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
    drafting.flush_autosave()
    return page, drafting, vault, draft


def _first_paragraph_block(drafting):
    doc = drafting._editor.document()
    for section in doc.sections:
        for block in section.blocks:
            if block.kind == "paragraph" and (block.text or "").strip():
                return block
    return None


def test_review_comments_suggestions_citation_redaction_and_dialogs(qapp, tmp_path):
    from themes import get_theme
    from core.drafting.document import Block, DraftDocument
    from ui.drafting.review_ui import CompareDialog, ReviewDialog
    _page, drafting, _vault, draft = _setup_draft(tmp_path)
    try:
        block = _first_paragraph_block(drafting)
        assert block is not None
        # Comments via page methods.
        cid = drafting.add_comment(block.id, "Check this fact",
                                   author="Sample Reviewer")
        assert cid
        assert drafting.comments()[0]["text"] == "Check this fact"
        assert drafting.resolve_comment(cid, True) is True
        assert drafting.comments(include_resolved=False) == []
        assert drafting.reply_comment(cid, "Noted", "Senior") is True
        assert drafting.comments()[0]["replies"][0]["text"] == "Noted"
        assert drafting.delete_comment(cid) is True
        assert drafting.comments() == []
        # Suggestions via page methods.
        sid = drafting.add_suggestion(
            block.id, block.text + " (verified)", reason="citation check")
        assert sid
        assert drafting.suggestions()[0]["status"] == "pending"
        assert drafting.accept_suggestion(sid) is True
        accepted = drafting._editor.document().find_block(block.id)
        assert "(verified)" in accepted.text
        assert drafting.suggestions()[0]["status"] == "accepted"
        sid2 = drafting.add_suggestion(block.id, "Discard this text")
        assert drafting.reject_suggestion(sid2) is True
        by_id = {s["id"]: s for s in drafting.suggestions()}
        assert by_id[sid2]["status"] == "rejected"
        summary = drafting.review_summary()
        assert summary["comments"] == 0 and summary["accepted_suggestions"] == 1

        # Citations & bundle TOA status.
        auth = drafting.add_authority("(2024) 1 SCC 1", title="Sample Case")
        assert auth
        assert drafting.insert_reference(
            "authority", auth, section_key="submissions") is True
        assert drafting.set_citation_status(
            "(2024) 1 SCC 1", "verified", "Reported") is True
        rep = drafting.citation_report()
        assert rep["items"][0]["status"] == "verified"
        assert rep["invalid_format"] == []
        drafting.flush_autosave()
        out = tmp_path / "review-bundle.pdf"
        result = drafting.build_bundle(out, options={
            "title": "Review Bundle", "include_toa": True,
            "include_index": True, "include_chronology": False,
            "include_certificate": False})
        assert result["ok"] and verify_manifest(result["manifest_path"])["ok"]
        import pymupdf
        with pymupdf.open(result["files"][0]) as pdf:
            text = "\n".join(p.get_text() for p in pdf)
        assert "Table of Authorities" in text
        assert "verified" in text

        # ReviewDialog programmatic API + theme.
        dlg = ReviewDialog(drafting, drafting)
        assert dlg.blocks()
        # Clicking Apply Redaction without selecting a preset/term explains
        # what is missing instead of silently doing nothing.
        dlg._apply_redaction_clicked()
        assert "Select at least one preset" in dlg._redaction_status.text()
        cid2 = dlg.add_comment(block.id, "Dialog comment", "Reviewer")
        assert dlg.select_comment(cid2) is True
        assert dlg.comments()[0]["text"] == "Dialog comment"
        dlg.resolve_selected(True)
        assert dlg.comments()[0]["resolved"] is True
        current_text = drafting._editor.document().find_block(block.id).text
        sid3 = dlg.add_suggestion(block.id, current_text + " extra")
        assert dlg.select_suggestion(sid3) is True
        dlg.accept_selected_suggestion()
        assert "(verified) extra" in dlg.result_document().find_block(block.id).text
        dlg.set_citation_status("(2024) 1 SCC 1", "doubtful", "Check later")
        assert dlg.citation_report()["items"][0]["status"] == "doubtful"
        info = dlg.redact(terms=["Sample Client"], replacement="[X]")
        assert info["replacements"] >= 1
        assert "Sample Client" not in dlg.result_document().text_content()
        assert dlg.document_changed() is True
        assert dlg.select_tab("redaction") is True
        dlg.repaint_theme(get_theme("dark"))
        dlg.repaint_theme(get_theme("light"))
        dlg.accept()
        # Apply dialog result to draft.
        drafting._apply_edited_document(dlg.result_document())
        drafting.flush_autosave()

        # CompareDialog with a redline.
        from core.drafting import compare
        old = DraftDocument.from_dict(drafting._editor.document().to_dict())
        new = DraftDocument.from_dict(old.to_dict())
        new.sections[0].blocks.append(Block.paragraph("Added in compare."))
        diff = compare.diff_documents(old, new)
        cdlg = CompareDialog(diff, drafting)
        assert "Added in compare" in cdlg.html()
        assert "Added in compare" in cdlg.unified_text()
        assert cdlg.diff()["summary"]["added"] == 1
        cdlg.repaint_theme(get_theme("dark"))
        cdlg.accept()
    finally:
        drafting.close_store()


def test_compare_snapshots_duplicate_drafts_and_redaction_apply(qapp, tmp_path):
    from core.drafting.document import DraftDocument
    _page, drafting, _vault, draft = _setup_draft(tmp_path)
    try:
        snap = drafting.take_snapshot("v1")
        assert snap
        # Edit draft via review suggestion to create a diff.
        block = _first_paragraph_block(drafting)
        sid = drafting.add_suggestion(block.id, block.text + " Edited.")
        assert drafting.accept_suggestion(sid) is True
        assert drafting.accept_suggestion(sid) is False
        assert drafting._editor.document().find_block(block.id).text.endswith("Edited.")
        drafting.flush_autosave()
        diff = drafting.compare_snapshots(snap["id"])
        assert diff["summary"]["total"] >= 1
        assert diff["summary"]["changed"] >= 1
        assert drafting.last_diff()["summary"]["changed"] >= 1

        # Duplicate draft workflow.
        original_id = drafting.current_draft_id()
        copy = drafting.duplicate_draft(new_title="Sample Copy Draft")
        assert copy is not None and drafting.current_draft_id() == copy["id"]
        assert copy["id"] != original_id
        assert "Edited." in drafting._editor.plain_text()
        def_diff = drafting.compare_drafts(original_id, copy["id"])
        assert def_diff["summary"]["identical"] is True
        # Modify copy and compare against original.
        block2 = _first_paragraph_block(drafting)
        sid2 = drafting.add_suggestion(block2.id, block2.text + " Copy-only.")
        assert drafting.accept_suggestion(sid2) is True
        drafting.flush_autosave()
        diff2 = drafting.compare_drafts(original_id, copy["id"])
        assert diff2["summary"]["changed"] >= 1
        # Original draft content intact.
        drafting.open_draft(original_id)
        assert "Copy-only" not in drafting._editor.plain_text()

        # Redaction on current draft + PDF file redaction via page method.
        info = drafting.redact_current(terms=["Sample Client"],
                                       presets=["pan"])
        assert info["replacements"] >= 1
        assert "Sample Client" not in drafting._editor.plain_text()
        assert "AABCP1234F" not in drafting._editor.plain_text()
        assert "[REDACTED]" in drafting._editor.plain_text()
        drafting.flush_autosave()
        rows = drafting._store().list_action_audit(action="redact.document")
        assert rows
        # Redact a source PDF file.
        src_pdf = tmp_path / "source.pdf"
        _make_pdf(src_pdf, ["Sample Client AABCP1234F PAN"])
        out_pdf = tmp_path / "source-redacted.pdf"
        res = drafting.redact_pdf_file(
            str(src_pdf), str(out_pdf), presets=["pan"])
        assert res["matched"] >= 1 and out_pdf.is_file()
        import pymupdf
        with pymupdf.open(out_pdf) as pdf:
            text = "\n".join(p.get_text() for p in pdf)
        assert "AABCP1234F" not in text and "[REDACTED]" in text
        assert drafting._store().list_action_audit(action="redact.pdf")
    finally:
        drafting.close_store()


def test_shortcuts_accessibility_and_large_document_generation(qapp, tmp_path):
    from core.drafting.document import Block, DraftDocument, Section
    from core.drafting import compare
    _page, drafting, _vault, draft = _setup_draft(tmp_path)
    try:
        sequences = set(drafting.shortcut_sequences())
        assert {"Ctrl+Shift+N", "Ctrl+Shift+D", "Ctrl+Shift+R",
                "Ctrl+Shift+C", "Ctrl+Shift+B", "Ctrl+Shift+E",
                "Ctrl+Shift+A", "F5"} <= sequences
        assert drafting._case_combo.accessibleName()
        assert drafting._docs_table.accessibleName()
        assert drafting._review_btn.accessibleName()
        assert drafting._bundle_btn.accessibleName()
        for btn in (drafting._new_btn, drafting._template_btn,
                    drafting._export_btn, drafting._bundle_btn,
                    drafting._ai_actions_btn, drafting._add_docs_btn,
                    drafting._refresh_docs_btn, drafting._review_btn,
                    drafting._compare_btn, drafting._snapshot_now_btn):
            assert not btn.icon().isNull(), btn.text()
        assert drafting._docs_table.horizontalHeaderItem(3).text() == "Pages"
        assert drafting._docs_table.columnWidth(6) > 0
        # Large document performance baseline.
        blocks = [Block.paragraph(f"Large paragraph {i} " + "lorem ipsum " * 20)
                  for i in range(300)]
        large = DraftDocument(title="Large", sections=[
            Section(title="Body", blocks=blocks,
                    meta={"section_key": "facts", "included": True})])
        import time
        started = time.monotonic()
        data = large.to_json()
        restored = DraftDocument.from_json(data)
        diff = compare.diff_documents(large, restored)
        elapsed = time.monotonic() - started
        assert len(restored.sections[0].blocks) == 300
        assert diff["summary"]["identical"] is True
        assert elapsed < 5.0
    finally:
        drafting.close_store()


def test_drafting_icons_and_theme_safe_selection_styles(qapp, tmp_path):
    from themes import get_theme, contrast_ratio
    from ui.drafting.icons import draft_icon
    from ui.helpers import _apply_btn_style, _btn
    _page, drafting, _vault, _draft = _setup_draft(tmp_path)
    try:
        for name in ("new", "duplicate", "delete", "export", "template",
                     "case_details", "standards", "registries", "cover",
                     "precedent", "ai", "bundle", "review", "compare",
                     "add_files", "refresh", "up", "down", "add", "remove",
                     "snapshot", "restore", "save", "edit", "check", "close",
                     "import", "search", "rich", "markdown"):
            assert not draft_icon(name, "#FFFFFF", 40).isNull(), name
        # Section buttons keep readable text labels alongside icons.
        assert drafting._section_up_btn.text() == "Up"
        assert drafting._section_down_btn.text() == "Down"
        assert drafting._section_add_btn.text() == "Add"
        assert drafting._section_remove_btn.text() == "Remove"
        for button in (drafting._section_up_btn,
                       drafting._section_down_btn,
                       drafting._section_add_btn,
                       drafting._section_remove_btn):
            assert not button.icon().isNull()
        # Selected rows/tabs use high-contrast theme tokens in both themes.
        for name in ("light", "dark"):
            t = get_theme(name)
            table_qss = drafting._table_qss(t)
            assert f"background:{t.accent_light}" in table_qss
            assert f"color:{t.text_primary}" in table_qss
            list_qss = drafting._list_qss(t)
            assert f"background:{t.accent_light}" in list_qss
            tabs_qss = drafting._tabs_qss(t)
            assert f"QTabBar::tab:selected{{color:{t.text_primary}" in tabs_qss
            assert contrast_ratio(t.text_primary, t.accent_light) >= 4.5
        t = get_theme("light")
        disabled_btn = _btn("Disabled", "outline")
        _apply_btn_style(disabled_btn, "outline", t)
        assert f"background:{t.bg_table_alt}" in disabled_btn.styleSheet()
        assert f"color:{t.text_disabled}" in disabled_btn.styleSheet()
        for name in ("light", "dark"):
            tn = get_theme(name)
            assert contrast_ratio(tn.text_disabled, tn.bg_table_alt) >= 4.5
        # Snapshot list shows a readable date rather than raw ISO text.
        assert drafting.take_snapshot("Baseline")
        drafting._refresh_snapshots()
        text = drafting._history_list.item(0).text()
        assert "Baseline" in text and "T" not in text
    finally:
        drafting.close_store()


def test_empty_state_explains_disabled_controls_and_refreshes_cases(qapp, tmp_path):
    from vault import VaultManager
    from ui.litigation.page import LitigationPage
    vault = VaultManager(vault_path=str(tmp_path / "tax_vault.json"))
    clients = []
    page = LitigationPage(vault, lambda: list(clients))
    drafting = page._drafting
    page._switch(6)
    drafting.on_shown()
    # With no cases, controls are disabled but the page says why and offers
    # a Refresh cases action instead of looking silently broken.
    assert not drafting._new_btn.isEnabled()
    assert not drafting._refresh_cases_btn.isHidden()
    assert "No case loaded" in drafting._empty_title.text()
    assert "case" in drafting._new_btn.toolTip().lower()
    assert "refresh cases" in drafting._case_details_btn.toolTip().lower()
    # Simulate adding a client + downloaded e-Proceedings, then click Refresh
    # cases in the banner: the LitigationPage rescans and enables drafting.
    root = _make_it_tree(tmp_path)
    vault.update_setting("download_root_dir", root)
    clients.append(dict(CLIENTS[0]))
    drafting._refresh_cases_btn.click()
    qapp.processEvents()
    assert drafting.current_case() is not None
    assert drafting._case_combo.count() == 1
    assert drafting._new_btn.isEnabled()
    assert drafting._template_btn.isEnabled()
    # A case is loaded but no draft is open yet: controls still disabled by
    # design, with clear guidance and the Refresh button tucked away.
    assert not drafting._empty_state.isHidden()
    assert "No draft open yet" in drafting._empty_title.text()
    assert drafting._refresh_cases_btn.isHidden()
    assert not drafting._case_details_btn.isEnabled()
    assert "Create or open a draft" in drafting._case_details_btn.toolTip()
    # Creating a draft enables the draft-only actions and restores tooltips.
    drafting._new_btn.click()
    qapp.processEvents()
    assert drafting.current_draft_id() is not None
    assert drafting._case_details_btn.isEnabled()
    assert drafting._empty_state.isHidden()
    assert "Create or open a draft" not in drafting._case_details_btn.toolTip()
    drafting.close_store()
