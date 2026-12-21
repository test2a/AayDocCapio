"""F-131 Phase 3 — shell integration: registries, xrefs, cover page, export."""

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


def _full_values(drafting, **extra):
    values = dict(drafting.case_details().get("values") or {})
    values.update({
        "client_name": "Sample Client", "pan": "AABCP1234F",
        "assessment_year": "2025-26", "forum": "ITAT",
        "authority": "Sample Authority", "order_date": "01-Oct-2026",
        "place": "New Delhi", "filing_date": "19-Dec-2026",
    })
    values.update(extra)
    return values


def _ready_template_draft(drafting, template_id="itat_form_36"):
    draft = drafting.new_draft_from_template(template_id)
    assert draft is not None
    drafting.set_case_details(_full_values(drafting))
    drafting.flush_autosave()
    return draft


def test_annexure_registry_xrefs_renumber_warnings_and_export(qapp, tmp_path):
    _page, drafting, _vault = _open_drafting(tmp_path)
    try:
        draft = _ready_template_draft(drafting)
        doc_id = drafting.documents()[0]["id"]
        second_doc = tmp_path / "Order copy.pdf"
        _make_pdf(second_doc, "Sample order u/s 143(3) AABCP1234F")
        drafting.add_files([str(second_doc)])
        doc_ids = [d["id"] for d in drafting.documents()]
        assert len(doc_ids) >= 2
        doc_id_2 = next(d["id"] for d in drafting.documents()
                        if d["filename"] == "Order copy.pdf")
        a1 = drafting.add_annexure(
            "Notice dated 01-Oct-2026", prefix="A",
            source_document_id=doc_id, notes="Received copy")
        a2 = drafting.add_annexure(
            "Order dated 01-Dec-2026", prefix="A",
            source_document_id=doc_id_2)
        assert a1 and a2
        assert [a["label"] for a in drafting.annexures()] == ["A-1", "A-2"]
        # Synced annexure section table exists in draft doc.
        annex_sec = next(s for s in drafting._editor.document().sections
                         if s.meta.get("section_key") == "annexures")
        assert annex_sec.blocks[0].kind == "table"
        assert any(r[0] == "A-1" for r in annex_sec.blocks[0].rows)

        # Unused/missing warnings show up before references are inserted.
        report = drafting.validation_report()
        assert report["ok"] is True
        assert report["registry_issues"]
        assert any("Unused annexure" in x for x in report["registry_issues"])
        assert "warning" in drafting._checklist_label.text()

        # Insert cross-references into prayer and resolve in export.
        assert drafting.insert_reference("annexure", a1,
                                         section_key="prayer") is True
        assert drafting.insert_reference("annexure", a2,
                                         section_key="prayer") is True
        drafting.flush_autosave()
        report2 = drafting.validation_report()
        assert report2["registry_issues"] == []
        assert drafting._checklist_label.text() == "Checklist: ready"
        resolved_doc = drafting._numbering().resolve_references(
            drafting._editor.document())
        assert "A-1" in resolved_doc.text_content()
        assert "A-2" in resolved_doc.text_content()
        assert "[[annexure:" not in resolved_doc.text_content()

        out = tmp_path / "annexures.pdf"
        result = drafting.export_pdf(str(out))
        assert result
        import pymupdf
        with pymupdf.open(out) as pdf:
            text = "\n".join(p.get_text() for p in pdf)
        assert "A-1" in text and "A-2" in text
        assert "[[" not in text

        # Reorder A-2 before A-1: labels swap and draft xrefs follow.
        assert drafting.move_annexure(a2, -1) is True
        order = [a["id"] for a in drafting.annexures()]
        assert order[0] == a2
        assert {a["id"]: a["label"] for a in drafting.annexures()}[a2] == "A-1"
        drafting.flush_autosave()
        resolved = drafting._numbering().resolve_references(
            drafting._editor.document())
        assert "A-1" in resolved.text_content()
        out2 = tmp_path / "annexures-reordered.pdf"
        drafting.export_pdf(str(out2))
        with pymupdf.open(out2) as pdf:
            text2 = "\n".join(p.get_text() for p in pdf)
        assert "A-1" in text2 and "[[annexure:" not in text2

        # Remove one annexure -> remaining renumbers to A-1.
        assert drafting.remove_annexure(a1) is True
        assert [a["label"] for a in drafting.annexures()] == ["A-1"]
        assert drafting.annexures()[0]["id"] == a2
    finally:
        drafting.close_store()


