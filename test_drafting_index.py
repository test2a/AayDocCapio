"""Synthetic tests for core.drafting.index (extraction, preview, OCR hook, FTS5).

All content is invented placeholder data: Sample Client / AABCP1234F.
"""
import json
import os
import sqlite3
import sys

import pymupdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.drafting.index import (
    DocumentSearchIndex,
    ExtractionCache,
    extract_cached,
    extract_document,
    file_pages,
    file_sha256,
    find_hits,
    ocr_engine_status,
    page_count,
    render_page,
)

PAGE_SPECS = [
    [
        ["Notice u/s 143(3)"],
        ["Sample Client", "PAN: AABCP1234F", "Date: 01-Oct-2026"],
    ],
    [
        ["Demand amount: 125000"],
        ["Reply due on 15-Oct-2026"],
    ],
]


def _make_text_pdf(path, page_specs=None):
    page_specs = page_specs or PAGE_SPECS
    doc = pymupdf.open()
    try:
        for paragraphs in page_specs:
            page = doc.new_page(width=595, height=842)
            y = 72
            for lines in paragraphs:
                for line in lines:
                    page.insert_text((72, y), line, fontsize=12)
                    y += 15
                y += 33
        doc.save(str(path))
    finally:
        doc.close()
    return str(path)


def _make_scanned_pdf(path, source_pdf=None):
    """Render a synthetic text PDF to an image and embed it as a new PDF."""
    if source_pdf is None:
        source_pdf = str(path) + ".source.pdf"
        _make_text_pdf(source_pdf, [[["Scanned notice 125000"]]])
    src = pymupdf.open(source_pdf)
    try:
        pixmap = src[0].get_pixmap(
            matrix=pymupdf.Matrix(2, 2), alpha=False)
        png = pixmap.tobytes("png")
    finally:
        src.close()
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_image(pymupdf.Rect(0, 0, 595, 842), stream=png)
        doc.save(str(path))
    finally:
        doc.close()
    return str(path)


def test_extract_document_pages_paragraphs_bboxes(tmp_path):
    pdf = _make_text_pdf(tmp_path / "notice_143(3).pdf")
    data = extract_document(pdf)

    assert data["schema_version"] == 1
    assert data["path"] == os.path.abspath(pdf)
    assert data["filename"] == "notice_143(3).pdf"
    assert data["sha256"] == file_sha256(pdf)
    assert data["size"] == os.path.getsize(pdf)
    assert data["page_count"] == 2
    assert isinstance(data["extracted_at"], str) and data["extracted_at"]
    assert len(data["pages"]) == 2

    page1 = data["pages"][0]
    assert page1["page_number"] == 1
    assert page1["width"] == 595.0 and page1["height"] == 842.0
    assert page1["source"] == "embedded"
    assert page1["ocr_confidence"] is None
    assert len(page1["paragraphs"]) == 2
    first, second = page1["paragraphs"]
    assert first["index"] == 0 and first["id"] == "p0"
    assert first["text"] == "Notice u/s 143(3)"
    assert len(first["bbox"]) == 4
    x0, y0, x1, y1 = first["bbox"]
    assert 0 <= x0 < x1 <= 595 and 0 <= y0 < y1 <= 842
    assert first["lines"][0]["text"] == "Notice u/s 143(3)"
    assert len(first["lines"][0]["bbox"]) == 4
    assert "line_number" not in first["lines"][0]

    assert second["index"] == 1
    assert second["text"] == (
        "Sample Client\nPAN: AABCP1234F\nDate: 01-Oct-2026")
    assert [line["text"] for line in second["lines"]] == [
        "Sample Client", "PAN: AABCP1234F", "Date: 01-Oct-2026"]
    for line in second["lines"]:
        assert len(line["bbox"]) == 4
        assert "line_number" not in line

    page2 = data["pages"][1]
    assert page2["page_number"] == 2
    assert page2["source"] == "embedded"
    assert len(page2["paragraphs"]) == 2
    assert page2["paragraphs"][0]["text"] == "Demand amount: 125000"
    assert page2["paragraphs"][1]["text"] == "Reply due on 15-Oct-2026"

    assert page_count(pdf) == 2
    pages = file_pages(pdf)
    assert [item["page_number"] for item in pages] == [1, 2]
    assert pages[0]["width"] == 595.0


def test_render_page_png_signature_dimensions_and_validation(tmp_path):
    pdf = _make_text_pdf(tmp_path / "notice.pdf")
    rendered = render_page(pdf, 1, zoom=1.5)
    assert rendered["png"].startswith(b"\x89PNG\r\n\x1a\n")
    assert isinstance(rendered["width"], int) and rendered["width"] > 0
    assert isinstance(rendered["height"], int) and rendered["height"] > 0
    assert rendered["page_count"] == 2
    assert rendered["page_number"] == 1

    small = render_page(pdf, 1, zoom=1.0)
    large = render_page(pdf, 1, zoom=2.0)
    assert large["width"] > small["width"]
    assert large["height"] > small["height"]

    second = render_page(pdf, 2)
    assert second["png"].startswith(b"\x89PNG\r\n\x1a\n")
    assert second["page_number"] == 2

    for bad in (0, 3, -1, 99):
        try:
            render_page(pdf, bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"page {bad} should raise ValueError")
    try:
        render_page(pdf, "not-a-page")
    except ValueError:
        pass
    else:
        raise AssertionError("non-integer page should raise ValueError")


