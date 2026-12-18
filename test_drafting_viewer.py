"""Phase 1 — DocumentViewer: page nav, zoom, search/highlight, images, themes.

All fixtures are synthetic sample data (Sample Client / AABCP1234F).
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
pytest.importorskip("pymupdf")

from PyQt6.QtGui import QPixmap  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _make_two_page_pdf(path):
    """2-page PDF with the term 'Sample' repeated across both pages."""
    import pymupdf
    doc = pymupdf.open()
    try:
        page1 = doc.new_page(width=595, height=842)
        page1.insert_text(
            (72, 72), "Sample notice u/s 143(3) AABCP1234F", fontsize=12)
        page1.insert_text(
            (72, 100), "Synthetic first page for viewer preview.",
            fontsize=11)
        page2 = doc.new_page(width=595, height=842)
        page2.insert_text(
            (72, 72), "Sample order for Sample Client", fontsize=12)
        page2.insert_text(
            (72, 100), "Synthetic second page for viewer preview.",
            fontsize=11)
        doc.save(str(path))
    finally:
        doc.close()
    return str(path)


def _make_image_only_pdf(path, tmp_path):
    """PDF whose only page holds a raster image and no text layer."""
    import pymupdf
    from PIL import Image

    png_path = tmp_path / "synthetic_scan.png"
    Image.new("RGB", (240, 160), (210, 225, 240)).save(png_path)
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_image(pymupdf.Rect(72, 72, 420, 320),
                          filename=str(png_path))
        doc.save(str(path))
    finally:
        doc.close()
    return str(path)


def _make_png(path):
    from PIL import Image
    Image.new("RGB", (200, 120), (180, 205, 230)).save(path)
    return str(path)


def _viewer():
    from ui.drafting.viewer import DocumentViewer
    return DocumentViewer()


def test_load_page_nav_zoom_and_label(qapp, tmp_path):
    pdf = _make_two_page_pdf(tmp_path / "sample_two_pages.pdf")
    viewer = _viewer()
    loaded = []
    changed = []
    viewer.documentLoaded.connect(lambda data: loaded.append(data))
    viewer.pageChanged.connect(lambda page: changed.append(page))

    viewer.load_document(pdf)
    assert viewer.current_path == pdf
    assert viewer.page_count == 2
    assert viewer.page == 1
    assert viewer._page_lbl.text() == "1 / 2"
    assert isinstance(viewer._canvas.pixmap(), QPixmap)
    assert not viewer._canvas.pixmap().isNull()
    assert loaded and loaded[-1]["page_count"] == 2
    assert "Embedded text" in viewer._status.text()
    assert "Page 1 of 2" in viewer._status.text()
    assert "150%" in viewer._status.text()
    assert viewer._zoom_btn.text() == "150%"

    # Page navigation via show_page.
    viewer.show_page(2)
    assert viewer.page == 2
    assert viewer._page_lbl.text() == "2 / 2"
    assert changed[-1] == 2
    assert not viewer._canvas.pixmap().isNull()
    assert "Page 2 of 2" in viewer._status.text()
    # Out-of-range pages clamp cleanly.
    viewer.show_page(99)
    assert viewer.page == 2
    viewer.show_page(-5)
    assert viewer.page == 1

    # Zoom in/out re-renders and updates the label.
    base_width = viewer._canvas.pixmap().width()
    viewer._zoom_in_btn.click()
    assert viewer._zoom == pytest.approx(1.75)
    assert viewer._zoom_btn.text() == "175%"
    assert "175%" in viewer._status.text()
    assert viewer._canvas.pixmap().width() > base_width
    zoomed_width = viewer._canvas.pixmap().width()
    viewer._zoom_out_btn.click()
    assert viewer._zoom == pytest.approx(1.5)
    assert viewer._zoom_btn.text() == "150%"
    assert viewer._canvas.pixmap().width() < zoomed_width
    assert viewer._canvas.pixmap().width() == pytest.approx(base_width, abs=2)

    # Fit width calculates a zoom from the viewport and page width.
    viewer.resize(700, 600)
    viewer._zoom_btn.click()
    assert viewer._zoom != pytest.approx(1.5)
    expected_pct = f"{int(round(viewer._zoom * 100))}%"
    assert viewer._zoom_btn.text() == expected_pct
    assert expected_pct in viewer._status.text()
    viewport_width = max(120, viewer._scroll.viewport().width() - 24)
    assert viewer._canvas.pixmap().width() <= viewport_width + 4


def test_highlight_scales_and_stale_highlight_cleared(qapp, tmp_path):
    from core.drafting.index import extract_document

    pdf = _make_two_page_pdf(tmp_path / "sample_highlight.pdf")
    extracted = extract_document(pdf)
    para1 = extracted["pages"][0]["paragraphs"][0]
    bbox = para1["bbox"]

    viewer = _viewer()
    changed = []
    viewer.pageChanged.connect(lambda page: changed.append(page))
    viewer.load_document(pdf, 1)
    plain_img = viewer._canvas.pixmap().toImage()

    viewer.load_document(pdf, 1, bbox)
    assert viewer.page == 1
    assert viewer._highlight == bbox
    assert changed[-1] == 1
    pix = viewer._canvas.pixmap()
    assert not pix.isNull()
    hi_img = pix.toImage()
    assert hi_img != plain_img

    # Highlight is drawn on the scaled bbox, not at the raw PDF points.
    info = extracted["pages"][0]
    sx = pix.width() / float(info["width"])
    sy = pix.height() / float(info["height"])
    x0, y0, x1, y1 = bbox
    cx = int((x0 + x1) / 2.0 * sx)
    cy = int((y0 + y1) / 2.0 * sy)
    assert cx < pix.width() and cy < pix.height()
    assert hi_img.pixelColor(cx, cy) != plain_img.pixelColor(cx, cy)

    # Navigating normally clears the stale highlight.
    viewer.show_page(2)
    assert viewer._highlight is None
    assert not viewer._canvas.pixmap().isNull()

    # set_highlight jumps and draws; set_highlight(None, ...) clears it.
    viewer.set_highlight(1, bbox)
    assert viewer.page == 1
    assert viewer._highlight == bbox
    viewer.set_highlight(None, None)
    assert viewer.page == 1
    assert viewer._highlight is None


def test_search_hits_cycle_pages_and_clear(qapp, tmp_path):
    pdf = _make_two_page_pdf(tmp_path / "sample_search.pdf")
    viewer = _viewer()
    viewer.load_document(pdf)
    assert viewer._search_input.placeholderText() == "Search in document…"
    assert viewer._search_input.isEnabled()
    assert not viewer._search_next_btn.isEnabled()
    assert not viewer._search_prev_btn.isEnabled()

    hits = viewer.search("Sample")
    assert len(hits) == 3
    assert len(viewer.hits) == 3
    assert {h["page"] for h in hits} == {1, 2}
    assert viewer._hit_lbl.text() == f"1 of {len(hits)}"
    assert viewer.page == hits[0]["page"] == 1
    assert viewer._highlight == hits[0]["bbox"]
    assert viewer._search_next_btn.isEnabled()
    assert viewer._search_prev_btn.isEnabled()

    # Next cycles through hits across pages and highlights each bbox.
    second = viewer.next_hit()
    assert second["page"] == hits[1]["page"] == 2
    assert viewer.page == 2
    assert viewer._highlight == hits[1]["bbox"]
    assert viewer._hit_lbl.text() == f"2 of {len(hits)}"

    third = viewer.next_hit()
    assert viewer.page == hits[2]["page"]
    assert viewer._highlight == hits[2]["bbox"]
    assert viewer._hit_lbl.text() == f"3 of {len(hits)}"

    wrapped = viewer.next_hit()
    assert wrapped["page"] == hits[0]["page"] == 1
    assert viewer.page == 1
    assert viewer._hit_lbl.text() == f"1 of {len(hits)}"

    # Previous wraps backwards across pages.
    back = viewer.previous_hit()
    assert back["page"] == hits[-1]["page"] == 2
    assert viewer.page == 2
    assert viewer._hit_lbl.text() == f"{len(hits)} of {len(hits)}"

    # Enter on the same query advances to the next hit; a new query searches.
    viewer._search_input.setText("Sample")
    viewer._search_input.returnPressed.emit()
    assert viewer._hit_lbl.text().startswith("1 of ")
    viewer._search_input.setText("order")
    viewer._search_input.returnPressed.emit()
    assert viewer._hit_lbl.text() == "1 of 1"
    assert viewer.page == 2

    # Clear search resets hits/highlight/label but keeps the current page.
    viewer.clear_search()
    assert viewer.hits == []
    assert viewer._hit_lbl.text() == ""
    assert viewer._highlight is None
    assert viewer.page == 2
    assert viewer._search_input.text() == ""
    assert not viewer._search_next_btn.isEnabled()

    # Find button / no-match message.
    viewer._search_input.setText("not-in-this-document")
    viewer._find_btn.click()
    assert viewer.hits == []
    assert viewer._hit_lbl.text() == "No matches"
    viewer.clear_search()


def test_image_only_pdf_and_image_file(qapp, tmp_path):
    image_pdf = _make_image_only_pdf(
        tmp_path / "sample_image_only.pdf", tmp_path)
    viewer = _viewer()
    viewer.load_document(image_pdf)
    assert viewer.page == 1 and viewer.page_count == 1
    assert viewer._page_lbl.text() == "1 / 1"
    assert not viewer._canvas.pixmap().isNull()
    assert "Image only — no text layer" in viewer._status.text()
    assert not viewer._search_input.isEnabled()
    assert not viewer._find_btn.isEnabled()

    hits = viewer.search("Sample")
    assert hits == []
    assert viewer._hit_lbl.text() == "No embedded text to search"
    assert viewer.next_hit() is None
    assert viewer.previous_hit() is None
    viewer.clear_search()

    png = _make_png(tmp_path / "sample_preview.png")
    loaded = []
    viewer.documentLoaded.connect(lambda data: loaded.append(data))
    viewer.load_document(png)
    assert viewer.current_path == png
    assert viewer.page_count == 1
    assert viewer.page == 1
    assert viewer._page_lbl.text() == "1 / 1"
    assert not viewer._canvas.pixmap().isNull()
    assert loaded and loaded[-1]["source"] == "image"
    status = viewer._status.text()
    assert "Image" in status and "200×120" in status and "100%" in status
    assert not viewer._search_input.isEnabled()
    assert viewer.search("x") == []
    assert viewer._hit_lbl.text() == "No embedded text to search"

    # Image zoom scales the preview pixmap.
    original = viewer._canvas.pixmap().size()
    viewer._zoom_in_btn.click()
    assert viewer._zoom == pytest.approx(1.25)
    enlarged = viewer._canvas.pixmap().size()
    assert enlarged.width() > original.width()
    assert enlarged.height() > original.height()
    viewer._zoom_out_btn.click()
    assert viewer._canvas.pixmap().size() == original


def test_missing_corrupt_and_clear_handling(qapp, tmp_path):
    viewer = _viewer()

    missing = str(tmp_path / "does_not_exist.pdf")
    viewer.load_document(missing)  # must not raise
    assert viewer.page_count == 0
    assert viewer._canvas.pixmap().isNull()
    assert "not found" in viewer._title.text().lower()
    assert "not found" in viewer._status.text().lower()
    assert viewer._page_lbl.text() == "— / —"
    assert not viewer._search_input.isEnabled()

    corrupt = tmp_path / "sample_corrupt.pdf"
    corrupt.write_bytes(b"not a real pdf sample")
    viewer.load_document(str(corrupt))  # must not raise
    assert viewer.page_count == 0
    assert viewer._canvas.pixmap().isNull()
    assert "could not read" in viewer._status.text().lower()
    assert viewer._page_lbl.text() == "— / —"
    viewer.search("Sample")
    assert viewer._hit_lbl.text() == ""

    viewer.clear("No document selected")
    assert viewer.current_path == ""
    assert viewer.page_count == 0
    assert viewer._canvas.pixmap().isNull()
    assert viewer._title.text() == "No document selected"


def test_keyboard_hints_and_theme_repaint(qapp, tmp_path):
    from themes import get_theme

    pdf = _make_two_page_pdf(tmp_path / "sample_theme.pdf")
    viewer = _viewer()
    viewer.load_document(pdf)

    # Focusable buttons and shortcut/tooltips are present.
    for button in (viewer._prev_btn, viewer._next_btn, viewer._zoom_in_btn,
                   viewer._zoom_out_btn, viewer._zoom_btn, viewer._find_btn,
                   viewer._search_prev_btn, viewer._search_next_btn,
                   viewer._search_clear_btn):
        assert button.toolTip()
        assert button.focusPolicy() != 0
    assert "Ctrl+F" in viewer._search_input.toolTip()
    assert viewer._shortcut_find.key().toString() == "Ctrl+F"

    dark = get_theme("dark")
    light = get_theme("light")
    viewer.repaint_theme(dark)
    dark_input_style = viewer._search_input.styleSheet()
    dark_scroll_style = viewer._scroll.styleSheet()
    assert dark.bg_input in dark_input_style
    assert dark.bg_table in dark_scroll_style
    assert dark.text_primary in viewer._find_btn.styleSheet()

    viewer.repaint_theme(light)
    light_input_style = viewer._search_input.styleSheet()
    assert light.bg_input in light_input_style
    assert light.bg_table in viewer._scroll.styleSheet()
    assert dark_input_style != light_input_style
    # No stylesheet parse warnings: every brace pair is balanced.
    for widget in (viewer, viewer._search_input, viewer._scroll,
                   viewer._canvas, viewer._find_btn, viewer._prev_btn):
        style = widget.styleSheet()
        assert style.count("{") == style.count("}")
