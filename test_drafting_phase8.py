"""F-131 Phase 8 — editable DOCX export and handoff tests.

Synthetic placeholder data only: Sample Client / AABCP1234F.
"""

from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
pytest.importorskip("pymupdf")
pytest.importorskip("docx")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.drafting.document import Block, DraftDocument, Section  # noqa: E402
from core.drafting.export.docx import (  # noqa: E402
    DocxOptions,
    render_draft_docx,
)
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


def test_render_draft_docx_blocks_styles_header_footer_and_image(tmp_path):
    from docx import Document
    img = _make_png(tmp_path / "receipt.png")
    doc = DraftDocument(title="Sample DOCX", sections=[
        Section(title="Facts", blocks=[
            Block.heading("BEFORE THE SAMPLE FORUM", level=1),
            Block.paragraph("The **notice** was issued on 01-Oct-2026."),
            Block.bullet("First bullet point"),
            Block.numbered("First numbered point"),
            Block.numbered("Second numbered point"),
            Block.table([["Date", "Event"], ["01-Oct-2026", "Notice issued"]]),
            Block.image(str(img), caption="Receipt copy"),
            Block.page_break(),
            Block.paragraph("AFTER_PAGE_BREAK"),
        ], meta={"section_key": "facts", "included": True}),
        Section(title="Excluded", blocks=[
            Block.paragraph("SHOULD_NOT_APPEAR"),
        ], meta={"included": False}),
    ])
    out = tmp_path / "sample.docx"
    result = render_draft_docx(
        doc, out, DocxOptions(
            title="Sample DOCX", header_text="Sample Client — AY 2025-26",
            footer_text="Draft", page_numbers=True))
    assert result["format"] == "docx"
    assert result["path"] == str(out) and os.path.isfile(out)
    assert result["tables"] == 1 and result["images"] == 1
    assert result["headings"] >= 2
    assert result["sha256"]

    with open(out, "rb") as handle:
        assert result["bytes"] == len(handle.read())
    d = Document(str(out))
    text = "\n".join(p.text for p in d.paragraphs)
    assert "BEFORE THE SAMPLE FORUM" in text
    assert "The notice was issued on 01-Oct-2026." in text
    assert "First bullet point" in text and "Second numbered point" in text
    assert "AFTER_PAGE_BREAK" in text
    assert "SHOULD_NOT_APPEAR" not in text
    assert "Receipt copy" in text
    # Tables and inline formatting preserved.
    assert len(d.tables) == 1
    assert d.tables[0].cell(0, 0).text == "Date"
    assert d.tables[0].cell(1, 1).text == "Notice issued"
    para = next(p for p in d.paragraphs if "The notice" in p.text)
    assert any(r.bold and "notice" in r.text for r in para.runs)
    # Header/footer and page-number fields.
    assert "Sample Client" in d.sections[0].header.paragraphs[0].text
    footer_xml = d.sections[0].footer.paragraphs[0]._p.xml
    assert "PAGE" in footer_xml and "NUMPAGES" in footer_xml
    assert "Draft" in d.sections[0].footer.paragraphs[0].text
    # Core properties and both a page break and inline image are present.
    assert d.core_properties.title == "Sample DOCX"
    assert d.core_properties.author == "AayDocCapio Drafting"
    assert 'w:type="page"' in d.element.xml
    assert len(d.inline_shapes) == 1


def test_docx_missing_image_placeholder_and_inline_marks(tmp_path):
    from docx import Document
    doc = DraftDocument(title="Placeholders", sections=[
        Section(title="Body", blocks=[
            Block.paragraph("Plain *italic* and **bold** text."),
            Block.image(str(tmp_path / "missing.png"), caption="Missing copy"),
        ], meta={"included": True}),
    ])
    out = tmp_path / "placeholders.docx"
    result = render_draft_docx(doc, out)
    assert result["images"] == 0
    d = Document(str(out))
    text = "\n".join(p.text for p in d.paragraphs)
    assert "[Image not found: missing.png]" in text
    assert "Missing copy" in text
    para = next(p for p in d.paragraphs if "Plain" in p.text)
    runs = {r.text: (r.bold, r.italic) for r in para.runs}
    assert runs["italic"][1] is True
    assert runs["bold"][0] is True


def test_page_export_docx_manifest_audit_versioning_and_shortcut(qapp, tmp_path):
    _page, drafting, _vault, _draft = _setup_draft(tmp_path)
    try:
        assert "Ctrl+Alt+E" in set(drafting.shortcut_sequences())
        assert drafting._export_docx_btn.accessibleName()
        assert not drafting._export_docx_btn.icon().isNull()
        assert drafting._export_docx_btn.isEnabled()
        out = tmp_path / "draft.docx"
        result = drafting.export_docx(out)
        assert result["format"] == "docx" and os.path.isfile(out)
        assert result["validation"]["ok"] is True
        assert drafting.last_docx_export()["path"] == str(out)
        assert verify_manifest(result["manifest_path"])["ok"] is True
        rows = drafting._store().list_action_audit(
            case_uid=drafting.current_case().uid, action="export.docx")
        assert rows
        assert "Exported DOCX" in drafting.save_state_text()
        # Rebuilding explicit path never silently overwrites.
        second = drafting.export_docx(out)
        assert second["path"] == str(tmp_path / "draft-v2.docx")
        assert os.path.isfile(second["path"])
        from docx import Document
        d = Document(str(out))
        text = "\n".join(p.text for p in d.paragraphs)
        assert "Sample Client" in text
        # Excluded sections/required validation still applies to DOCX too.
        drafting.insert_reference("annexure", "missing-annexure")
        drafting.flush_autosave()
        with pytest.raises(ValueError) as excinfo:
            drafting.export_docx(tmp_path / "blocked.docx")
        assert "Checklist incomplete" in str(excinfo.value)
        allowed = drafting.export_docx(
            tmp_path / "allowed.docx", allow_unresolved=True)
        assert allowed["format"] == "docx"
        assert allowed["validation"]["ok"] is False
    finally:
        drafting.close_store()