def test_missing_file_handling(tmp_path):
    missing = str(tmp_path / "does-not-exist.pdf")
    for call in (
        lambda: file_sha256(missing),
        lambda: extract_document(missing),
        lambda: render_page(missing, 1),
        lambda: page_count(missing),
        lambda: file_pages(missing),
    ):
        try:
            call()
        except FileNotFoundError:
            pass
        else:
            raise AssertionError("missing file should raise FileNotFoundError")


def test_find_hits_case_insensitive_multiword_and_bbox(tmp_path):
    pdf = _make_text_pdf(tmp_path / "notice.pdf")
    extracted = extract_document(pdf)

    hits = find_hits(extracted, "sample client")
    assert len(hits) == 1
    hit = hits[0]
    assert hit["page"] == 1
    assert hit["paragraph"] == 1
    assert "Sample Client" in hit["snippet"]
    assert len(hit["bbox"]) == 4
    assert hit["char_start"] == 0 and hit["char_end"] == 13

    upper = find_hits(extracted, "SAMPLE   CLIENT")
    assert len(upper) == 1

    section = find_hits(extracted, "143(3)")
    assert section and section[0]["page"] == 1
    assert section[0]["paragraph"] == 0

    date_hits = find_hits(extracted, "01-Oct-2026")
    assert date_hits and date_hits[0]["page"] == 1

    amount_hits = find_hits(extracted, "demand amount: 125000")
    assert len(amount_hits) == 1 and amount_hits[0]["page"] == 2

    multi = find_hits(extracted, "Sample 01-Oct-2026")
    assert multi, "all query words in one paragraph should still match"

    assert find_hits(extracted, "") == []
    assert find_hits(extracted, "no-such-text") == []


