"""F-131 Phase 6 — case bundle builder core tests."""

from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
pytest.importorskip("pymupdf")
pytest.importorskip("pikepdf")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.drafting import numbering  # noqa: E402
from core.drafting.document import Block, DraftDocument, Section  # noqa: E402
from core.drafting.export.bundle_builder import (  # noqa: E402
    BundleOptions,
    EFILING_PRESETS,
    build_bundle,
    suggest_bundle_filename,
    validate_bundle_plan,
)
from core.drafting.export.manifest import verify_manifest  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _make_pdf(path, pages_text):
    import pymupdf
    doc = pymupdf.open()
    try:
        for text in pages_text:
            page = doc.new_page(width=595, height=842)
            page.insert_text((72, 72), text, fontsize=12)
        doc.save(str(path))
    finally:
        doc.close()
    return str(path)


def _make_png(path, text="IMAGE ANNEXURE"):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (600, 200), "white")
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), text, fill="black")
    img.save(str(path), "PNG")
    return str(path)


def _fixture(tmp_path):
    pdf_path = _make_pdf(tmp_path / "appeal-order.pdf",
                         ["ANNEXURE PDF PAGE ONE", "ANNEXURE PDF PAGE TWO"])
    image_path = _make_png(tmp_path / "receipt.png")
    txt_path = tmp_path / "notes.txt"
    txt_path.write_text("unsupported text document", encoding="utf-8")
    docs = [
        {"id": "doc-1", "case_uid": "it:CASE", "path": pdf_path,
         "exists": True, "format": "pdf", "title": "Appeal Order",
         "filename": "appeal-order.pdf", "status": "present",
         "sha256": "aa" * 32},
        {"id": "doc-2", "case_uid": "it:CASE", "path": image_path,
         "exists": True, "format": "image", "title": "Receipt Image",
         "filename": "receipt.png", "status": "present",
         "sha256": "bb" * 32},
        {"id": "doc-3", "case_uid": "it:CASE", "path": str(txt_path),
         "exists": True, "format": "text", "title": "Notes Text",
         "filename": "notes.txt", "status": "present",
         "sha256": "cc" * 32},
    ]
    doc = DraftDocument(title="Sample Bundle Draft", sections=[
        Section(title="Cover Page", blocks=[
            Block.heading("BEFORE THE SAMPLE FORUM", level=1),
            Block.paragraph("Sample Client v. Sample Authority"),
        ], meta={"section_key": "cover_page", "included": True}),
        Section(title="Case Details", blocks=[
            Block.table([["Client", "Sample Client"],
                         ["Case No.", "ITA/001/2026"]])],
            meta={"section_key": "case_details", "included": True}),
        Section(title="Facts", blocks=[
            Block.paragraph("FACTS_UNIQUE_MARKER: The notice dated 01-Oct-2026 "
                            "raised a demand of 125000."),
            Block.paragraph("See annexure [[annexure:__A1__]]."),
        ], meta={"section_key": "facts", "included": True}),
        Section(title="Grounds of Appeal", blocks=[
            Block.numbered("The notice is without jurisdiction."),
        ], meta={"section_key": "grounds", "included": True}),
        Section(title="Timeline / List of Dates", blocks=[
            Block.table([["Date", "Event", "Source"],
                         ["01-Oct-2026", "Notice issued", "Notice"]]),
        ], meta={"section_key": "timeline", "included": True}),
        Section(title="Annexures", blocks=[], meta={
            "section_key": "annexures", "included": True}),
    ])
    doc.meta["case_details"] = {
        "values": {
            "client_name": "Sample Client",
            "case_number": "ITA/001/2026",
            "case_title": "Sample Client v. Sample Authority",
            "assessment_year": "2025-26",
            "authority": "Sample Authority",
            "place": "New Delhi",
        },
        "locked": [], "approved": [],
    }
    doc.meta["template_fields"] = []
    doc, a1 = numbering.add_annexure(
        doc, "Appeal Order", prefix="A", source_document_id="doc-1",
        notes="Two-page order")
    doc, a2 = numbering.add_annexure(
        doc, "Receipt Image", prefix="A", source_document_id="doc-2")
    # Replace the placeholder cross-reference with the real annexure id.
    for block in doc.iter_blocks():
        if "__A1__" in block.text:
            block.text = block.text.replace("__A1__", a1)
    doc, auth_id = numbering.add_authority(
        doc, "(2024) 1 SCC 1", title="Sample Case", forum="SC", year=2024)
    doc = DraftDocument.from_dict(json.loads(json.dumps(doc.to_dict())))
    doc.sections[3].blocks[0].text = (
        "The notice is without jurisdiction; rely on "
        f"[[authority:{auth_id}]].")
    return doc, docs, {"a1": a1, "a2": a2, "auth": auth_id,
                       "pdf": pdf_path, "image": image_path}


