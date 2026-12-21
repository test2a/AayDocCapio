"""F-131 Phase 3 — registries, numbering, cross-references and index data."""

from __future__ import annotations

from core.drafting.document import Block, DraftDocument, Section
from core.drafting.templates import TemplateLibrary, get_builtin_template
from core.drafting import numbering


def _sample_doc():
    facts = Section(
        title="Facts",
        blocks=[
            Block.heading("Facts", level=1),
            Block.paragraph("First fact paragraph."),
            Block.paragraph("Second fact paragraph."),
            Block.paragraph(""),
        ],
        meta={"section_key": "facts", "included": True},
    )
    grounds = Section(
        title="Grounds of Appeal",
        blocks=[
            Block.paragraph("Intro to grounds."),
            Block.numbered("Ground one."),
            Block.numbered("Ground two."),
            Block.numbered("Ground three."),
        ],
        meta={"section_key": "grounds", "included": True},
    )
    annexures = Section(
        title="Annexures",
        blocks=[Block.paragraph("Initial annexure placeholder.")],
        meta={"section_key": "annexures", "included": True},
    )
    submissions = Section(
        title="Submissions",
        blocks=[Block.paragraph("Submissions paragraph."),
                Block.numbered("Submission item.")],
        meta={"section_key": "submissions", "included": True},
    )
    return DraftDocument(title="Sample", sections=[
        facts, grounds, annexures, submissions])


def test_paragraph_numbers_exclude_non_body_and_number_for_export():
    doc = _sample_doc()
    nums = numbering.paragraph_numbers(doc)
    # facts paragraphs (2), submissions paragraph (1); empty paragraph,
    # heading, grounds, numbered list and annexures section excluded.
    assert list(nums.values()) == [1, 2, 3]
    facts_id = doc.sections[0].blocks[1].id
    subs_id = doc.sections[3].blocks[0].id
    assert nums[facts_id] == 1
    assert nums[subs_id] == 3
    numbered = numbering.number_paragraphs_for_export(doc)
    assert numbered.sections[0].blocks[1].text.startswith("1. First fact")
    assert numbered.sections[0].blocks[2].text.startswith("2. Second fact")
    assert numbered.sections[3].blocks[0].text.startswith("3. Submissions")
    # original untouched
    assert doc.sections[0].blocks[1].text == "First fact paragraph."


def test_grounds_registry_add_reorder_renumber_and_resolve():
    doc = _sample_doc()
    grounds = numbering.list_grounds(doc)
    assert [g["label"] for g in grounds] == ["G-1", "G-2", "G-3"]
    assert grounds[0]["text"] == "Ground one."
    gid1 = grounds[0]["id"]

    # Add a ground -> G-4.
    doc2, gid4 = numbering.add_ground(doc, "Ground four.", title="Fourth")
    g2 = numbering.list_grounds(doc2)
    assert len(g2) == 4
    assert g2[-1]["id"] == gid4 and g2[-1]["label"] == "G-4"

    # Insert a reference token and resolve it.
    doc3 = DraftDocument.from_dict(doc2.to_dict())
    doc3.sections[-1].blocks[0].text = f"See ground [[ground:{gid1}]] and [[ground:{gid4}]]."
    resolved = numbering.resolve_references(doc3)
    assert "See ground G-1 and G-4." in resolved.sections[-1].blocks[0].text

    # Move the first ground to the end -> G-1 becomes G-4/G-? and xref updates.
    moved = numbering.move_ground(doc3, gid1, 3)
    labels = {g["id"]: g["label"] for g in numbering.list_grounds(moved)}
    assert labels[gid1] == "G-4"
    assert labels[gid4] == "G-3"
    resolved2 = numbering.resolve_references(moved)
    assert f"See ground G-4 and G-3." in resolved2.sections[-1].blocks[0].text

    # Reorder explicitly and delete -> remaining renumber.
    order = [gid4] + [g["id"] for g in numbering.list_grounds(moved) if g["id"] != gid4]
    reordered = numbering.reorder_grounds(moved, order)
    assert numbering.list_grounds(reordered)[0]["id"] == gid4
    deleted = numbering.delete_ground(moved, gid1)
    remaining = numbering.list_grounds(deleted)
    assert len(remaining) == 3
    assert [g["label"] for g in remaining] == ["G-1", "G-2", "G-3"]

    updated = numbering.update_ground(doc2, gid4, text="Updated fourth", title="Updated")
    assert any(g["text"] == "Updated fourth" and g["title"] == "Updated"
               for g in numbering.list_grounds(updated))
    # Add to a doc with no grounds section creates one.
    empty = DraftDocument(title="Empty", sections=[Section(title="Facts", blocks=[])])
    added, gid = numbering.add_ground(empty, "New ground")
    assert numbering.list_grounds(added)[0]["label"] == "G-1"


