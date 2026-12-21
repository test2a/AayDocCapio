"""F-131 Phase 2 — shell integration: templates, sections, case details, export."""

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
            "ay": "2025-26",
            "status": "Open",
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


def _full_values(drafting, **extra):
    details = drafting.case_details()
    values = dict(details.get("values") or {})
    values.update({
        "client_name": "Sample Client",
        "pan": "AABCP1234F",
        "assessment_year": "2025-26",
        "forum": "ITAT",
        "authority": "Sample Authority",
        "order_date": "01-Oct-2026",
        "place": "New Delhi",
        "filing_date": "19-Dec-2026",
    })
    values.update(extra)
    return values


def test_new_draft_from_template_header_sections_checklist_and_persist(qapp, tmp_path):
    _page, drafting, vault = _open_drafting(tmp_path)
    try:
        draft = drafting.new_draft_from_template("itat_form_36")
        assert draft is not None
        assert drafting.current_draft_id() == draft["id"]
        assert "ITAT Appeal — Form 36" in drafting._template_info.text()
        assert "v1" in drafting._template_info.text()
        secs = drafting.sections()
        keys = [s["key"] for s in secs]
        assert keys[0] == "case_details"
        assert "facts" in keys and "grounds" in keys and "prayer" in keys
        timeline = next(s for s in secs if s["key"] == "timeline")
        assert timeline["included"] is False
        facts = next(s for s in secs if s["key"] == "facts")
        assert facts["included"] is True and facts["title"] == "Statement of Facts"
        assert drafting._sections_list.count() == len(secs)
        # Case details were prefilled from the synthetic case.
        details = drafting.case_details()
        assert details["values"]["client_name"] == "Sample Client"
        assert details["values"]["pan"] == "AABCP1234F"
        assert "Sample Client" in drafting._editor.plain_text()
        assert "{{client_name}}" not in drafting._editor.plain_text()

        # Missing place/filing_date: checklist not ready and export guard blocks.
        report = drafting.validation_report()
        assert report["ok"] is False
        assert {x["key"] for x in report["missing_fields"]} >= {
            "place", "filing_date"}
        assert "need attention" in drafting._checklist_label.text()
        target = tmp_path / "blocked.pdf"
        with pytest.raises(ValueError) as excinfo:
            drafting.export_pdf(str(target))
        assert "Checklist incomplete" in str(excinfo.value)
        assert not target.exists()

        # Fill case details, lock/approve fields, merge tokens and validate.
        values = _full_values(drafting)
        assert drafting.set_case_details(
            values, locked=["client_name"], approved=["client_name", "place"])
        drafting.flush_autosave()
        report2 = drafting.validation_report()
        assert report2["ok"] is True, report2
        assert drafting._checklist_label.text() == "Checklist: ready"
        text = drafting._editor.document().text_content()
        assert "{{place}}" not in text and "{{client_name}}" not in text
        assert "New Delhi" in text and "19-Dec-2026" in text
        stored = drafting.case_details()
        assert stored["locked"] == ["client_name"]
        assert stored["approved"] == ["client_name", "place"]
        table = next(s for s in drafting._editor.document().sections
                     if s.meta.get("section_key") == "case_details").blocks[0]
        assert table.kind == "table"
        assert ["Place", "New Delhi"] in table.rows

        # Export succeeds and includes the case details.
        out = tmp_path / "template-draft.pdf"
        result = drafting.export_pdf(str(out))
        assert result and result["page_count"] >= 1
        assert result["validation"]["ok"] is True
        import pymupdf
        with pymupdf.open(out) as pdf:
            pdf_text = "\n".join(p.get_text() for p in pdf)
        assert "Sample Client" in pdf_text
        assert "New Delhi" in pdf_text
        assert "Statement of Facts" in pdf_text

        # Close/reopen preserves template metadata, case details and checklist.
        drafting.close_store()
        from ui.litigation.page import LitigationPage
        page2 = LitigationPage(vault, lambda: list(CLIENTS))
        try:
            page2._switch(6)
            d2 = page2._drafting
            d2.on_shown()
            assert d2.open_draft(draft["id"]) is True
            assert "ITAT Appeal — Form 36" in d2._template_info.text()
            assert d2.case_details()["locked"] == ["client_name"]
            assert d2.validation_report()["ok"] is True
        finally:
            page2._drafting.close_store()
    finally:
        drafting.close_store()