def _all_text(path):
    import pymupdf
    with pymupdf.open(path) as pdf:
        return [p.get_text() for p in pdf]


def test_presets_options_and_filename_patterns(tmp_path):
    assert {"default", "itat", "gst", "gstat", "high_court"} <= set(EFILING_PRESETS)
    for preset in EFILING_PRESETS.values():
        assert preset.max_size_mb > 0
        assert preset.naming_pattern
        assert preset.bookmarks is True and preset.searchable is True
    doc, docs, ids = _fixture(tmp_path)
    opts = BundleOptions(preset="itat", title="Sample Bundle")
    name = suggest_bundle_filename(opts, doc)
    assert name == "ITA_001_2026_ITA_v1.pdf"
    opts2 = BundleOptions(preset="gst", title="Appeal / Memo", version=3)
    name2 = suggest_bundle_filename(opts2, doc)
    assert name2.endswith("_v3.pdf") and "/" not in name2
    opts3 = BundleOptions(preset="default", title="My Bundle", version=2)
    assert suggest_bundle_filename(opts3, doc) == "My_Bundle_v2.pdf"


def test_validate_bundle_plan_missing_unsupported_refs_and_allow_unresolved(tmp_path):
    doc, docs, ids = _fixture(tmp_path)
    # Valid base plan.
    plan = validate_bundle_plan(doc, docs, BundleOptions())
    assert plan["ok"] is True, plan
    assert [a["label"] for a in plan["annexures"]] == ["A-1", "A-2"]

    # Missing source document -> error.
    bad_doc, bad_id = numbering.add_annexure(
        doc, "Lost annexure", prefix="A", source_document_id="doc-missing")
    plan2 = validate_bundle_plan(bad_doc, docs, BundleOptions())
    assert plan2["ok"] is False
    assert any("not in this case's documents" in e for e in plan2["errors"])

    # Unsupported format -> error.
    bad_doc2, bad_id2 = numbering.add_annexure(
        doc, "Text annexure", prefix="A", source_document_id="doc-3")
    plan3 = validate_bundle_plan(bad_doc2, docs, BundleOptions())
    assert any("unsupported file type" in e for e in plan3["errors"])

    # Unresolved cross-reference + missing required field.
    ref_doc = DraftDocument.from_dict(doc.to_dict())
    ref_doc.sections[2].blocks.append(
        Block.paragraph("See [[annexure:missing-id]]."))
    ref_doc.meta["template_fields"] = [
        {"key": "pan", "label": "PAN", "required": True}]
    plan4 = validate_bundle_plan(ref_doc, docs, BundleOptions())
    assert plan4["ok"] is False
    assert any("Missing required field" in e for e in plan4["errors"])
    assert any("Unresolved reference" in e for e in plan4["errors"])
    plan5 = validate_bundle_plan(ref_doc, docs,
                                 BundleOptions(allow_unresolved=True))
    assert plan5["ok"] is True
    assert any("Unresolved reference" in w for w in plan5["warnings"])
    assert any("Missing required field" in w for w in plan5["warnings"])


