"""Editable DOCX export for the drafting workspace (Phase 8).

Mirrors the PDF renderer's block model into a native Word document using
``python-docx``: headings, justified paragraphs, simple ``**bold**`` /
``*italic*`` inline marks, bullet/numbered lists, tables, embedded images with
captions, explicit page breaks, running header/footer and PAGE/NUMPAGES fields.
The exported file is a normal editable .docx for counsel/office handoff.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass

from core.drafting.export.pdf import normalise_blocks


_INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*)")


@dataclass
class DocxOptions:
    """Formatting defaults aligned with the PDF exporter and Indian filings."""

    title: str = ""
    font_family: str = "Times New Roman"
    font_size: int = 12
    line_spacing: float = 1.5
    justify: bool = True
    header_text: str = ""
    footer_text: str = ""
    page_numbers: bool = True


def _require_docx():
    try:
        from docx import Document
        from docx.shared import Cm, Inches, Pt, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
    except ImportError as exc:  # pragma: no cover - depends on optional install
        raise RuntimeError(
            "python-docx is required for DOCX export. Install it with: "
            "pip install python-docx") from exc
    return (Document, Pt, Cm, Inches, RGBColor, WD_ALIGN_PARAGRAPH,
            OxmlElement, qn)


def _add_inline(paragraph, text: str, opts: DocxOptions, *, bold=False,
                italic=False, size=None):
    """Add text with simple **bold** / *italic* inline marks as runs."""
    from docx.shared import Pt
    for part in _INLINE_RE.split(str(text or "")):
        if not part:
            continue
        is_bold, is_italic = bold, italic
        body = part
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            body = part[2:-2]
            is_bold = True
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            body = part[1:-1]
            is_italic = True
        run = paragraph.add_run(body)
        run.font.name = opts.font_family
        run.font.size = Pt(float(size or opts.font_size))
        run.bold = bool(is_bold)
        run.italic = bool(is_italic)
        try:
            rpr = run._element.get_or_add_rPr()
            rfonts = rpr.find(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rFonts")
            if rfonts is None:
                from docx.oxml import OxmlElement
                rfonts = OxmlElement("w:rFonts")
                rpr.append(rfonts)
            for attr in ("ascii", "hAnsi", "eastAsia", "cs"):
                rfonts.set(
                    "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}" + attr,
                    opts.font_family)
        except Exception:
            pass


def _add_field(paragraph, field_name: str, opts: DocxOptions, *, size=None):
    """Append a Word field (PAGE/NUMPAGES) so page numbers stay editable."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    run = paragraph.add_run()
    run.font.name = opts.font_family
    run.font.size = Pt(float(size or opts.font_size))
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {field_name} "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    placeholder = OxmlElement("w:t")
    placeholder.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    for node in (begin, instr, separate, placeholder, end):
        run._r.append(node)


def _paragraph_spacing(paragraph, opts: DocxOptions, *, after=6,
                       before=0):
    from docx.shared import Pt
    fmt = paragraph.paragraph_format
    fmt.line_spacing = float(opts.line_spacing or 1.0)
    fmt.space_after = Pt(after)
    fmt.space_before = Pt(before)