def test_annexure_registry_labels_reorder_sync_and_resolution():
    doc = _sample_doc()
    doc2, a1 = numbering.add_annexure(
        doc, "Notice dated 01-Oct-2026", prefix="A",
        source_document_id="doc-1", notes="Notice copy")
    assert numbering.list_annexures(doc2)[0]["label"] == "A-1"
    doc3, p1 = numbering.add_annexure(
        doc2, "Paper book index", prefix="P", source_document_id="doc-2")
    doc4, a2 = numbering.add_annexure(
        doc3, "Order dated 01-Oct-2026", prefix="A",
        source_document_id="doc-3")
    labels = {a["id"]: a["label"] for a in numbering.list_annexures(doc4)}
    assert labels == {a1: "A-1", p1: "P-1", a2: "A-2"}

    doc5 = DraftDocument.from_dict(doc4.to_dict())
    doc5.sections[-1].blocks[0].text = f"Refer [[annexure:{a1}]] and [[annexure:{a2}]]."
    resolved = numbering.resolve_references(doc5)
    assert "Refer A-1 and A-2." in resolved.sections[-1].blocks[0].text

    # Move A-2 before A-1 -> labels swap in order and xrefs follow.
    moved = numbering.move_annexure(doc5, a2, -2)
    order = [a["id"] for a in numbering.list_annexures(moved)]
    assert order[0] == a2
    new_labels = {a["id"]: a["label"] for a in numbering.list_annexures(moved)}
    assert new_labels[a2] == "A-1" and new_labels[a1] == "A-2"
    resolved2 = numbering.resolve_references(moved)
    assert "Refer A-2 and A-1." in resolved2.sections[-1].blocks[0].text

    updated = numbering.update_annexure(doc4, a1, title="Renamed notice")
    assert any(a["title"] == "Renamed notice"
               for a in numbering.list_annexures(updated))
    deleted = numbering.delete_annexure(doc4, a1)
    del_labels = {a["id"]: a["label"] for a in numbering.list_annexures(deleted)}
    assert a1 not in del_labels and del_labels[a2] == "A-1"

    synced = numbering.sync_annexure_section(doc4)
    annex_sec = next(s for s in synced.sections
                     if s.meta.get("section_key") == "annexures")
    assert annex_sec.blocks[0].kind == "table"
    rows = annex_sec.blocks[0].rows
    assert rows[0] == ["Annexure", "Title", "Source document", "Notes"]
    assert any(r[0] == "A-1" and r[1] == "Notice dated 01-Oct-2026" for r in rows)
    assert any(r[0] == "P-1" for r in rows)

    reordered = numbering.reorder_annexures(doc4, [p1, a1, a2])
    assert [a["id"] for a in numbering.list_annexures(reordered)] == [p1, a1, a2]


def test_annexure_unused_missing_duplicate_checks():
    doc = _sample_doc()
    doc, a1 = numbering.add_annexure(
        doc, "Notice", prefix="A", source_document_id="doc-1")
    doc, a2 = numbering.add_annexure(
        doc, "Notice", prefix="A", source_document_id="doc-1")
    doc, a3 = numbering.add_annexure(doc, "Order", prefix="A",
                                     source_document_id="")
    report = numbering.validate_registries(
        doc, source_documents=[{"id": "doc-1", "status": "present"}])
    ax = report["annexures"]
    assert not ax["ok"]
    unused_ids = {a["id"] for a in ax["unused"]}
    missing_ids = {a["id"] for a in ax["missing"]}
    dup_ids = {a["id"] for a in ax["duplicate"]}
    assert {a1["id"] if isinstance(a1, dict) else a1}.isdisjoint(set())  # ids are strings
    assert a3 in missing_ids
    assert a1 in unused_ids and a2 in unused_ids and a3 in unused_ids
    assert len(dup_ids) >= 1

    # Add references and valid source doc -> missing/duplicate fixed for one.
    doc2 = DraftDocument.from_dict(doc.to_dict())
    doc2.sections[-1].blocks[0].text = (
        f"See [[annexure:{a1}]] and [[annexure:{a2}]].")
    report2 = numbering.validate_registries(
        doc2, source_documents=[{"id": "doc-1", "status": "present"}])
    assert {a["id"] for a in report2["annexures"]["unused"]} == {a3}

    # Source doc missing on disk is flagged as missing.
    doc3, a4 = numbering.add_annexure(
        _sample_doc(), "Lost doc", prefix="A", source_document_id="doc-missing")
    doc3.sections[-1].blocks[0].text = f"See [[annexure:{a4}]]."
    report3 = numbering.validate_registries(
        doc3, source_documents=[{"id": "doc-1", "status": "present"}])
    assert any(a["id"] == a4 for a in report3["annexures"]["missing"])