def test_build_bundle_full_contents_index_toc_toa_chronology_certificate(qapp, tmp_path):
    doc, docs, ids = _fixture(tmp_path)
    out = tmp_path / "bundle.pdf"
    options = BundleOptions(
        title="Sample Bundle", preset="default",
        include_index=True, include_toc=True, include_toa=True,
        include_chronology=True, include_certificate=True,
        separator_sheets=True, bookmarks=True, page_numbering=True,
        bates={"prefix": "SYN-", "start": 1, "padding": 4,
               "position": "bottom-right"},
        chronology=[{"date": "01-Oct-2026", "description": "Notice issued",
                     "source": "Notice"},
                    {"date": "05-Nov-2026", "description": "Appeal filed",
                     "source": "Appeal Order"}],
        place="New Delhi", filing_date="21-Dec-2026",
        advocate_name="Sample Advocate")
    result = build_bundle(doc, docs, out, options)
    assert result["ok"] is True and len(result["volumes"]) == 1
    assert result["files"] == [str(out)]
    assert result["manifest_path"].endswith("bundle.manifest.json")
    assert verify_manifest(result["manifest_path"])["ok"] is True
    assert result["version"] == 1
    assert result["bates_stamps"][0] == "SYN-0001"
    assert result["bates_stamps"][-1] == f"SYN-{result['page_count']:04d}"

    pages = _all_text(out)
    assert len(pages) == result["page_count"]
    full = "\n".join(pages)
    assert "INDEX" in pages[0]
    assert "Table of Contents" in full
    assert "Table of Authorities" in full
    assert "Chronology of Events" in full
    assert "Compilation Certificate" in full
    assert "Sample Advocate" in full and "New Delhi" in full
    assert "FACTS_UNIQUE_MARKER" in full
    assert "BEFORE THE SAMPLE FORUM" in full
    assert "ANNEXURE A-1" in full
    assert "ANNEXURE PDF PAGE ONE" in full
    assert "ANNEXURE PDF PAGE TWO" in full
    assert "ANNEXURE A-2" in full
    assert "The notice is without jurisdiction" in full
    assert "(2024) 1 SCC 1" in full
    # Global pagination + Bates on every page.
    for idx, text in enumerate(pages):
        assert f"Page {idx + 1} of {result['page_count']}" in text
        assert f"SYN-{idx + 1:04d}" in text

    # Index entries reference real page ranges; annexure entries start at
    # separator page containing "ANNEXURE A-1".
    entries = {e["title"]: e for e in result["index_entries"]}
    a1_entry = next(e for e in result["index_entries"]
                    if e["kind"] == "annexure" and "Appeal Order" in e["title"])
    assert "ANNEXURE A-1" in pages[a1_entry["page_start"] - 1]
    draft_entry = next(e for e in result["index_entries"]
                       if e["kind"] == "draft")
    draft_text = "\n".join(pages[draft_entry["page_start"] - 1:
                                 draft_entry["page_end"]])
    assert "FACTS_UNIQUE_MARKER" in draft_text
    # TOC page numbers point to the actual draft pages, and the index row for
    # the TOC itself shows its real global page range (not page 1).
    toc_entry = next(e for e in result["index_entries"] if e["kind"] == "toc")
    toc_text = "\n".join(pages[toc_entry["page_start"] - 1:
                               toc_entry["page_end"]])
    facts_page = next(i + 1 for i, p in enumerate(pages)
                      if "FACTS_UNIQUE_MARKER" in p)
    assert str(facts_page) in toc_text
    index_flat = " ".join(pages[0].split())
    assert f"Table of Contents {toc_entry['page_start']}" in index_flat

    # Bookmarks exist in the PDF outline.
    import pikepdf
    with pikepdf.open(out) as pdf:
        with pdf.open_outline() as outline:
            titles = [item.title for item in outline.root]
        assert str(pdf.docinfo.get("/Title") or "") == "Sample Bundle"
        assert str(pdf.docinfo.get("/Creator") or "") == "AayDocCapio Drafting"
    assert "Index" in titles and "Table of Contents" in titles
    assert "Table of Authorities" in titles and "Compilation Certificate" in titles
    assert "Sample Bundle" in titles
    assert any("Annexure A-1" in t for t in titles)
    assert any("Annexure A-2" in t for t in titles)


def test_excluded_sections_and_cover_omitted(qapp, tmp_path):
    doc, docs, ids = _fixture(tmp_path)
    doc.sections[0].meta["included"] = False  # cover page
    facts = next(s for s in doc.sections if s.meta.get("section_key") == "facts")
    facts.meta["included"] = False
    out = tmp_path / "excluded.pdf"
    result = build_bundle(doc, docs, out, BundleOptions(include_toa=False,
                                                        include_chronology=False,
                                                        include_certificate=False))
    assert result["ok"]
    pages = _all_text(out)
    full = "\n".join(pages)
    assert "BEFORE THE SAMPLE FORUM" not in full
    assert "FACTS_UNIQUE_MARKER" not in full
    assert "The notice is without jurisdiction" in full


