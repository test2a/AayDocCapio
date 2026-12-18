"""Phase 0 — draft PDF export, bundle merge/bookmarks/Bates and manifest."""

from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
pytest.importorskip("pymupdf")
pytest.importorskip("pikepdf")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.drafting.export.bundle import merge_pdfs  # noqa: E402
from core.drafting.export.manifest import (  # noqa: E402
    build_export_manifest, verify_manifest, write_manifest,
)
from core.drafting.export.pdf import PageOptions, render_draft_pdf  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def sample_image(tmp_path):
    from PyQt6.QtGui import QColor, QImage
    image = QImage(120, 60, QImage.Format.Format_RGB32)
    image.fill(QColor(240, 240, 240))
    path = tmp_path / "sample-figure.png"
    assert image.save(str(path))
    return str(path)


def _sample_blocks(image_path=None):
    blocks = [
        {"type": "heading", "level": 1, "text": "Before the Appellate Authority"},
        {"type": "paragraph", "text": "Sample Client (PAN AABCP1234F) filed this appeal for AY 2025-26."},
        {"type": "heading", "level": 2, "text": "Statement of Facts"},
        {"type": "paragraph", "text": "The order dated 01-Oct-2026 raised a demand of 125000."},
        {"type": "bullet_item", "text": "Notice dated 01-Oct-2026"},
        {"type": "numbered_item", "text": "Ground one"},
        {"type": "numbered_item", "text": "Ground two"},
        {"type": "table", "rows": [["Ground", "Amount"], ["G-1", "125000"], ["G-2", "5000"]]},
        {"type": "page_break"},
        {"type": "heading", "level": 1, "text": "Prayer"},
        {"type": "paragraph", "text": "The appellant prays that the demand be deleted."},
    ]
    if image_path:
        blocks.append({"type": "image", "path": image_path, "caption": "Figure 1 — sample extract"})
    return blocks


def test_render_pdf_basics_and_text(qapp, tmp_path, sample_image):
    out = tmp_path / "draft.pdf"
    result = render_draft_pdf(
        {"blocks": _sample_blocks(sample_image)}, out,
        options=PageOptions(title="Sample Draft", header_text="Sample Client — AY 2025-26",
                            footer_text="Draft for review"))
    assert result["path"] == str(out)
    assert result["page_count"] >= 2
    assert result["bytes"] > 1000

    import pymupdf
    with pymupdf.open(out) as doc:
        assert doc.page_count == result["page_count"]
        text_pages = [page.get_text() for page in doc]
    full = "\n".join(text_pages)
    assert "Before the Appellate Authority" in full
    assert "Sample Client" in full and "AABCP1234F" in full
    assert "125000" in text_pages[0]
    assert "G-1" in text_pages[0] and "5000" in text_pages[0]
    assert "Ground one" in text_pages[0] and "1." in text_pages[0]
    assert "Prayer" in text_pages[1]
    # Header/footer and "Page X of Y" appear on every page.
    for idx in range(result["page_count"]):
        assert "Page " in text_pages[idx] and f"of {result['page_count']}" in text_pages[idx]
        assert "Sample Client" in text_pages[idx]
    # Page break moved "Prayer" to a later page than the first content page.
    prayer_page = next(i + 1 for i, t in enumerate(text_pages) if "The appellant prays" in t)
    assert prayer_page >= 2
    # Image was inserted (caption present and page has an image).
    assert "Figure 1" in full
    with pymupdf.open(out) as doc:
        assert any(page.get_images() for page in doc)


def test_toc_page_numbers_match_actual_pages(qapp, tmp_path):
    blocks = []
    for i in range(1, 6):
        blocks.append({"type": "heading", "level": 1, "text": f"Section {i}"})
        for j in range(8):
            blocks.append({"type": "paragraph",
                           "text": f"Section {i} paragraph {j} " + ("filler text " * 18)})
    out = tmp_path / "toc.pdf"
    result = render_draft_pdf({"blocks": blocks}, out,
                              options=PageOptions(include_toc=True))
    import pymupdf
    with pymupdf.open(out) as doc:
        pages = [p.get_text() for p in doc]
        pdf_pages = doc.page_count
    assert result["page_count"] == pdf_pages
    for entry in result["toc"]:
        actual = next(i + 1 for i, text in enumerate(pages)
                      if i > 0 and entry["title"] in text)
        assert entry["page"] == actual, (entry, actual)


