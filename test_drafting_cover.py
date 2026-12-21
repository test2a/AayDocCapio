"""F-131 Phase 3 — cover page templates, fields and dialog."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.drafting.cover import (  # noqa: E402
    COVER_FIELDS,
    apply_cover_page,
    build_cover_blocks,
    case_cover_values,
    cover_page_info,
    cover_templates,
)
from core.drafting.document import Block, DraftDocument, Section  # noqa: E402
from core.drafting.templates import visible_document  # noqa: E402
from core.litigation.model import UnifiedCase  # noqa: E402
from ui.drafting.cover_ui import CoverPageDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _doc():
    return DraftDocument(title="Sample Draft", sections=[
        Section(title="Case Details", blocks=[Block.paragraph("Body")],
                meta={"section_key": "case_details", "included": True}),
        Section(title="Prayer", blocks=[Block.paragraph("Prayer")],
                meta={"section_key": "prayer", "included": True}),
    ])


def _case():
    return UnifiedCase(
        uid="it:AABCP1234F:01:AY_2025_26", module="it",
        native_id="AABCP1234F:01:AY_2025_26", client_pan="AABCP1234F",
        client_name="Sample Client", title="Sample Proceeding",
        assessment_year="2025-26", status="Open", urgency="Low",
        case_type="notice", issued="01-Oct-2026")


def test_cover_templates_and_case_values():
    templates = cover_templates()
    ids = {t["id"] for t in templates}
    assert {"default", "itat", "high_court", "gst"} <= ids
    assert len(COVER_FIELDS) >= 10
    vals = case_cover_values(_case(), {"respondent": "Sample Respondent",
                                       "place": "New Delhi"})
    assert vals["petitioner"] == "Sample Client"
    assert vals["forum"] == "Income Tax"
    assert vals["cause_title"] == "Sample Proceeding"
    assert vals["assessment_year"] == "2025-26"
    assert vals["respondent"] == "Sample Respondent"
    assert vals["place"] == "New Delhi"


def test_apply_cover_page_section_meta_fields_and_include_exclude():
    doc = _doc()
    fields = {
        "forum": "Income Tax Appellate Tribunal",
        "cause_title": "Sample Client v. Sample Authority",
        "petitioner": "Sample Client", "respondent": "Sample Authority",
        "case_number": "ITA/001/2026", "assessment_year": "2025-26",
        "authority": "Sample Authority", "advocate_name": "Sample Advocate",
        "filing_date": "19-Dec-2026", "place": "New Delhi",
    }
    covered = apply_cover_page(doc, "itat", fields, included=True)
    assert covered.sections[0].meta["section_key"] == "cover_page"
    assert covered.sections[0].title == "Cover Page"
    assert "IN THE INCOME TAX APPELLATE TRIBUNAL" in \
        covered.sections[0].blocks[0].text
    assert any(b.kind == "page_break" for b in covered.sections[0].blocks)
    info = cover_page_info(covered)
    assert info["template"] == "itat"
    assert info["included"] is True
    assert info["fields"]["place"] == "New Delhi"
    assert info["fields_defs"][0]["key"] == "forum"
    assert covered.meta["cover_page"]["template"] == "itat"
    text = covered.sections[0].blocks[0].text + \
        " ".join(str(c) for row in covered.sections[0].blocks[2].rows for c in row)
    assert "Sample Client" in str(covered.to_markdown())
    assert "{{" not in covered.to_markdown()

    # Applying twice updates the same cover section (no duplicate).
    covered2 = apply_cover_page(covered, "high_court", {"forum": "Delhi HC"})
    cover_sections = [s for s in covered2.sections
                      if s.meta.get("section_key") == "cover_page"]
    assert len(cover_sections) == 1
    # Existing fields persist when not overridden.
    assert covered2.meta["cover_page"]["fields"]["petitioner"] == "Sample Client"
    assert covered2.meta["cover_page"]["fields"]["forum"] == "Delhi HC"

    # Excluding cover removes it from the export-visible document.
    excluded = apply_cover_page(covered, "itat", fields, included=False)
    assert excluded.sections[0].meta["included"] is False
    visible = visible_document(excluded)
    assert all(s.meta.get("section_key") != "cover_page" for s in visible.sections)
    assert any(s.meta.get("section_key") == "prayer" for s in visible.sections)

    # Unknown template falls back to default; blank tokens become blank lines.
    fallback = apply_cover_page(doc, "unknown", {"forum": ""})
    assert fallback.meta["cover_page"]["template"] == "default"
    assert "{{forum}}" not in fallback.to_markdown()
    assert "____________" in fallback.to_markdown()


def test_cover_page_dialog_values_template_preview_and_theme(qapp):
    dlg = CoverPageDialog(
        {"petitioner": "Sample Client", "forum": "Sample Forum"},
        "default", True)
    assert dlg.template() == "default"
    assert dlg.included() is True
    assert dlg.values()["petitioner"] == "Sample Client"
    assert dlg.set_template("high_court") is True
    assert dlg.template() == "high_court"
    assert dlg.set_template("missing") is False
    dlg.set_values({"place": "New Delhi", "filing_date": "19-Dec-2026"})
    assert dlg.values()["place"] == "New Delhi"
    preview = dlg.preview_text()
    assert "IN THE HIGH COURT" in preview
    assert "Sample Client" in preview and "New Delhi" in preview
    dlg.set_included(False)
    assert dlg.included() is False
    dlg.repaint_theme()
    dlg.repaint_theme()
    dlg.accept()
