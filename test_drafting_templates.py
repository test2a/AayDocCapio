"""F-131 Phase 2 — core template engine, merge fields, case details and library."""

from __future__ import annotations

import json
import os

import pytest

from core.drafting.document import Block, DraftDocument, Section
from core.drafting.store import DraftStore
from core.drafting.templates import (
    DEFAULT_CASE_FIELDS,
    Template,
    TemplateField,
    TemplateLibrary,
    TemplateSection,
    apply_case_details,
    builtin_templates,
    case_field_values,
    find_merge_fields,
    get_builtin_template,
    insert_standard_item,
    merge_fields,
    standard_grounds,
    standard_prayers,
    unresolved_fields,
    validate_case_details,
    validate_draft,
    visible_document,
)
from core.litigation.model import UnifiedCase

REQUIRED_PACKS = {
    "itat_form_36", "cita_form_35", "gst_apl_01", "gstat_apl_05",
    "hc_apl_08", "hc_writ_226",
}


def _case():
    return UnifiedCase(
        uid="it:AABCP1234F:01:AY_2025_26",
        module="it",
        native_id="AABCP1234F:01:AY_2025_26",
        client_pan="AABCP1234F",
        client_name="Sample Client",
        title="Assessment Proceeding u/s 143(3)",
        assessment_year="2025-26",
        status="Open",
        urgency="Low",
        case_type="notice",
        issued="01-Oct-2026",
        limitation="31-Dec-2026",
    )


def _filled_values(template: Template) -> dict:
    values = {}
    sample = {
        "client_name": "Sample Client",
        "pan": "AABCP1234F",
        "gstin": "00AAAAA0000A0Z0",
        "assessment_year": "2025-26",
        "period": "2025-26",
        "forum": "Sample Forum",
        "authority": "Sample Authority",
        "case_number": "APPEAL-001",
        "case_title": "Sample Client v. Sample Authority",
        "order_number": "ORDER-001",
        "order_date": "01-Oct-2026",
        "demand_amount": "125000",
        "limitation_date": "31-Dec-2026",
        "place": "New Delhi",
        "filing_date": "19-Dec-2026",
        "advocate_name": "Sample Advocate",
        "status": "Open",
    }
    for fld in template.fields:
        values[fld.key] = sample.get(fld.key, f"Sample {fld.key}")
    return values


def test_builtin_packs_present_and_serializable():
    packs = builtin_templates()
    ids = {t.id for t in packs}
    assert REQUIRED_PACKS.issubset(ids)
    # Also cover the other listed Phase 2 packs.
    for expected in ("synopsis", "written_submissions", "reply_scn",
                     "assessment_reply", "rectification", "cross_objections",
                     "additional_grounds", "condonation", "compilation_notes",
                     "case_summary", "hc_stay"):
        assert expected in ids
    assert len(packs) == len(ids) == 17
    for tpl in packs:
        assert tpl.built_in is True
        assert tpl.validate() == []
        assert tpl.sections and tpl.fields
        assert tpl.sections[0].meta is not None
        # No real-looking client identity stored in the template itself.
        text = tpl.to_json()
        assert "{{" in text
        assert "AABCP1234F" not in text
        restored = Template.from_json(tpl.to_json())
        assert restored.to_dict() == tpl.to_dict()
    assert get_builtin_template("itat_form_36").name == "ITAT Appeal — Form 36"
    assert get_builtin_template("missing") is None


def test_every_builtin_instantiates_and_validates_when_filled():
    library = TemplateLibrary(None)
    for tpl in builtin_templates():
        doc = library._instantiate_values(tpl, _filled_values(tpl))
        report = validate_draft(doc)
        assert report["ok"] is True, (tpl.id, report)
        assert report["unresolved_fields"] == []
        assert doc.meta["template_id"] == tpl.id
        assert doc.meta["template_name"] == tpl.name
        assert doc.meta["template_version"] == tpl.version
        assert doc.meta["case_details"]["values"]["client_name"] == "Sample Client"
        cd_section = next(s for s in doc.sections
                          if s.meta.get("section_key") == "case_details")
        assert cd_section.blocks and cd_section.blocks[0].kind == "table"
        rows = cd_section.blocks[0].rows
        assert rows[0] == ["Field", "Details"]
        assert ["Client / Appellant name", "Sample Client"] in rows


