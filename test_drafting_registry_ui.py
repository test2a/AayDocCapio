"""F-131 Phase 3 — registry/index dialog tests."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.drafting.document import Block, DraftDocument, Section  # noqa: E402
from ui.drafting.registry_ui import RegistryIndexDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _doc():
    return DraftDocument(title="Sample", sections=[
        Section(title="Facts", blocks=[Block.paragraph("Fact text.")],
                meta={"section_key": "facts", "included": True}),
        Section(title="Grounds of Appeal",
                blocks=[Block.numbered("Ground one.")],
                meta={"section_key": "grounds", "included": True}),
        Section(title="Annexures", blocks=[],
                meta={"section_key": "annexures", "included": True}),
        Section(title="Submissions", blocks=[Block.paragraph("Submissions.")],
                meta={"section_key": "submissions", "included": True}),
    ])


def test_registry_dialog_annexures_grounds_authorities_and_index(qapp):
    dlg = RegistryIndexDialog(_doc(), source_documents=[
        {"id": "doc-1", "status": "present"},
        {"id": "doc-2", "status": "present"},
    ])
    assert dlg.grounds()[0]["label"] == "G-1"
    assert dlg.annexures() == []

    a1 = dlg.add_annexure("Notice", prefix="A", source_document_id="doc-1",
                          notes="Copy")
    a2 = dlg.add_annexure("Order", prefix="A", source_document_id="doc-2")
    assert [a["label"] for a in dlg.annexures()] == ["A-1", "A-2"]
    assert dlg.update_annexure(a1, title="Notice renamed") is True
    assert dlg.move_annexure(a2, -1) is True
    order = [a["id"] for a in dlg.annexures()]
    assert order[0] == a2
    assert dlg.annexures()[1]["label"] == "A-2"
    assert dlg.remove_annexure(a1) is True
    assert [a["id"] for a in dlg.annexures()] == [a2]

    gid = dlg.add_ground("Ground two.")
    assert [g["label"] for g in dlg.grounds()] == ["G-1", "G-2"]
    assert dlg.update_ground(gid, text="Ground two updated") is True
    assert dlg.move_ground(gid, -1) is True
    assert dlg.grounds()[0]["id"] == gid
    assert dlg.grounds()[0]["label"] == "G-1"
    assert dlg.remove_ground(gid) is True
    assert len(dlg.grounds()) == 1

    auth = dlg.add_authority("(2024) 1 SCC 1", title="Sample Case")
    bad = dlg.add_authority("Sample Authority 2024")
    assert len(dlg.authorities()) == 2
    assert dlg.update_authority(auth, title="Updated Case") is True
    report = dlg.validation_report()
    assert [a["id"] for a in report["authorities"]["invalid_format"]] == [bad]
    assert any(a["id"] == auth for a in report["authorities"]["not_cited"])
    assert dlg.remove_authority(bad) is True
    assert len(dlg.authorities()) == 1

    received = []
    dlg.insertRequested.connect(lambda kind, ref_id: received.append((kind, ref_id)))
    assert dlg.insert_reference("authority", auth,
                               section_key="submissions") is True
    assert received == [("authority", auth)]
    result = dlg.result_document()
    sub = next(s for s in result.sections
               if s.meta.get("section_key") == "submissions")
    assert f"[[authority:{auth}]]" in sub.blocks[0].text

    dlg.set_paragraph_numbering(True)
    assert dlg.paragraph_numbering() is True
    assert dlg.result_document().meta["number_paragraphs"] is True
    index = dlg.index_data()
    assert {"toc", "paragraphs", "grounds", "annexures", "authorities"} <= set(index)
    assert "TABLE OF CONTENTS / INDEX" in dlg._index_view.toPlainText()
    assert dlg._annex_list.count() == 1
    assert dlg._grounds_list.count() == 1
    assert dlg._auth_list.count() == 1
    dlg.repaint_theme()
    dlg.repaint_theme()
    dlg.accept()
