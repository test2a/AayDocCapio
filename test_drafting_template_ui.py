"""F-131 Phase 2 — template gallery/editor, case details and standards dialogs."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.drafting.store import DraftStore  # noqa: E402
from core.drafting.templates import (  # noqa: E402
    TemplateLibrary,
    get_builtin_template,
    standard_grounds,
    standard_prayers,
)
from ui.drafting.template_ui import (  # noqa: E402
    CaseDetailsDialog,
    StandardLibraryDialog,
    TemplateEditorDialog,
    TemplateGalleryDialog,
)


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def library(tmp_path):
    store = DraftStore(tmp_path / "drafting.db")
    try:
        yield TemplateLibrary(store)
        store.close()
    finally:
        try:
            store.close()
        except Exception:
            pass


def test_gallery_lists_previews_uses_and_duplicates(qapp, library):
    gallery = TemplateGalleryDialog(library)
    assert gallery._list.count() == 17
    assert gallery.select_template("itat_form_36") is True
    assert gallery.selected_template_id() == "itat_form_36"
    tpl = gallery.selected_template()
    assert tpl.name == "ITAT Appeal — Form 36"
    assert "Case Details" in gallery._preview.toPlainText()
    assert "ITAT" in gallery._meta_lbl.text()

    gallery._search.setText("GSTAT")
    assert gallery._list.count() == 1
    assert gallery.selected_template_id() == "gstat_apl_05"
    gallery._search.setText("")
    gallery._filter.setCurrentText("Built-in")
    assert gallery._list.count() == 17
    gallery._filter.setCurrentText("Custom")
    assert gallery._list.count() == 0
    gallery._filter.setCurrentText("All")

    seen = []
    gallery.templateChosen.connect(lambda t: seen.append(t))
    assert gallery.select_template("hc_writ_226") is True
    chosen = gallery.use_selected()
    assert chosen.id == "hc_writ_226" and seen and seen[0].id == "hc_writ_226"

    copy = gallery.duplicate_selected("Gallery Copy")
    assert copy.built_in is False and copy.name == "Gallery Copy"
    assert library.get(copy.id).name == "Gallery Copy"
    assert gallery.selected_template_id() == copy.id

    # Delete custom (no confirmation dialog); built-in cannot be deleted.
    assert gallery.delete_selected(confirm=False) is True
    assert library.get(copy.id) is None
    assert gallery.select_template("itat_form_36") is True
    assert gallery.delete_selected(confirm=False) is False

    gallery.repaint_theme()
    gallery.repaint_theme()


def test_gallery_export_import_roundtrip(qapp, library, tmp_path):
    gallery = TemplateGalleryDialog(library)
    gallery.select_template("cita_form_35")
    out = tmp_path / "exported-template.json"
    assert gallery.export_selected(str(out)) == str(out)
    assert out.is_file()
    imported = gallery.import_path(str(out))
    assert imported is not None
    assert imported.id != "cita_form_35"
    assert imported.built_in is False
    assert imported.name == "CIT(A) Appeal — Form 35"
    assert gallery.selected_template_id() == imported.id
    assert len(library.list_custom()) == 1


def test_gallery_edit_builtin_creates_custom_copy(qapp, library):
    builtin = get_builtin_template("itat_form_36")
    dlg = TemplateEditorDialog(library, builtin)
    dlg.set_name("Firm Copy of ITAT")
    saved = dlg.save_template()
    assert saved is not None
    assert saved.id != "itat_form_36"
    assert saved.built_in is False
    assert saved.name == "Firm Copy of ITAT"
    assert saved.version == 1
    assert library.get("itat_form_36").name == "ITAT Appeal — Form 36"
    assert library.get(saved.id).name == "Firm Copy of ITAT"


def test_template_editor_create_validate_preview_and_version(qapp, library):
    dlg = TemplateEditorDialog(library)
    dlg.set_name("Sample Custom Memo")
    dlg._forum_edit.setText("Sample Forum")
    dlg._case_type_edit.setText("Memo")
    fields_before = dlg._fields_table.rowCount()
    dlg.add_field("client_name", "Client name", required=True)
    dlg.add_field("order_date", "Order date", required=False)
    assert dlg._fields_table.rowCount() == fields_before + 2
    dlg.add_section("facts", "Facts", "The Appellant {{client_name}} filed on "
                                        "{{order_date}}.")
    idx = len(dlg._sections) - 1
    dlg.set_section_text(idx, "The Appellant {{client_name}} approached "
                              "{{forum}} on {{order_date}}.")
    assert "approached" in dlg.section_text(idx)
    preview = dlg.preview_text()
    assert "Sample Custom Memo" in preview
    assert "Facts" in preview
    assert "{{client_name}}" in preview  # unresolved in preview without values
    saved = dlg.save_template()
    assert saved is not None and saved.built_in is False
    assert saved.version == 1
    assert library.get(saved.id) is not None
    assert {f.key for f in saved.fields} >= {"client_name", "order_date"}
    assert any(s.title == "Facts" for s in saved.sections)

    # Editing the custom template increments its version and retains history.
    dlg2 = TemplateEditorDialog(library, saved)
    dlg2.set_name("Sample Custom Memo v2")
    dlg2.add_section("prayer", "Prayer", "Prayer text.")
    saved2 = dlg2.save_template()
    assert saved2 is not None
    assert saved2.version == 2
    assert saved2.name == "Sample Custom Memo v2"
    assert dlg2.remove_section(dlg2._section_list.count() - 1) is True
    # Reopen verify persisted version.
    assert library.get(saved2.id).version == 2
    assert len(library.get(saved2.id).meta.get("version_history") or []) == 1


def test_case_details_dialog_validation_lock_and_approve(qapp):
    fields = get_builtin_template("itat_form_36").fields
    required = [f.key for f in fields if f.required]
    dlg = CaseDetailsDialog(fields)
    missing = dlg.validate()
    assert set(required).issubset(set(missing))
    assert "Required fields missing" in dlg._error_lbl.text()

    values = dlg.values()
    values.update({"client_name": "Sample Client", "pan": "AABCP1234F",
                   "assessment_year": "2025-26", "forum": "ITAT",
                   "authority": "Sample Authority",
                   "order_date": "01-Oct-2026", "place": "New Delhi",
                   "filing_date": "19-Dec-2026"})
    dlg.set_values(values)
    assert dlg.values()["client_name"] == "Sample Client"
    assert dlg.validate() == []
    assert "Checklist complete" in dlg._error_lbl.text()
    dlg.set_locked("client_name", True)
    dlg.set_approved("place", True)
    assert dlg.locked_keys() == ["client_name"]
    assert dlg.approved_keys() == ["place"]
    dlg.repaint_theme()
    dlg.repaint_theme()


def test_standard_library_dialog_insert_signals(qapp):
    dlg = StandardLibraryDialog(standard_prayers(), standard_grounds())
    assert dlg._prayer_list.count() == len(standard_prayers())
    assert dlg._ground_list.count() == len(standard_grounds())
    received = []
    dlg.insertRequested.connect(lambda kind, item: received.append((kind, item)))

    assert dlg.select_kind("prayer") is True
    assert dlg.select_item("prayer_costs") is True
    selected = dlg.selected_item()
    assert selected["id"] == "prayer_costs"
    assert "costs" in dlg._preview.toPlainText().lower()
    assert dlg.insert_selected()["id"] == "prayer_costs"
    assert received[-1][0] == "prayer"

    dlg2 = StandardLibraryDialog(standard_prayers(), standard_grounds())
    got = []
    dlg2.insertRequested.connect(lambda kind, item: got.append((kind, item)))
    assert dlg2.select_kind("ground") is True
    assert dlg2.select_item("ground_jurisdiction") is True
    assert dlg2.insert_selected()["id"] == "ground_jurisdiction"
    assert got[-1][0] == "ground"
    dlg2.repaint_theme()
    dlg2.repaint_theme()