def test_merge_fields_and_case_values():
    case = _case()
    vals = case_field_values(case, {"order_number": "ORDER-9",
                                    "demand_amount": "125000"})
    assert vals["client_name"] == "Sample Client"
    assert vals["pan"] == "AABCP1234F"
    assert vals["gstin"] == ""
    assert vals["assessment_year"] == "2025-26"
    assert vals["forum"] == "Income Tax"
    assert vals["authority"] == "Assessment Proceeding u/s 143(3)"
    assert vals["order_date"] == "01-Oct-2026"
    assert vals["limitation_date"] == "31-Dec-2026"
    assert vals["order_number"] == "ORDER-9"
    assert vals["demand_amount"] == "125000"

    assert merge_fields("Hello {{ client_name }} ({{pan}})", vals) == \
        "Hello Sample Client (AABCP1234F)"
    assert merge_fields("Missing {{missing_key}}", vals) == "Missing {{missing_key}}"
    assert merge_fields("Blank {{order_number}}", {"order_number": ""}) == \
        "Blank {{order_number}}"
    assert find_merge_fields("A {{a}} B {{ b }} C {{a}}") == ["a", "b"]


def test_apply_case_details_rebuilds_section_and_validation():
    tpl = get_builtin_template("itat_form_36")
    lib = TemplateLibrary(None)
    doc = lib.instantiate(tpl, _case())
    report = validate_draft(doc)
    assert report["ok"] is False
    missing_keys = {x["key"] for x in report["missing_fields"]}
    assert {"place", "filing_date"}.issubset(missing_keys)
    assert "place" in report["unresolved_fields"]
    assert any(item["kind"] == "field" and not item["ok"]
               for item in report["items"])

    values = dict(doc.meta["case_details"]["values"])
    values["place"] = "New Delhi"
    values["filing_date"] = "19-Dec-2026"
    updated = apply_case_details(
        doc, doc.meta["template_fields"], values,
        locked=["client_name"], approved=["client_name", "place"])
    assert updated.meta["case_details"]["locked"] == ["client_name"]
    assert updated.meta["case_details"]["approved"] == ["client_name", "place"]
    assert "{{place}}" not in updated.text_content()
    assert "New Delhi" in updated.text_content()
    report2 = validate_draft(updated)
    assert report2["ok"] is True, report2

    # Missing required values are reported by key.
    assert validate_case_details(tpl.fields, {"client_name": "Sample Client"})
    assert validate_case_details(tpl.fields, _filled_values(tpl)) == []

    # A required section emptied is flagged.
    for section in updated.sections:
        if section.meta.get("section_key") == "grounds":
            section.blocks = []
    r3 = validate_draft(updated)
    assert r3["ok"] is False and r3["missing_sections"]
    assert r3["missing_sections"][0]["key"] == "grounds"


def test_visible_document_respects_included_flag():
    tpl = get_builtin_template("itat_form_36")
    lib = TemplateLibrary(None)
    doc = lib.instantiate(tpl, _case(), _filled_values(tpl))
    timeline = next(s for s in doc.sections
                    if s.meta.get("section_key") == "timeline")
    assert timeline.meta.get("included") is False
    visible = visible_document(doc)
    assert all(s.meta.get("key") != "timeline" for s in visible.sections)
    assert not any(s.meta.get("section_key") == "timeline"
                   for s in visible.sections)
    assert any(s.meta.get("section_key") == "facts"
               for s in visible.sections)
    # Original doc is unchanged.
    assert any(s.meta.get("section_key") == "timeline"
               for s in doc.sections)