def test_document_model_object_adapter_and_list_input(qapp, tmp_path):
    class Block:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    class Section:
        def __init__(self, title, blocks):
            self.title = title
            self.blocks = blocks

    class Doc:
        def __init__(self, sections):
            self.sections = sections

    doc = Doc([Section("Synopsis", [Block(kind="paragraph", text="Short synopsis.")])])
    out = tmp_path / "obj.pdf"
    result = render_draft_pdf(doc, out, options=PageOptions(include_toc=False))
    assert result["page_count"] == 1
    import pymupdf
    with pymupdf.open(out) as pdf:
        text = pdf[0].get_text()
    assert "Synopsis" in text and "Short synopsis." in text

    out2 = tmp_path / "list.pdf"
    result2 = render_draft_pdf(["Plain paragraph text."], out2)
    assert result2["page_count"] == 1


def test_large_document_performance(qapp, tmp_path):
    blocks = []
    for page in range(105):
        blocks.append({"type": "page_break"})
        blocks.append({"type": "heading", "level": 2,
                       "text": f"Page {page + 1} heading"})
        blocks.append({"type": "paragraph",
                       "text": f"Content on page {page + 1} " + ("sample text " * 40)})
    out = tmp_path / "large.pdf"
    started = time.monotonic()
    result = render_draft_pdf({"blocks": blocks}, out,
                              options=PageOptions(include_toc=False, page_numbers=True))
    elapsed = time.monotonic() - started
    assert result["page_count"] >= 105
    assert elapsed < 30.0, f"PDF export took {elapsed:.1f}s"


def test_merge_bookmarks_bates_and_manifest(qapp, tmp_path):
    first = tmp_path / "draft.pdf"
    second = tmp_path / "annexure.pdf"
    render_draft_pdf({"blocks": [
        {"type": "heading", "level": 1, "text": "Draft"},
        {"type": "paragraph", "text": "Page one of draft."},
    ]}, first)
    render_draft_pdf({"blocks": [
        {"type": "heading", "level": 1, "text": "Annexure A-1"},
        {"type": "paragraph", "text": "Synthetic notice copy."},
    ]}, second)

    merged = tmp_path / "bundle.pdf"
    manifest_path = tmp_path / "bundle.manifest.json"
    result = merge_pdfs(
        [{"path": first, "label": "Draft"},
         {"path": second, "label": "Annexure A-1"}],
        merged,
        bookmarks=[{"title": "Draft", "page": 1},
                    {"title": "Annexure A-1", "page": 2}],
        bates={"prefix": "SYN-", "start": 1, "padding": 4,
               "position": "bottom-right"},
        page_numbering=True,
        manifest_path=str(manifest_path),
        manifest_name="Sample Bundle",
    )
    assert result["page_count"] == 2
    assert result["bates_stamps"] == ["SYN-0001", "SYN-0002"]
    assert result["page_ranges"][0]["page_start"] == 1
    assert result["page_ranges"][1]["page_end"] == 2

    import pikepdf
    import pymupdf
    with pikepdf.open(merged) as pdf:
        with pdf.open_outline() as outline:
            titles = [item.title for item in outline.root]
        assert titles == ["Draft", "Annexure A-1"]
    with pymupdf.open(merged) as doc:
        texts = [page.get_text() for page in doc]
    assert "Page 1 of 2" in texts[0] and "SYN-0001" in texts[0]
    assert "Page 2 of 2" in texts[1] and "SYN-0002" in texts[1]
    assert "Synthetic notice copy." in texts[1]

    assert os.path.isfile(manifest_path)
    assert verify_manifest(str(manifest_path)) == {
        "ok": True, "missing": [], "mismatches": []}
    manifest = build_export_manifest([{"path": merged, "pages": 2}],
                                     name="Sample Bundle")
    assert manifest["files"][0]["sha256"] == result["sha256"]
    assert "path" not in manifest["files"][0]

    # Corrupting the bundle after writing the manifest must be detected.
    with open(merged, "ab") as handle:
        handle.write(b"\n% tamper\n")
    report = verify_manifest(str(manifest_path))
    assert not report["ok"] and "bundle.pdf" in report["mismatches"]

    moved = tmp_path / "moved"
    moved.mkdir()
    other = moved / "other.json"
    write_manifest(str(other), manifest)
    assert verify_manifest(str(other))["missing"] == ["bundle.pdf"]