def test_sections_navigator_toggle_reorder_add_remove_and_export_exclusion(qapp, tmp_path):
    _page, drafting, _vault = _open_drafting(tmp_path)
    try:
        draft = drafting.new_draft_from_template("hc_writ_226")
        assert draft
        drafting.set_case_details(_full_values(drafting))
        drafting.flush_autosave()
        secs = drafting.sections()
        by_key = {s["key"]: s for s in secs}
        facts, grounds = by_key["facts"], by_key["grounds"]
        assert drafting.move_section(facts["id"], 1) is True
        new_order = [s["key"] for s in drafting.sections()]
        assert new_order.index("facts") == new_order.index("grounds") + 1
        moved_facts_index = new_order.index("facts")
        assert drafting.move_section(facts["id"], 1) is True
        new_order = [s["key"] for s in drafting.sections()]
        assert new_order.index("facts") == moved_facts_index + 1

        # Exclude Facts from export; included state persists.
        assert drafting.set_section_included(facts["id"], False) is True
        assert next(s for s in drafting.sections() if s["id"] == facts["id"])["included"] is False
        drafting.flush_autosave()
        assert drafting.open_draft(draft["id"]) is True
        assert next(s for s in drafting.sections() if s["id"] == facts["id"])["included"] is False
        out = tmp_path / "excluded.pdf"
        result = drafting.export_pdf(str(out))
        assert result
        import pymupdf
        with pymupdf.open(out) as pdf:
            pdf_text = "\n".join(p.get_text() for p in pdf)
        assert "Facts" not in pdf_text.split("Grounds")[0].split("Case Details")[-1]
        assert "Grounds" in pdf_text and "Prayer" in pdf_text

        # Add, rename, reorder and remove a custom section.
        new_id = drafting.add_section("Additional Submissions")
        assert new_id
        assert any(s["title"] == "Additional Submissions"
                   for s in drafting.sections())
        assert drafting.rename_section(new_id, "Further Submissions") is True
        assert drafting.move_section(new_id, -1) is True
        assert drafting.remove_section(new_id) is True
        assert not any(s["id"] == new_id for s in drafting.sections())

        # Re-include Facts and verify export includes it again.
        assert drafting.set_section_included(facts["id"], True) is True
        drafting.flush_autosave()
        out2 = tmp_path / "included.pdf"
        drafting.export_pdf(str(out2))
        with pymupdf.open(out2) as pdf:
            text2 = "\n".join(p.get_text() for p in pdf)
        assert "Facts" in text2 and "Statement of Facts" not in text2
    finally:
        drafting.close_store()


def test_export_allow_unresolved_and_standard_items(qapp, tmp_path):
    _page, drafting, _vault = _open_drafting(tmp_path)
    try:
        draft = drafting.new_draft_from_template("cita_form_35")
        assert draft
        # Required placeholders remain when case details are not completed.
        out = tmp_path / "allow.pdf"
        drafting.export_pdf(str(out), allow_unresolved=True)
        assert out.is_file()
        import pymupdf
        with pymupdf.open(out) as pdf:
            text = "\n".join(p.get_text() for p in pdf)
        assert "{{" in text  # unresolved token intentionally exported

        # Standard prayer/ground insertion into the right sections.
        assert drafting.insert_standard_item(
            "prayer", {"id": "prayer_costs", "title": "Costs"}) is True
        assert drafting.insert_standard_item(
            "ground", {"id": "ground_jurisdiction",
                       "title": "Jurisdiction"}) is True
        doc_text = drafting._editor.document().text_content()
        assert "costs of the present proceedings" in doc_text.lower()
        assert "without jurisdiction" in doc_text.lower()
        prayer = next(s for s in drafting.sections() if s["key"] == "prayer")
        assert prayer["included"] is True
        # Resolve tokens from inserted standards via case details apply.
        drafting.set_case_details(_full_values(drafting))
        report = drafting.validation_report()
        assert report["ok"] is True, report
        drafting.flush_autosave()

        # Blank draft resets template info/checklist.
        blank = drafting.new_draft("Blank Draft")
        assert blank
        assert "Blank draft (no template)" in drafting._template_info.text()
        assert drafting.validation_report()["ok"] is True
    finally:
        drafting.close_store()