def test_library_custom_save_version_duplicate_delete_import_export(tmp_path):
    db_path = tmp_path / "drafting.db"
    store = DraftStore(db_path)
    try:
        lib = TemplateLibrary(store)
        base_count = len(lib.list_all())
        assert base_count == 17
        assert lib.count() == 17
        assert lib.list_custom() == []

        # Duplicate built-in -> custom.
        copy = lib.duplicate("itat_form_36", "Firm ITAT Appeal")
        assert copy.built_in is False
        assert copy.id != "itat_form_36"
        assert copy.name == "Firm ITAT Appeal"
        assert copy.version == 1
        assert len(lib.list_custom()) == 1
        assert lib.get(copy.id).name == "Firm ITAT Appeal"

        # Edit and bump version: history retains previous version.
        copy.description = "Custom firm template"
        saved = lib.save(copy, bump_version=True)
        assert saved.version == 2
        history = saved.meta.get("version_history") or []
        assert len(history) == 1
        assert history[0]["version"] == 1
        assert lib.get(copy.id).version == 2

        # Save without bump keeps current version.
        copy.sections[0].title = "Case Particulars"
        saved2 = lib.save(copy, bump_version=False)
        assert saved2.version == 2
        assert saved2.sections[0].title == "Case Particulars"

        # Export/import JSON creates a new custom copy.
        exported = lib.export_template(copy.id)
        data = json.loads(exported)
        assert data["name"] == "Firm ITAT Appeal"
        imported = lib.import_template(exported, name_suffix="Imported")
        assert imported.id not in (copy.id, "itat_form_36")
        assert imported.built_in is False
        assert imported.name.endswith("Imported")
        imported_from_json = lib.import_template(Template.from_dict(data))
        assert imported_from_json.id != imported.id

        # Built-in cannot be saved over or deleted.
        builtin = lib.get("itat_form_36")
        with pytest.raises(ValueError):
            lib.save(builtin)
        assert lib.delete("itat_form_36") is False
        assert lib.delete(copy.id) is True
        assert lib.get(copy.id) is None
        assert lib.delete("does-not-exist") is False

        # Persistence across reopen.
        copy2 = lib.duplicate("cita_form_35", "Persisted Custom")
        lib.save(copy2, bump_version=True)
        store.close()
        store = DraftStore(db_path)
        lib2 = TemplateLibrary(store)
        names = {t.name for t in lib2.list_custom()}
        assert "Persisted Custom" in names
        assert len(lib2.list_custom()) >= 1
    finally:
        store.close()


def test_library_instantiate_preview_and_standard_items(tmp_path):
    store = DraftStore(tmp_path / "d.db")
    try:
        lib = TemplateLibrary(store)
        case = _case()
        doc = lib.instantiate("itat_form_36", case)
        assert doc.title == "ITAT Appeal — Form 36"
        assert doc.meta["template_id"] == "itat_form_36"
        assert any(s.title == "Statement of Facts" for s in doc.sections)
        values = case_field_values(case, {"place": "New Delhi",
                                          "filing_date": "19-Dec-2026"})
        doc2 = lib.instantiate("itat_form_36", case, values, title="Sample Appeal")
        assert doc2.title == "Sample Appeal"
        assert validate_draft(doc2)["ok"] is True
        preview = lib.render_preview("itat_form_36", {"client_name": "Sample Client"})
        assert "# ITAT Appeal — Form 36" in preview
        assert "Case Details" in preview
        assert "Sample Client" in preview
        with pytest.raises(KeyError):
            lib.instantiate("missing_template", case)

        prayers = standard_prayers()
        grounds = standard_grounds()
        assert len(prayers) >= 5 and len(grounds) >= 5
        assert all({"id", "title", "text"} <= set(p) for p in prayers)
        assert any(p["id"] == "prayer_costs" for p in prayers)
        assert any(g["id"] == "ground_jurisdiction" for g in grounds)

        updated = insert_standard_item(doc2, "prayer_costs", kind="prayer")
        prayer_section = next(s for s in updated.sections
                              if s.title == "Prayer")
        assert any("costs of the present proceedings" in b.text
                   for b in prayer_section.blocks)
        updated2 = insert_standard_item(
            updated, "ground_jurisdiction", kind="ground")
        grounds_section = next(s for s in updated2.sections
                               if s.meta.get("section_key") == "grounds")
        assert any("without jurisdiction" in b.text
                   for b in grounds_section.blocks)
        # Insert into a new section when the target does not exist.
        trimmed = DraftDocument(
            title="No sections",
            sections=[Section(title="Facts", blocks=[Block.paragraph("Facts")],
                              meta={"section_key": "facts"})],
        )
        added = insert_standard_item(trimmed, "prayer_allow_appeal",
                                     kind="prayer")
        assert any(s.title == "Prayer" for s in added.sections)
    finally:
        store.close()