def test_volumes_continuous_pagination_bates_and_manifest(qapp, tmp_path):
    doc, docs, ids = _fixture(tmp_path)
    out = tmp_path / "multi.pdf"
    options = BundleOptions(
        title="Multi Bundle", volume_max_pages=2,
        include_chronology=False, include_toa=False,
        bates={"prefix": "VOL-", "start": 1, "padding": 4,
               "position": "bottom-right"},
        place="New Delhi", filing_date="21-Dec-2026")
    result = build_bundle(doc, docs, out, options)
    assert len(result["volumes"]) >= 4
    assert result["page_count"] == sum(v["pages"] for v in result["volumes"])
    assert all(v["pages"] <= 2 for v in result["volumes"])
    prev_end = 0
    for vol in result["volumes"]:
        assert vol["page_start"] == prev_end + 1
        assert vol["page_end"] == prev_end + vol["pages"]
        prev_end = vol["page_end"]
        assert os.path.isfile(vol["path"])
    total = result["page_count"]
    # Continuous global page numbers and Bates across volume boundaries.
    for vol in result["volumes"][:3]:
        pages = _all_text(vol["path"])
        assert f"Page {vol['page_start']} of {total}" in pages[0]
        assert f"VOL-{vol['page_start']:04d}" in pages[0]
    assert result["bates_stamps"][0] == "VOL-0001"
    assert result["bates_stamps"][-1] == f"VOL-{total:04d}"
    manifest = json.loads(open(result["manifest_path"], encoding="utf-8").read())
    assert len(manifest["files"]) == len(result["volumes"])
    assert verify_manifest(result["manifest_path"])["ok"] is True
    # Bookmarks distributed across volumes preserve total count.
    import pikepdf
    titles = []
    for vol in result["volumes"]:
        with pikepdf.open(vol["path"]) as pdf:
            with pdf.open_outline() as outline:
                titles.extend(item.title for item in outline.root)
    assert "Index" in titles and "Multi Bundle" in titles
    assert any("Annexure A-1" in t for t in titles)


def test_preset_directory_naming_versioning_size_limit_and_late_insert(qapp, tmp_path):
    doc, docs, ids = _fixture(tmp_path)
    outdir = tmp_path / "exports"
    outdir.mkdir()
    opts = BundleOptions(preset="itat", title="Sample Bundle",
                         include_toa=False, include_chronology=False,
                         include_certificate=False, place="New Delhi",
                         filing_date="21-Dec-2026")
    res1 = build_bundle(doc, docs, str(outdir), opts)
    fname = os.path.basename(res1["volumes"][0]["path"])
    assert fname == "ITA_001_2026_ITA_v1.pdf"
    # Rebuilding explicit path never silently overwrites.
    explicit = tmp_path / "repeat.pdf"
    build_bundle(doc, docs, str(explicit), opts)
    res2 = build_bundle(doc, docs, str(explicit), opts)
    assert res2["volumes"][0]["path"] == str(tmp_path / "repeat-v2.pdf")
    assert explicit.is_file() and os.path.isfile(tmp_path / "repeat-v2.pdf")

    # Size limit failure cleans up and raises.
    tiny_dir = tmp_path / "tiny"
    tiny_dir.mkdir()
    with pytest.raises(ValueError) as excinfo:
        build_bundle(doc, docs, str(tiny_dir / "small.pdf"),
                     BundleOptions(max_size_mb=0.001))
    assert "exceeds" in str(excinfo.value)
    assert not os.path.exists(tiny_dir / "small.pdf")

    # Late insertion + reorder updates page ranges/bookmarks/output version.
    a3_pdf = _make_pdf(tmp_path / "third.pdf", ["THIRD ANNEXURE CONTENT"])
    docs2 = docs + [{"id": "doc-4", "case_uid": "it:CASE", "path": a3_pdf,
                     "exists": True, "format": "pdf", "title": "Third Annexure",
                     "filename": "third.pdf", "status": "present",
                     "sha256": "dd" * 32}]
    doc2 = DraftDocument.from_dict(json.loads(json.dumps(doc.to_dict())))
    doc2, a3 = numbering.add_annexure(doc2, "Third Annexure", prefix="A",
                                      source_document_id="doc-4")
    doc2 = numbering.move_annexure(doc2, a3, -2)  # insert before A-1
    out3 = tmp_path / "late.pdf"
    res3 = build_bundle(doc2, docs2, out3, opts)
    pages3 = _all_text(res3["volumes"][0]["path"])
    full3 = "\n".join(pages3)
    assert "THIRD ANNEXURE CONTENT" in full3
    a_entries = [e for e in res3["index_entries"] if e["kind"] == "annexure"]
    assert len(a_entries) == 3
    assert "Third Annexure" in a_entries[0]["title"]
    assert res3["page_count"] > res1["page_count"]
    # First annexure entry starts at page with ANNEXURE A-1 (third annexure).
    assert "Third Annexure" in pages3[a_entries[0]["page_start"] - 1]
    import pikepdf
    with pikepdf.open(res3["volumes"][0]["path"]) as pdf:
        with pdf.open_outline() as outline:
            titles = [i.title for i in outline.root]
    a_titles = [t for t in titles if t.startswith("Annexure ")]
    assert a_titles[0].startswith("Annexure A-1 — Third Annexure")