def render_draft_docx(document, output_path: str | os.PathLike,
                      options: DocxOptions | None = None,
                      **overrides) -> dict:
    """Render a DraftDocument-like value to an editable ``.docx`` file."""
    (Document, Pt, Cm, Inches, RGBColor, WD_ALIGN_PARAGRAPH, OxmlElement,
     qn) = _require_docx()
    opts = options or DocxOptions()
    if overrides:
        opts = DocxOptions(**{**opts.__dict__, **overrides})
    output_path = os.fspath(output_path)
    os.makedirs(os.path.dirname(os.path.abspath(output_path)) or ".",
                exist_ok=True)
    blocks = normalise_blocks(document)

    doc = Document()
    # Page setup: A4 with familiar 2.54 cm filing margins.
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    for attr in ("top_margin", "bottom_margin", "left_margin",
                 "right_margin"):
        setattr(section, attr, Cm(2.54))

    # Base style.
    try:
        normal = doc.styles["Normal"]
        normal.font.name = opts.font_family
        normal.font.size = Pt(opts.font_size)
        rpr = normal.element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.append(rfonts)
        for attr in ("ascii", "hAnsi", "eastAsia", "cs"):
            rfonts.set(qn("w:" + attr), opts.font_family)
        normal.paragraph_format.line_spacing = float(opts.line_spacing)
    except Exception:
        pass

    header_p = section.header.paragraphs[0]
    if opts.header_text:
        header_p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        _add_inline(header_p, opts.header_text, opts, size=9)
    else:
        header_p.text = ""
    footer_p = section.footer.paragraphs[0]
    footer_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    bits_written = False
    if opts.footer_text:
        _add_inline(footer_p, opts.footer_text, opts, size=9)
        bits_written = True
    if opts.page_numbers:
        if bits_written:
            run = footer_p.add_run("    |    ")
            run.font.name = opts.font_family
            run.font.size = Pt(9)
        run = footer_p.add_run("Page ")
        run.font.name = opts.font_family
        run.font.size = Pt(9)
        _add_field(footer_p, "PAGE", opts, size=9)
        run = footer_p.add_run(" of ")
        run.font.name = opts.font_family
        run.font.size = Pt(9)
        _add_field(footer_p, "NUMPAGES", opts, size=9)

    core = doc.core_properties
    core.title = opts.title or "Draft"
    core.author = "AayDocCapio Drafting"
    core.subject = "Drafting export"
    core.comments = "Editable DOCX exported from AayDocCapio Drafting"

    counts = {"blocks": 0, "headings": 0, "tables": 0, "images": 0}

    for block in blocks:
        kind = block["type"]
        if kind == "page_break":
            doc.add_page_break()
            continue
        counts["blocks"] += 1
        if kind == "heading":
            level = max(1, min(int(block.get("level", 1)), 3))
            p = doc.add_paragraph(style=f"Heading {level}")
            _paragraph_spacing(p, opts, after=6,
                               before=12 if level == 1 else 8)
            try:
                p.paragraph_format.keep_with_next = True
            except Exception:
                pass
            size = {1: opts.font_size + 3, 2: opts.font_size + 2,
                    3: opts.font_size + 1}[level]
            _add_inline(p, block.get("text", ""), opts, bold=True, size=size)
            for run in p.runs:
                try:
                    run.font.color.rgb = RGBColor(0, 0, 0)
                except Exception:
                    pass
            counts["headings"] += 1
            continue
        if kind in ("numbered_item", "bullet_item"):
            style = "List Number" if kind == "numbered_item" else "List Bullet"
            try:
                p = doc.add_paragraph(style=style)
            except Exception:
                p = doc.add_paragraph()
            _paragraph_spacing(p, opts, after=4)
            if opts.justify:
                p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            _add_inline(p, block.get("text", ""), opts)
            continue
        if kind == "table":
            rows = block.get("rows") or []
            if not rows:
                continue
            cols = max(len(r) for r in rows)
            table = doc.add_table(rows=len(rows), cols=cols)
            try:
                table.style = "Table Grid"
            except Exception:
                pass
            for r, row in enumerate(rows):
                for c in range(cols):
                    cell = table.cell(r, c)
                    p = cell.paragraphs[0]
                    p.paragraph_format.space_after = Pt(0)
                    p.paragraph_format.line_spacing = 1.0
                    text = str(row[c]) if c < len(row) else ""
                    _add_inline(p, text, opts, bold=(r == 0),
                                size=opts.font_size - 1)
            counts["tables"] += 1
            continue
        if kind == "image":
            path = block.get("path") or ""
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _paragraph_spacing(p, opts, after=4, before=4)
            if path and os.path.isfile(path):
                try:
                    run = p.add_run()
                    run.add_picture(path, width=Inches(5.9))
                    counts["images"] += 1
                except Exception:
                    _add_inline(
                        p, f"[Image could not be embedded: {os.path.basename(path)}]",
                        opts, italic=True)
            else:
                _add_inline(
                    p, f"[Image not found: {os.path.basename(path)}]",
                    opts, italic=True)
            if block.get("caption"):
                cp = doc.add_paragraph()
                cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _paragraph_spacing(cp, opts, after=8)
                _add_inline(cp, block["caption"], opts, italic=True,
                            size=opts.font_size - 1)
            continue
        # Default: paragraph.
        p = doc.add_paragraph()
        _paragraph_spacing(p, opts, after=6)
        if opts.justify:
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        _add_inline(p, block.get("text", ""), opts)

    doc.save(output_path)
    with open(output_path, "rb") as handle:
        data = handle.read()
    return {
        "path": output_path,
        "format": "docx",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "blocks": counts["blocks"],
        "headings": counts["headings"],
        "tables": counts["tables"],
        "images": counts["images"],
    }