def test_extraction_cache_reuse_and_corrupt_entry(tmp_path):
    pdf = _make_text_pdf(tmp_path / "notice.pdf")
    sha = file_sha256(pdf)
    cache = ExtractionCache(tmp_path / "cache")

    first = extract_cached(pdf, cache)
    assert first["sha256"] == sha
    cache_file = os.path.join(cache.cache_dir, f"{sha}.json")
    assert os.path.isfile(cache_file)
    assert cache.get(sha)["page_count"] == 2

    # Prove reuse: changing the cached payload must be reflected on next get.
    payload = json.loads(open(cache_file, encoding="utf-8").read())
    payload["marker"] = "from-cache"
    with open(cache_file, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    second = extract_cached(pdf, cache)
    assert second.get("marker") == "from-cache"

    # Corrupt cache JSON is ignored, not fatal, and overwritten on re-extract.
    with open(cache_file, "w", encoding="utf-8") as handle:
        handle.write("{not valid json")
    assert cache.get(sha) is None
    fresh = extract_cached(pdf, cache)
    assert fresh["page_count"] == 2
    assert "marker" not in fresh
    with open(cache_file, encoding="utf-8") as handle:
        repaired = json.load(handle)
    assert repaired["sha256"] == sha and len(repaired["pages"]) == 2
    assert cache.get("0" * 64) is None


def test_scanned_pdf_none_and_injectable_ocr(tmp_path):
    scanned = _make_scanned_pdf(tmp_path / "scanned.pdf")
    plain = extract_document(scanned)
    assert plain["page_count"] == 1
    assert plain["pages"][0]["source"] == "none"
    assert plain["pages"][0]["paragraphs"] == []
    assert plain["pages"][0]["ocr_confidence"] is None

    status = ocr_engine_status()
    assert isinstance(status, dict)
    assert isinstance(status["available"], bool)
    assert isinstance(status["engine"], str)
    assert isinstance(status["reason"], str)

    calls = {}

    def fake_ocr(png, page_number=1, width=0, height=0):
        calls["png"] = png
        calls["page_number"] = page_number
        calls["width"] = width
        calls["height"] = height
        return {
            "paragraphs": [
                {"text": "Scanned notice u/s 143(3)",
                 "bbox": [10, 20, 300, 50]},
            ],
            "confidence": 0.88,
        }

    result = extract_document(scanned, ocr_page=fake_ocr)
    page = result["pages"][0]
    assert page["source"] == "ocr"
    assert page["ocr_confidence"] == 0.88
    assert len(page["paragraphs"]) == 1
    assert page["paragraphs"][0]["text"] == "Scanned notice u/s 143(3)"
    assert page["paragraphs"][0]["bbox"] == [10.0, 20.0, 300.0, 50.0]
    assert page["paragraphs"][0]["lines"] == []
    assert calls["png"].startswith(b"\x89PNG\r\n\x1a\n")
    assert calls["page_number"] == 1
    assert calls["width"] == 595.0 and calls["height"] == 842.0

    # A failing OCR callable degrades to source="none", never crashes.
    def broken_ocr(png, **kwargs):
        raise RuntimeError("boom")

    degraded = extract_document(scanned, ocr_page=broken_ocr)
    assert degraded["pages"][0]["source"] == "none"
    assert degraded["pages"][0]["paragraphs"] == []


def test_search_index_scoped_fts_and_chunks(tmp_path):
    pdf_a = _make_text_pdf(tmp_path / "notice_a.pdf")
    pdf_b = _make_text_pdf(tmp_path / "notice_b.pdf")
    db_path = tmp_path / "nested" / "index.db"

    with DocumentSearchIndex(db_path) as index:
        summary = index.index_document(
            "doc-a", "it:case-a", pdf_a, cache=ExtractionCache(tmp_path / "c"))
        assert summary["doc_id"] == "doc-a"
        assert summary["case_uid"] == "it:case-a"
        assert summary["chunks"] == 4
        assert summary["pages"] == 2

        index.index_document("doc-b", "it:case-b", pdf_b)
        extracted = extract_document(pdf_a)
        index.index_document("doc-c", "it:case-a", extracted)

        # WAL mode is active.
        probe = sqlite3.connect(str(db_path))
        try:
            mode = probe.execute("PRAGMA journal_mode").fetchone()[0]
        finally:
            probe.close()
        assert mode.lower() == "wal"

        chunks = index.document_chunks("doc-a")
        assert [c["chunk_id"] for c in chunks][:2] == [
            "doc-a:p1:para0", "doc-a:p1:para1"]
        assert [c["page"] for c in chunks] == [1, 1, 2, 2]
        assert [c["paragraph"] for c in chunks] == [0, 1, 0, 1]
        assert chunks[0]["text"] == "Notice u/s 143(3)"
        assert chunks[0]["source"] == "embedded"
        assert chunks[0]["ocr_confidence"] is None
        assert len(chunks[0]["bbox"]) == 4

        # Matter-scoped search: only case-a docs returned.
        hits = index.search("Sample Client", case_uid="it:case-a")
        assert hits
        assert {h["case_uid"] for h in hits} == {"it:case-a"}
        assert {h["doc_id"] for h in hits} == {"doc-a", "doc-c"}
        hit = hits[0]
        for key in ("doc_id", "case_uid", "page", "paragraph", "chunk_id",
                    "snippet", "bbox", "source", "rank"):
            assert key in hit
        assert isinstance(hit["rank"], float)
        assert len(hit["bbox"]) == 4
        assert hit["page"] == 1 and hit["paragraph"] == 1
        assert "Sample" in hit["text"]

        other = index.search("Sample Client", case_uid="it:case-b")
        assert {h["doc_id"] for h in other} == {"doc-b"}
        assert all(h["case_uid"] == "it:case-b" for h in other)

        # Unscoped search sees both matters; limit is honoured.
        all_hits = index.search("Sample Client")
        assert {h["case_uid"] for h in all_hits} == {"it:case-a", "it:case-b"}
        assert len(index.search("Sample Client", limit=1)) == 1

        # Punctuation-bearing tokens work (section and date).
        assert index.search("143(3)", case_uid="it:case-a")
        assert index.search("01-Oct-2026", case_uid="it:case-a")
        assert index.search("125000", case_uid="it:case-a")

        assert index.search("", case_uid="it:case-a") == []
        assert index.search("   ", case_uid="it:case-a") == []
        assert index.search("***", case_uid="it:case-a") == []

        # Re-index replaces old rows instead of duplicating them.
        index.index_document("doc-c", "it:case-a", extracted)
        assert len(index.document_chunks("doc-c")) == 4
        assert len(index.search("Sample Client", case_uid="it:case-a")) == 2

        # Listing and removal.
        listed = index.list_documents(case_uid="it:case-a")
        assert {item["doc_id"] for item in listed} == {"doc-a", "doc-c"}
        removed = index.remove_document("doc-a")
        assert removed == 4
        assert index.document_chunks("doc-a") == []
        assert {h["doc_id"] for h in index.search(
            "Sample Client", case_uid="it:case-a")} == {"doc-c"}
        assert index.remove_document("doc-a") == 0

        # Missing source file fails before inserting anything.
        try:
            index.index_document(
                "doc-x", "it:case-a", str(tmp_path / "missing.pdf"))
        except FileNotFoundError:
            pass
        else:
            raise AssertionError("missing path should raise FileNotFoundError")
        assert index.document_chunks("doc-x") == []