def test_grounds_authorities_paragraph_numbering_and_unresolved_guard(qapp, tmp_path):
    _page, drafting, _vault = _open_drafting(tmp_path)
    try:
        draft = _ready_template_draft(drafting)
        grounds = drafting.grounds()
        assert [g["label"] for g in grounds][:2] == ["G-1", "G-2"]
        gid = grounds[0]["id"]
        new_gid = drafting.add_ground("Additional ground on record.")
        assert new_gid
        assert drafting.grounds()[-1]["label"] == "G-4"
        assert drafting.move_ground(new_gid, -3) is True
        labels = {g["id"]: g["label"] for g in drafting.grounds()}
        assert labels[new_gid] == "G-1" and labels[gid] == "G-2"
        drafting.update_ground(new_gid, text="Updated ground text.")
        assert any(g["text"] == "Updated ground text."
                   for g in drafting.grounds())
        drafting.remove_ground(new_gid)
        assert len(drafting.grounds()) == 3

        auth_id = drafting.add_authority(
            "(2024) 1 SCC 1", title="Sample Case", forum="SC", year=2024)
        assert auth_id
        bad_id = drafting.add_authority("Sample Authority 2024")
        report = drafting.validation_report()
        assert any("Invalid citation format" in x
                   for x in report["registry_issues"])
        assert any("Authority not cited" in x
                   for x in report["registry_issues"])
        assert drafting.insert_reference(
            "authority", auth_id, section_key="submissions") is True
        assert drafting.update_authority(
            bad_id, citation="AIR 2020 SC 5") is True
        assert drafting.remove_authority(bad_id) is True
        drafting.flush_autosave()

        # Paragraph numbering + paragraph cross-reference.
        doc = drafting._editor.document()
        facts = next(s for s in doc.sections
                     if s.meta.get("section_key") == "facts")
        para_block = next(b for b in facts.blocks if b.kind == "paragraph")
        assert para_block.text
        assert drafting.set_paragraph_numbering(True) is True
        assert drafting.paragraph_numbering_enabled() is True
        assert drafting.insert_reference("para", para_block.id,
                                         section_key="facts") is True
        drafting.flush_autosave()
        out = tmp_path / "numbered.pdf"
        result = drafting.export_pdf(str(out))
        assert result
        import pymupdf
        with pymupdf.open(out) as pdf:
            text = "\n".join(p.get_text() for p in pdf)
        assert "Sample Case" not in text or "(2024) 1 SCC 1" in text
        assert "[[" not in text
        assert "[[para:" not in text
        assert "1." in text

        # Unresolved reference is reported and blocks export unless allowed.
        assert drafting.insert_reference("annexure", "missing-annexure") is True
        drafting.flush_autosave()
        rep = drafting.validation_report()
        assert rep["ok"] is False
        assert any(r["token"] == "[[annexure:missing-annexure]]"
                   for r in rep["unresolved_references"])
        assert "need attention" in drafting._checklist_label.text()
        blocked = tmp_path / "blocked.pdf"
        with pytest.raises(ValueError):
            drafting.export_pdf(str(blocked))
        assert not blocked.exists()
        allowed = tmp_path / "allowed.pdf"
        drafting.export_pdf(str(allowed), allow_unresolved=True)
        assert allowed.is_file()
    finally:
        drafting.close_store()


def test_cover_page_include_exclude_persistence_and_registry_persistence(qapp, tmp_path):
    _page, drafting, vault = _open_drafting(tmp_path)
    try:
        draft = _ready_template_draft(drafting)
        fields = {
            "forum": "Delhi High Court",
            "cause_title": "Sample Client v. Sample Authority",
            "petitioner": "Sample Client",
            "respondent": "Sample Authority",
            "case_number": "W.P.(C) 1/2026",
            "assessment_year": "2025-26",
            "authority": "Sample Authority",
            "advocate_name": "Sample Advocate",
            "filing_date": "19-Dec-2026",
            "place": "New Delhi",
        }
        assert drafting.set_cover_page("high_court", fields, True) is True
        secs = drafting.sections()
        assert secs[0]["key"] == "cover_page" and secs[0]["title"] == "Cover Page"
        info = drafting.cover_info()
        assert info["template"] == "high_court"
        assert info["fields"]["place"] == "New Delhi"
        assert info["included"] is True
        drafting.flush_autosave()
        out = tmp_path / "covered.pdf"
        drafting.export_pdf(str(out))
        import pymupdf
        with pymupdf.open(out) as pdf:
            text = "\n".join(p.get_text() for p in pdf)
        assert "IN THE HIGH COURT" in text
        assert "Delhi High Court" in text and "Sample Advocate" in text

        # Exclude cover page -> omitted from PDF.
        assert drafting.set_cover_page("high_court", fields, False) is True
        drafting.flush_autosave()
        out2 = tmp_path / "no-cover.pdf"
        drafting.export_pdf(str(out2))
        with pymupdf.open(out2) as pdf:
            text2 = "\n".join(p.get_text() for p in pdf)
        assert "IN THE HIGH COURT" not in text2
        assert "Sample Advocate" not in text2

        # Registry + cover + paragraph numbering persist across reopen.
        a_id = drafting.add_annexure("Notice", prefix="A",
                                     source_document_id=drafting.documents()[0]["id"])
        auth_id = drafting.add_authority("(2024) 1 SCC 1")
        drafting.set_paragraph_numbering(True)
        drafting.flush_autosave()
        drafting.close_store()
        from ui.litigation.page import LitigationPage
        page2 = LitigationPage(vault, lambda: list(CLIENTS))
        try:
            page2._switch(6)
            d2 = page2._drafting
            d2.on_shown()
            assert d2.open_draft(draft["id"]) is True
            assert [a["id"] for a in d2.annexures()] == [a_id]
            assert [a["id"] for a in d2.authorities()] == [auth_id]
            assert d2.cover_info()["template"] == "high_court"
            assert d2.cover_info()["included"] is False
            assert d2.paragraph_numbering_enabled() is True
            assert d2.sections()[0]["key"] == "cover_page"
        finally:
            page2._drafting.close_store()
    finally:
        drafting.close_store()