def test_authority_registry_citation_format_and_checks():
    assert numbering.citation_format_valid("(2024) 1 SCC 1")
    assert numbering.citation_format_valid("[2023] 150 ITR 10")
    assert numbering.citation_format_valid("AIR 2022 SC 123")
    assert numbering.citation_format_valid("(2024) 40 Taxmann.com 100")
    assert numbering.citation_format_valid("ITAT Order 2024")
    assert not numbering.citation_format_valid("Sample Authority 2024")
    assert numbering.citation_format_issue("") == "Citation is empty"

    doc = _sample_doc()
    doc, good = numbering.add_authority(
        doc, "(2024) 1 SCC 1", title="Sample Case", forum="SC", year=2024)
    doc, bad = numbering.add_authority(doc, "Sample Authority 2024",
                                       title="Invalid Format")
    doc = DraftDocument.from_dict(doc.to_dict())
    doc.sections[-1].blocks[0].text = (
        f"Relied on [[authority:{good}]] and freehand (2023) 150 ITR 10.")
    resolved = numbering.resolve_references(doc)
    assert "(2024) 1 SCC 1" in resolved.sections[-1].blocks[0].text

    report = numbering.validate_authorities(doc)
    assert not report["ok"]
    assert [a["id"] for a in report["invalid_format"]] == [bad]
    assert {a["id"] for a in report["not_cited"]} == {bad}
    assert "(2023) 150 ITR 10" in report["missing_from_library"]
    assert report["duplicates"] == []

    doc2, dup = numbering.add_authority(doc, "(2024) 1 SCC 1",
                                        title="Duplicate Case")
    report2 = numbering.validate_authorities(doc2)
    assert report2["duplicates"]

    doc3 = numbering.update_authority(doc, bad, citation="AIR 2020 SC 5")
    assert any(a["citation"] == "AIR 2020 SC 5"
               for a in numbering.list_authorities(doc3))
    doc4 = numbering.delete_authority(doc, bad)
    assert all(a["id"] != bad for a in numbering.list_authorities(doc4))

    toa = numbering.table_of_authorities(doc)
    by_id = {a["id"]: a for a in toa}
    assert by_id[good]["cited"] is True
    assert by_id[good]["format_valid"] is True
    assert by_id[bad]["cited"] is False


def test_cross_reference_validation_and_insertion():
    doc = _sample_doc()
    gid = numbering.list_grounds(doc)[0]["id"]
    doc, aid = numbering.add_annexure(doc, "Notice")
    doc, auth_id = numbering.add_authority(doc, "(2024) 1 SCC 1")
    para_id = doc.sections[0].blocks[1].id
    doc.sections[-1].blocks[0].text = (
        f"[[para:{para_id}]] [[ground:{gid}]] [[annexure:{aid}]] "
        f"[[authority:{auth_id}]] [[annexure:missing]] [[para:nope]]")
    refs = numbering.find_references(doc)
    assert len(refs) == 6
    report = numbering.validate_references(doc)
    assert report["ok"] is False
    assert {r["token"] for r in report["unresolved"]} == {
        "[[annexure:missing]]", "[[para:nope]]"}
    resolved = numbering.resolve_references(doc)
    text = resolved.sections[-1].blocks[0].text
    assert "[[annexure:missing]]" in text and "[[para:nope]]" in text
    assert "1" in text and "G-1" in text and "A-1" in text
    assert "(2024) 1 SCC 1" in text

    inserted = numbering.insert_reference(doc, "ground", gid,
                                          section_key="submissions")
    sub = next(s for s in inserted.sections
               if s.meta.get("section_key") == "submissions")
    assert f"[[ground:{gid}]]" in sub.blocks[0].text


def test_toc_and_index_builders():
    library = TemplateLibrary(None)
    from core.litigation.model import UnifiedCase
    case = UnifiedCase(
        uid="it:AABCP1234F:01:AY_2025_26", module="it",
        native_id="AABCP1234F:01:AY_2025_26", client_pan="AABCP1234F",
        client_name="Sample Client", title="Sample Proceeding",
        assessment_year="2025-26", status="Open", urgency="Low",
        case_type="notice", issued="01-Oct-2026")
    doc = library.instantiate(get_builtin_template("itat_form_36"), case)
    toc = numbering.build_toc(doc)
    assert any(e["title"] == "Statement of Facts" for e in toc)
    assert all({"title", "level", "block_id", "section_id"} <= set(e)
               for e in toc)
    doc, aid = numbering.add_annexure(doc, "Notice", prefix="A",
                                      source_document_id="doc-1")
    doc, auth_id = numbering.add_authority(doc, "[2023] 150 ITR 10")
    index = numbering.build_index(doc)
    assert {"toc", "paragraphs", "grounds", "annexures", "authorities"} <= set(index)
    assert index["annexures"][0]["label"] == "A-1"
    assert len(index["grounds"]) >= 3
    assert index["authorities"][0]["citation"] == "[2023] 150 ITR 10"
    assert numbering.annexure_index_entries(doc)[0]["title"] == "Notice"
