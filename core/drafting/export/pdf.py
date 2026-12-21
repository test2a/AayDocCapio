"""Paged draft PDF export (Phase 0 spike, native Qt layout path).

The structured drafting document is rendered into an A4 paged PDF using Qt's
``QTextDocument`` layout and ``QPdfWriter``:

* A4 (or Letter) pages with configurable margins,
* forum-friendly defaults (Times New Roman, 12pt, 1.5 line spacing, justified),
* running header/footer, "Page X of Y",
* headings, paragraphs, bullet/numbered lists, tables, embedded images and
  explicit page breaks,
* a two-pass table of contents whose page numbers are computed from the real
  laid-out blocks, never guessed.

Image paths are resolved locally; no network resources are fetched.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field

from PyQt6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PyQt6.QtGui import (
    QFont,
    QGuiApplication,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QTextImageFormat,
    QTextLength,
    QTextTableFormat,
)


_PAGE_SIZES = {
    "A4": QPageSize.PageSizeId.A4,
    "LETTER": QPageSize.PageSizeId.Letter,
    "LEGAL": QPageSize.PageSizeId.Legal,
}


@dataclass
class PageOptions:
    """Formatting defaults aligned with Indian filing conventions."""

    page_size: str = "A4"
    margins_cm: tuple = (2.54, 2.54, 2.54, 2.54)  # top, right, bottom, left
    font_family: str = "Times New Roman"
    font_size: int = 12
    line_spacing: float = 1.5
    justify: bool = True
    header_text: str = ""
    footer_text: str = ""
    page_numbers: bool = True
    include_toc: bool = False
    toc_title: str = "Table of Contents"
    title: str = ""


def _ensure_qt_app():
    app = QGuiApplication.instance()
    if app is None:
        # Import lazily: QApplication needs a QPA platform (tests set offscreen).
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
    return app


def _attr(obj, *names, default=None):
    for name in names:
        if isinstance(obj, dict):
            if name in obj and obj[name] is not None:
                return obj[name]
        elif hasattr(obj, name):
            value = getattr(obj, name)
            if value is not None:
                return value
    return default


def _block_to_dict(block):
    """Normalise a document-model block object or mapping into a plain dict."""
    if isinstance(block, str):
        return {"type": "paragraph", "text": block}
    kind = _attr(block, "type", "kind", default="paragraph")
    kind = str(kind or "paragraph").lower().replace("-", "_")
    if kind in ("heading", "h1", "h2", "h3"):
        level = _attr(block, "level", default=None)
        if level is None:
            level = {"h1": 1, "h2": 2, "h3": 3}.get(kind, 1)
        return {"type": "heading", "level": int(level or 1),
                "text": str(_attr(block, "text", "content", default=""))}
    if kind in ("numbered", "numbered_item", "ordered_list_item"):
        return {"type": "numbered_item",
                "text": str(_attr(block, "text", "content", default=""))}
    if kind in ("bullet", "bullet_item", "unordered_list_item", "list_item"):
        return {"type": "bullet_item",
                "text": str(_attr(block, "text", "content", default=""))}
    if kind == "table":
        rows = _attr(block, "rows", "data", "cells", default=[]) or []
        normalised = []
        for row in rows:
            if isinstance(row, dict):
                normalised.append([str(c) for c in row.get("cells", [])])
            elif isinstance(row, (list, tuple)):
                normalised.append([str(c) for c in row])
            else:
                normalised.append([str(row)])
        return {"type": "table", "rows": normalised,
                "caption": str(_attr(block, "caption", default=""))}
    if kind in ("image", "photo", "picture"):
        path = _attr(block, "path", "src", "image_path", "file", default="")
        caption = _attr(block, "caption", "alt", default="")
        return {"type": "image", "path": str(path or ""),
                "caption": str(caption or "")}
    if kind in ("page_break", "pagebreak"):
        return {"type": "page_break"}
    if kind in ("quote", "note"):
        return {"type": "paragraph",
                "text": str(_attr(block, "text", "content", default=""))}
    return {"type": "paragraph",
            "text": str(_attr(block, "text", "content", default=""))}


def normalise_blocks(document) -> list[dict]:
    """Return a flat list of normalised blocks from a DraftDocument-like value."""
    if document is None:
        return []
    if isinstance(document, (list, tuple)):
        return [_block_to_dict(b) for b in document]
    sections = _attr(document, "sections", default=None)
    if sections is not None:
        out = []
        for section in sections:
            meta = _attr(section, "meta", default=None)
            if isinstance(meta, dict) and meta.get("included") is False:
                continue
            title = _attr(section, "title", "heading", default=None)
            blocks = _attr(section, "blocks", "items", default=[]) or []
            # A section title is rendered as a level-1 heading unless the
            # section's first block is already that exact heading.
            if title and not any(
                    (_block_to_dict(b).get("type") == "heading" and
                     _block_to_dict(b).get("text") == str(title))
                    for b in blocks):
                out.append({"type": "heading", "level": 1,
                            "text": str(title)})
            out.extend(_block_to_dict(b) for b in blocks)
        return out
    blocks = _attr(document, "blocks", "items", default=None)
    if blocks is not None:
        return [_block_to_dict(b) for b in blocks]
    # Mapping document with sections/blocks or to_dict()/to_json().
    if isinstance(document, dict):
        if "sections" in document and document.get("sections"):
            return normalise_blocks({"sections": document["sections"]})
        if "blocks" in document:
            return [_block_to_dict(b) for b in (document.get("blocks") or [])]
    for method in ("to_dict", "to_json"):
        fn = getattr(document, method, None)
        if callable(fn):
            try:
                value = fn()
                if isinstance(value, str):
                    import json
                    value = json.loads(value)
                if isinstance(value, dict):
                    return normalise_blocks(value)
            except Exception:
                pass
    return []


def _widget_char_format(opts: PageOptions, *, bold=False, italic=False,
                        size=None, underline=False, color=None):
    fmt = QTextCharFormat()
    font = QFont(opts.font_family)
    font.setPointSizeF(float(size or opts.font_size))
    font.setBold(bool(bold))
    font.setItalic(bool(italic))
    font.setUnderline(bool(underline))
    fmt.setFont(font)
    if color is not None:
        fmt.setForeground(color)
    return fmt


def _insert_text(cursor: QTextCursor, text: str, char_fmt: QTextCharFormat):
    # Support simple **bold** and *italic* inline marks without requiring HTML.
    import re
    parts = re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", text or "")
    for part in parts:
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            fmt = QTextCharFormat(char_fmt)
            fmt.setFontWeight(700)
            cursor.insertText(part[2:-2], fmt)
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            fmt = QTextCharFormat(char_fmt)
            fmt.setFontItalic(True)
            cursor.insertText(part[1:-1], fmt)
        else:
            cursor.insertText(part, char_fmt)


def _build_document(blocks: list[dict], opts: PageOptions,
                    content_width: float, content_height: float,
                    toc_pages: dict | None = None, toc_entries: list[dict] | None = None):
    """Build a QTextDocument for ``blocks`` and return ``(doc, heading_blocks)``."""
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    doc.setDefaultFont(QFont(opts.font_family, opts.font_size))
    doc.setPageSize(QSizeF(content_width, content_height))
    cursor = QTextCursor(doc)
    first_block = [True]
    heading_blocks = []
    number_counter = [0]

    def new_block():
        if first_block[0]:
            first_block[0] = False
        else:
            cursor.insertBlock()

    def base_char_fmt(**kwargs):
        return _widget_char_format(opts, **kwargs)

    def insert_toc():
        if not toc_entries:
            return
        new_block()
        fmt = QTextBlockFormat()
        fmt.setAlignment(Qt.AlignmentFlag.AlignLeft)
        fmt.setTopMargin(0)
        fmt.setBottomMargin(10)
        cursor.setBlockFormat(fmt)
        _insert_text(cursor, opts.toc_title,
                     base_char_fmt(bold=True, size=opts.font_size + 2))
        for entry in toc_entries:
            new_block()
            pfmt = QTextBlockFormat()
            pfmt.setAlignment(Qt.AlignmentFlag.AlignLeft)
            pfmt.setLeftMargin(0)
            pfmt.setTopMargin(0)
            pfmt.setBottomMargin(4)
            cursor.setBlockFormat(pfmt)
            page = ""
            if toc_pages is not None:
                page = str(toc_pages.get(entry["index"], ""))
            label = entry["text"]
            dots = "." * max(4, 70 - len(label) - len(page))
            _insert_text(cursor, f"{label} {dots} {page}",
                         base_char_fmt(size=opts.font_size))
        # Page break before the body starts after a TOC.
        new_block()
        brk = QTextBlockFormat()
        brk.setPageBreakPolicy(QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
        cursor.setBlockFormat(brk)

    if opts.include_toc and toc_entries and toc_pages is not None:
        insert_toc()

    for block in blocks:
        kind = block["type"]
        if kind != "numbered_item":
            number_counter[0] = 0
        if kind == "page_break":
            if not first_block[0]:
                new_block()
                brk = QTextBlockFormat()
                brk.setPageBreakPolicy(
                    QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
                cursor.setBlockFormat(brk)
            continue

        if kind == "heading":
            level = max(1, min(int(block.get("level", 1)), 3))
            sizes = {1: opts.font_size + 3, 2: opts.font_size + 1.5,
                     3: opts.font_size + 0.5}
            new_block()
            pfmt = QTextBlockFormat()
            pfmt.setAlignment(Qt.AlignmentFlag.AlignLeft)
            pfmt.setTopMargin(12 if level == 1 else 8)
            pfmt.setBottomMargin(6)
            cursor.setBlockFormat(pfmt)
            _insert_text(cursor, block.get("text", ""),
                         base_char_fmt(bold=True, size=sizes[level]))
            heading_blocks.append(cursor.block())
            continue

        if kind == "numbered_item":
            number_counter[0] += 1
            new_block()
            pfmt = QTextBlockFormat()
            pfmt.setAlignment(Qt.AlignmentFlag.AlignJustify if opts.justify
                              else Qt.AlignmentFlag.AlignLeft)
            pfmt.setLeftMargin(24)
            pfmt.setTextIndent(-18)
            pfmt.setLineHeight(int(opts.line_spacing * 100),
                               QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            pfmt.setBottomMargin(4)
            cursor.setBlockFormat(pfmt)
            _insert_text(cursor, f"{number_counter[0]}. ", base_char_fmt())
            _insert_text(cursor, block.get("text", ""), base_char_fmt())
            continue

        if kind == "bullet_item":
            new_block()
            pfmt = QTextBlockFormat()
            pfmt.setAlignment(Qt.AlignmentFlag.AlignJustify if opts.justify
                              else Qt.AlignmentFlag.AlignLeft)
            pfmt.setLeftMargin(24)
            pfmt.setTextIndent(-14)
            pfmt.setLineHeight(int(opts.line_spacing * 100),
                               QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            pfmt.setBottomMargin(4)
            cursor.setBlockFormat(pfmt)
            _insert_text(cursor, "\u2022 ", base_char_fmt())
            _insert_text(cursor, block.get("text", ""), base_char_fmt())
            continue

        if kind == "table":
            rows = block.get("rows") or []
            if not rows:
                continue
            cols = max(len(r) for r in rows)
            new_block()
            pfmt = QTextBlockFormat()
            pfmt.setTopMargin(6)
            pfmt.setBottomMargin(8)
            cursor.setBlockFormat(pfmt)
            table_fmt = QTextTableFormat()
            table_fmt.setBorder(0.75)
            table_fmt.setBorderStyle(QTextTableFormat.BorderStyle.BorderStyle_Solid)
            table_fmt.setCellPadding(4)
            table_fmt.setCellSpacing(0)
            table_fmt.setWidth(QTextLength(
                QTextLength.Type.PercentageLength, 100))
            table_fmt.setAlignment(Qt.AlignmentFlag.AlignCenter)
            table = cursor.insertTable(len(rows), cols, table_fmt)
            for r, row in enumerate(rows):
                for c in range(cols):
                    cell = table.cellAt(r, c)
                    cell_cursor = cell.firstCursorPosition()
                    text = str(row[c]) if c < len(row) else ""
                    cell_cursor.insertText(
                        text, base_char_fmt(bold=(r == 0), size=opts.font_size - 1))
            # Move the main cursor outside the table (to the document end)
            # so subsequent blocks are not laid out inside the last cell.
            cursor = QTextCursor(doc)
            cursor.movePosition(QTextCursor.MoveOperation.End)
            first_block[0] = False
            continue

        if kind == "image":
            path = block.get("path") or ""
            image = QImage(path) if path else QImage()
            if image.isNull():
                # Missing image: render a clear placeholder instead of crashing.
                new_block()
                pfmt = QTextBlockFormat()
                pfmt.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cursor.setBlockFormat(pfmt)
                _insert_text(cursor, f"[Image not found: {os.path.basename(path)}]",
                             base_char_fmt(italic=True))
                continue
            new_block()
            pfmt = QTextBlockFormat()
            pfmt.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pfmt.setTopMargin(6)
            pfmt.setBottomMargin(6)
            cursor.setBlockFormat(pfmt)
            image_fmt = QTextImageFormat()
            image_fmt.setName(path)
            max_width = min(content_width - 20, image.width())
            if image.width() > max_width:
                scale = max_width / image.width()
                image_fmt.setWidth(image.width() * scale)
                image_fmt.setHeight(image.height() * scale)
            else:
                image_fmt.setWidth(image.width())
                image_fmt.setHeight(image.height())
            cursor.insertImage(image_fmt)
            if block.get("caption"):
                new_block()
                pfmt = QTextBlockFormat()
                pfmt.setAlignment(Qt.AlignmentFlag.AlignCenter)
                pfmt.setBottomMargin(8)
                cursor.setBlockFormat(pfmt)
                _insert_text(cursor, block["caption"],
                             base_char_fmt(italic=True, size=opts.font_size - 1))
            continue

        # Default: paragraph.
        new_block()
        pfmt = QTextBlockFormat()
        pfmt.setAlignment(Qt.AlignmentFlag.AlignJustify if opts.justify
                          else Qt.AlignmentFlag.AlignLeft)
        pfmt.setLineHeight(int(opts.line_spacing * 100),
                           QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        pfmt.setBottomMargin(6)
        cursor.setBlockFormat(pfmt)
        _insert_text(cursor, block.get("text", ""), base_char_fmt())

    # Force a layout pass so pageCount/block geometries are current.
    doc.size()
    return doc, heading_blocks


def _heading_page(doc: QTextDocument, block, content_height: float, page_count: int) -> int:
    try:
        top = doc.documentLayout().blockBoundingRect(block).top()
    except Exception:
        top = 0.0
    page = int(top // max(1.0, content_height)) + 1
    return max(1, min(page, max(1, page_count)))


def render_draft_pdf(document, output_path: str | os.PathLike,
                     options: PageOptions | None = None,
                     **overrides) -> dict:
    """Render a drafting document to a paged PDF and return export metadata.

    Parameters
    ----------
    document:
        A ``DraftDocument``-like object, mapping or list of blocks.
    output_path:
        Destination PDF path; parent folders are created. Existing files are
        overwritten only by this low-level renderer (the caller adds versioned
        names as needed for user exports).
    options / overrides:
        ``PageOptions`` fields can be passed as keyword overrides too.

    Returns
    -------
    dict with ``path``, ``page_count``, ``bytes``, ``sha256``, ``toc``.
    """
    _ensure_qt_app()
    opts = options or PageOptions()
    if overrides:
        opts = PageOptions(**{**opts.__dict__, **overrides})
    output_path = os.fspath(output_path)
    os.makedirs(os.path.dirname(os.path.abspath(output_path)) or ".", exist_ok=True)

    blocks = normalise_blocks(document)
    heading_entries = [
        {"index": i, "text": b.get("text", ""), "level": int(b.get("level", 1))}
        for i, b in enumerate(blocks) if b["type"] == "heading"
    ]

    writer = QPdfWriter(output_path)
    writer.setResolution(96)
    writer.setPageSize(QPageSize(_PAGE_SIZES.get(opts.page_size.upper(),
                                                 QPageSize.PageSizeId.A4)))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
    if opts.title:
        try:
            writer.setTitle(opts.title)
        except Exception:
            pass
    page_w = float(writer.width())
    page_h = float(writer.height())
    top_cm, right_cm, bottom_cm, left_cm = opts.margins_cm
    px_per_cm = 96.0 / 2.54
    left = left_cm * px_per_cm
    right = right_cm * px_per_cm
    top = top_cm * px_per_cm
    bottom = bottom_cm * px_per_cm
    content_w = max(100.0, page_w - left - right)
    content_h = max(100.0, page_h - top - bottom)

    include_toc = bool(opts.include_toc and heading_entries)
    toc_pages = {entry["index"]: 1 for entry in heading_entries} if include_toc else None
    doc = None
    heading_blocks = []
    page_count = 1
    # Two-pass (up to 3 iterations) TOC page resolution with a fixed-width
    # TOC layout so adding page numbers does not change pagination.
    passes = 3 if include_toc else 1
    for _ in range(passes):
        doc, heading_blocks = _build_document(
            blocks, opts, content_w, content_h,
            toc_pages=toc_pages if include_toc else None,
            toc_entries=heading_entries if include_toc else None)
        page_count = max(1, int(doc.pageCount()))
        if not include_toc:
            break
        changed = False
        for entry, block in zip(heading_entries, heading_blocks):
            page = _heading_page(doc, block, content_h, page_count)
            if toc_pages.get(entry["index"]) != page:
                toc_pages[entry["index"]] = page
                changed = True
        if not changed:
            break

    painter = QPainter(writer)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    footer_font = QFont(opts.font_family, 9)
    painter.setPen(Qt.GlobalColor.black)
    for page_idx in range(page_count):
        if page_idx:
            writer.newPage()
        painter.save()
        painter.setClipRect(QRectF(left, top, content_w, content_h))
        painter.translate(left, top - page_idx * content_h)
        doc.drawContents(painter, QRectF(0, page_idx * content_h,
                                         content_w, content_h))
        painter.restore()

        painter.setFont(footer_font)
        if opts.header_text:
            painter.drawText(QRectF(left, max(4.0, top * 0.32),
                                    content_w, top * 0.45),
                             int(Qt.AlignmentFlag.AlignLeft.value |
                                 Qt.AlignmentFlag.AlignVCenter.value),
                             opts.header_text)
        footer_bits = []
        if opts.footer_text:
            footer_bits.append(opts.footer_text)
        if opts.page_numbers:
            footer_bits.append(f"Page {page_idx + 1} of {page_count}")
        if footer_bits:
            footer_text = "    |    ".join(footer_bits)
            painter.drawText(QRectF(left, page_h - bottom * 0.72,
                                    content_w, bottom * 0.55),
                             int(Qt.AlignmentFlag.AlignRight.value |
                                 Qt.AlignmentFlag.AlignVCenter.value),
                             footer_text)
    painter.end()

    with open(output_path, "rb") as handle:
        data = handle.read()
    return {
        "path": output_path,
        "page_count": page_count,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "toc": [
            {"title": e["text"], "page": toc_pages[e["index"]]}
            for e in heading_entries
        ] if include_toc else [],
    }
