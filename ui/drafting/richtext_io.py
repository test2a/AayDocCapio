"""Rich-text <-> ``DraftDocument`` conversion helpers.

The structured ``DraftDocument`` model remains the single source of truth.  This
module holds the Qt-aware glue that renders the model into a ``QTextDocument``
for the rich-text editor and converts an edited ``QTextDocument`` back into the
model without losing block kinds, inline marks, tables, images, page breaks,
captions or stable IDs.

Design notes
------------
* Every top-level block gets a :class:`BlockMeta` (``QTextBlockUserData``) that
  carries its model ``id``, ``kind``, ``level``, section id and payload/meta.
  Existing IDs are reused across edits; brand new blocks receive a fresh ID and
  the user data is updated the first time they are converted back.
* Tables store their metadata as a JSON string in ``QTextFormat``'s
  ``UserProperty`` on the ``QTextTableFormat``.
* Inline marks use real character formats (bold weight, italic, anchor for
  links, monospace + a custom property for inline code) and convert back to the
  model's Markdown inline subset (``**bold**``, ``*italic*``, `` `code` ``,
  ``[label](href)``).
* Images are added as document resources (``QTextDocument.ImageResource``) and
  carry their original ``src``/``alt``/``caption``/``width`` in user data.
  A caption is rendered after a U+2028 line separator inside the same block.
* Page breaks are visible marker blocks carrying ``kind='page_break'`` user
  data; the marker text is ignored when converting back to the model.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QTextBlockFormat,
    QTextBlockUserData,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QTextImageFormat,
    QTextListFormat,
    QTextTableFormat,
)

from core.drafting.document import (
    BLOCK_KINDS,
    LIST_KINDS,
    Block,
    DraftDocument,
    Section,
    new_id,
)

PAGE_BREAK_RICH_TEXT = "------- Page break -------"
CAPTION_SEP = "\u2028"
USER_PROP = QTextFormat.Property.UserProperty

_INLINE_TOKEN_RE = re.compile(
    r"(\*\*\*.+?\*\*\*|\*\*.+?\*\*|\*[^*\n]+?\*|`[^`\n]+`|\[[^\]]+\]\([^)]+\))"
)
_LINK_RE = re.compile(r"^\[([^\]]+)\]\(([^)]+)\)$")

_HEADING_SIZES = {1: 18.0, 2: 15.0, 3: 13.0, 4: 12.0, 5: 11.0, 6: 11.0}


class BlockMeta(QTextBlockUserData):
    """``QTextBlockUserData`` carrying model block metadata."""

    def __init__(self, payload: dict[str, Any] | None = None):
        super().__init__()
        self.payload = dict(payload or {})


@dataclass
class InlineSpan:
    """A run of inline text with its active model marks."""

    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False
    link: str = ""


# ---------------------------------------------------------------------------
# Inline markdown subset <-> spans <-> Qt character formats
# ---------------------------------------------------------------------------

def parse_inline(text: str) -> list[InlineSpan]:
    """Parse the model's inline Markdown subset into styled spans."""
    text = "" if text is None else str(text)
    return _parse_inline(text, bold=False, italic=False, code=False, link="")


def _parse_inline(
    text: str,
    *,
    bold: bool,
    italic: bool,
    code: bool,
    link: str,
) -> list[InlineSpan]:
    spans: list[InlineSpan] = []
    if not text:
        return spans
    pos = 0
    for match in _INLINE_TOKEN_RE.finditer(text):
        if match.start() > pos:
            spans.append(
                InlineSpan(
                    text[pos:match.start()],
                    bold=bold,
                    italic=italic,
                    code=code,
                    link=link,
                )
            )
        token = match.group(0)
        if token.startswith("***") and token.endswith("***") and len(token) >= 6:
            inner = token[3:-3]
            spans.extend(
                _parse_inline(
                    inner, bold=True, italic=True, code=code, link=link
                )
            )
        elif token.startswith("**") and token.endswith("**") and len(token) >= 4:
            inner = token[2:-2]
            spans.extend(
                _parse_inline(
                    inner, bold=True, italic=italic, code=code, link=link
                )
            )
        elif token.startswith("*") and token.endswith("*") and len(token) >= 2:
            inner = token[1:-1]
            spans.extend(
                _parse_inline(
                    inner, bold=bold, italic=True, code=code, link=link
                )
            )
        elif token.startswith("`") and token.endswith("`"):
            spans.append(
                InlineSpan(
                    token[1:-1],
                    bold=bold,
                    italic=italic,
                    code=True,
                    link=link,
                )
            )
        elif token.startswith("["):
            link_match = _LINK_RE.match(token)
            if link_match:
                spans.extend(
                    _parse_inline(
                        link_match.group(1),
                        bold=bold,
                        italic=italic,
                        code=code,
                        link=link_match.group(2),
                    )
                )
            else:
                spans.append(
                    InlineSpan(
                        token, bold=bold, italic=italic, code=code, link=link
                    )
                )
        else:
            spans.append(
                InlineSpan(
                    token, bold=bold, italic=italic, code=code, link=link
                )
            )
        pos = match.end()
    if pos < len(text):
        spans.append(
            InlineSpan(
                text[pos:], bold=bold, italic=italic, code=code, link=link
            )
        )
    return spans


def _char_format_for_span(
    span: InlineSpan,
    theme: Any = None,
    heading_size: float | None = None,
) -> QTextCharFormat:
    fmt = QTextCharFormat()
    if span.bold:
        fmt.setFontWeight(QFont.Weight.Bold)
    if span.italic:
        fmt.setFontItalic(True)
    if span.code:
        fmt.setFontFamilies(["monospace"])
        fmt.setProperty(USER_PROP, "code")
        if theme is not None and getattr(theme, "bg_table_alt", ""):
            fmt.setBackground(QColor(theme.bg_table_alt))
    if span.link:
        fmt.setAnchor(True)
        fmt.setAnchorHref(span.link)
        fmt.setFontUnderline(True)
        link_color = ""
        if theme is not None:
            link_color = getattr(theme, "info", "") or getattr(theme, "accent", "")
        if link_color:
            fmt.setForeground(QColor(link_color))
    if heading_size:
        fmt.setFontPointSize(float(heading_size))
    return fmt


def _insert_inline_markdown(
    cursor: QTextCursor,
    text: str,
    theme: Any = None,
    heading_size: float | None = None,
) -> None:
    if not text:
        return
    for span in parse_inline(text):
        if not span.text:
            continue
        fmt = _char_format_for_span(span, theme, heading_size)
        value = span.text.replace("\r\n", "\n").replace("\r", "\n")
        cursor.insertText(value.replace("\n", CAPTION_SEP), fmt)


def _inline_markdown_from_block(block) -> str:
    """Convert a block's character formats back to the inline Markdown subset."""
    runs: list[list[Any]] = []
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        if frag.isValid():
            cf = frag.charFormat()
            if not cf.isImageFormat():
                txt = frag.text().replace(CAPTION_SEP, "\n")
                # Ignore an orphaned image replacement character.
                txt = txt.replace("\ufffc", "")
                if txt:
                    bold = int(cf.fontWeight()) >= int(QFont.Weight.Bold)
                    italic = bool(cf.fontItalic())
                    code = cf.property(USER_PROP) == "code"
                    link = cf.anchorHref() if cf.isAnchor() else ""
                    key = (bold, italic, code, link or "")
                    if runs and runs[-1][0] == key:
                        runs[-1][1] += txt
                    else:
                        runs.append([key, txt])
        it += 1
    return "".join(
        _markdown_for_run(text, bold, italic, code, link)
        for (bold, italic, code, link), text in runs
    )


def _markdown_for_run(
    text: str,
    bold: bool,
    italic: bool,
    code: bool,
    link: str,
) -> str:
    if not text:
        return ""
    if (bold or italic or code or link) and "\n" in text:
        return "\n".join(
            _markdown_for_run(line, bold, italic, code, link)
            for line in text.split("\n")
        )
    if code:
        piece = f"`{text}`"
    elif bold and italic:
        piece = f"***{text}***"
    elif bold:
        piece = f"**{text}**"
    elif italic:
        piece = f"*{text}*"
    else:
        piece = text
    if link:
        piece = f"[{piece}]({link})"
    return piece


# ---------------------------------------------------------------------------
# Images and tables
# ---------------------------------------------------------------------------

def _image_resource_key(src: str) -> str:
    src = "" if src is None else str(src)
    if not src:
        return QUrl("drafting-image://missing").toString()
    if src.startswith("file:"):
        return src
    if "://" in src:
        return src
    path = os.path.abspath(os.path.expanduser(src))
    return QUrl.fromLocalFile(path).toString()


def _load_image(src: str, alt: str, theme: Any = None) -> QImage:
    path = "" if src is None else str(src)
    if path.startswith("file:"):
        path = QUrl(path).toLocalFile() or path
    elif "://" in path:
        path = ""
    img = QImage(path) if path else QImage()
    if img.isNull():
        img = QImage(320, 80, QImage.Format.Format_ARGB32)
        bg = QColor(235, 235, 235)
        fg = QColor(80, 80, 80)
        if theme is not None:
            if getattr(theme, "bg_table_alt", ""):
                bg = QColor(theme.bg_table_alt)
            if getattr(theme, "text_muted", ""):
                fg = QColor(theme.text_muted)
        img.fill(bg)
        painter = QPainter(img)
        try:
            painter.setPen(fg)
            label = alt or os.path.basename(path) or "Image"
            painter.drawText(img.rect(), Qt.AlignmentFlag.AlignCenter, label)
        finally:
            painter.end()
    return img


def add_image_resource(
    qdoc: QTextDocument, src: str, alt: str = "", theme: Any = None
) -> str:
    """Register an image on ``qdoc`` and return the resource URL/key."""
    key = _image_resource_key(src)
    qdoc.addResource(
        QTextDocument.ResourceType.ImageResource,
        QUrl(key),
        _load_image(src, alt, theme),
    )
    return key


def make_table_format(
    payload: dict[str, Any] | None = None, theme: Any = None
) -> QTextTableFormat:
    fmt = QTextTableFormat()
    fmt.setBorder(1)
    fmt.setBorderCollapse(True)
    fmt.setCellPadding(4)
    fmt.setCellSpacing(0)
    if theme is not None and getattr(theme, "border", ""):
        fmt.setBorderBrush(QColor(theme.border))
    if payload:
        fmt.setProperty(
            USER_PROP,
            json.dumps(payload, ensure_ascii=False, default=str),
        )
    return fmt


def _table_payload(table) -> dict[str, Any]:
    try:
        raw = table.format().property(USER_PROP)
    except Exception:
        return {}
    if isinstance(raw, str) and raw:
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _write_table_payload(table, payload: dict[str, Any]) -> None:
    try:
        fmt = table.format()
        fmt.setProperty(
            USER_PROP,
            json.dumps(payload, ensure_ascii=False, default=str),
        )
        table.setFormat(fmt)
    except Exception:
        pass


def _extract_table_rows(table) -> list[list[str]]:
    rows: list[list[str]] = []
    row_count = table.rows()
    col_count = table.columns()
    for r in range(row_count):
        row: list[str] = []
        for c in range(col_count):
            cell = table.cellAt(r, c)
            first_block = cell.firstCursorPosition().block()
            end_pos = cell.lastCursorPosition().position()
            parts: list[str] = []
            block = first_block
            while block.isValid() and block.position() <= end_pos:
                parts.append(_inline_markdown_from_block(block))
                if block.position() >= end_pos:
                    break
                block = block.next()
            row.append("\n".join(parts))
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Model -> rich QTextDocument
# ---------------------------------------------------------------------------

def _payload_for_block(block: Block, section_id: str) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": block.id,
        "kind": block.kind,
        "level": block.level,
        "meta": dict(block.meta),
        "section_id": section_id,
    }
    if block.kind == "image":
        payload.update(
            {
                "src": block.src,
                "alt": block.alt,
                "caption": block.caption,
                "width": block.width,
            }
        )
    return payload


def _coerce_width(width: Any) -> float | None:
    if width is None or width == "":
        return None
    try:
        value = float(str(width).strip().rstrip("%"))
        return value if value > 0 else None
    except (TypeError, ValueError):
        return None


def _clear_list_and_format(cursor: QTextCursor) -> None:
    block = cursor.block()
    lst = block.textList()
    if lst is not None:
        lst.remove(block)
    cursor.setBlockFormat(QTextBlockFormat())


def populate_rich_document(
    qdoc: QTextDocument,
    doc: DraftDocument,
    *,
    theme: Any = None,
) -> None:
    """Clear ``qdoc`` and render ``doc`` into it, preserving block metadata."""
    qdoc.clear()
    cursor = QTextCursor(qdoc)
    need_new_block = False
    previous_list: tuple[str, int] | None = None

    for section in doc.sections:
        sid = section.id
        if section.title.strip():
            if need_new_block:
                cursor.insertBlock()
            bf = QTextBlockFormat()
            bf.setHeadingLevel(1)
            cursor.setBlockFormat(bf)
            cursor.block().setUserData(
                BlockMeta(
                    {
                        "kind": "heading",
                        "section_title": True,
                        "level": 1,
                        "section_id": sid,
                        "meta": {},
                    }
                )
            )
            _insert_inline_markdown(
                cursor, section.title, theme, heading_size=_HEADING_SIZES[1]
            )
            need_new_block = True
            previous_list = None

        for block in section.blocks:
            kind = block.kind
            if kind == "table":
                if need_new_block:
                    cursor.insertBlock()
                    _clear_list_and_format(cursor)
                rows = [list(r) for r in (block.rows or [])]
                if not rows:
                    rows = [[""]]
                cols = max(1, max(len(r) for r in rows))
                norm_rows = [r + [""] * (cols - len(r)) for r in rows]
                payload = _payload_for_block(block, sid)
                table_fmt = make_table_format(payload, theme)
                table = cursor.insertTable(
                    len(norm_rows), cols, table_fmt
                )
                for r_idx, row in enumerate(norm_rows):
                    for c_idx, cell_text in enumerate(row):
                        cell_cur = table.cellAt(
                            r_idx, c_idx
                        ).firstCursorPosition()
                        _insert_inline_markdown(
                            cell_cur, cell_text, theme, heading_size=None
                        )
                after = QTextCursor(qdoc)
                after.setPosition(table.lastPosition())
                after.movePosition(QTextCursor.MoveOperation.NextBlock)
                cursor = after
                need_new_block = False
                previous_list = None
                continue

            if kind == "image":
                if need_new_block:
                    cursor.insertBlock()
                _clear_list_and_format(cursor)
                payload = _payload_for_block(block, sid)
                cursor.block().setUserData(BlockMeta(payload))
                key = add_image_resource(
                    qdoc, block.src, block.alt or block.caption, theme
                )
                img_fmt = QTextImageFormat()
                img_fmt.setName(key)
                width = _coerce_width(block.width)
                if width:
                    img_fmt.setWidth(float(width))
                cursor.insertImage(img_fmt)
                if block.caption:
                    cap_fmt = QTextCharFormat()
                    if theme is not None and getattr(theme, "text_muted", ""):
                        cap_fmt.setForeground(QColor(theme.text_muted))
                    cap_fmt.setFontPointSize(10.0)
                    caption_text = (
                        block.caption.replace("\r", " ").replace("\n", " ")
                    )
                    cursor.insertText(CAPTION_SEP, cap_fmt)
                    cursor.insertText(caption_text, cap_fmt)
                need_new_block = True
                previous_list = None
                continue

            if kind == "page_break":
                if need_new_block:
                    cursor.insertBlock()
                _clear_list_and_format(cursor)
                payload = _payload_for_block(block, sid)
                cursor.block().setUserData(BlockMeta(payload))
                bf = QTextBlockFormat()
                bf.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cursor.setBlockFormat(bf)
                marker_fmt = QTextCharFormat()
                marker_fmt.setFontItalic(True)
                marker_fmt.setFontPointSize(10.0)
                if theme is not None and getattr(theme, "text_muted", ""):
                    marker_fmt.setForeground(QColor(theme.text_muted))
                cursor.insertText(PAGE_BREAK_RICH_TEXT, marker_fmt)
                need_new_block = True
                previous_list = None
                continue

            if kind == "heading":
                if need_new_block:
                    cursor.insertBlock()
                _clear_list_and_format(cursor)
                level = min(6, max(1, block.level or 1))
                bf = QTextBlockFormat()
                bf.setHeadingLevel(level)
                cursor.setBlockFormat(bf)
                payload = _payload_for_block(block, sid)
                cursor.block().setUserData(BlockMeta(payload))
                _insert_inline_markdown(
                    cursor,
                    block.text,
                    theme,
                    heading_size=_HEADING_SIZES.get(level, 12.0),
                )
                need_new_block = True
                previous_list = None
                continue

            if kind in LIST_KINDS:
                list_key = (kind, max(0, block.level))
                if need_new_block:
                    cursor.insertBlock()
                    existing = cursor.block().textList()
                    if (
                        previous_list == list_key
                        and existing is not None
                    ):
                        # Continue the same QTextList for proper numbering.
                        pass
                    else:
                        _clear_list_and_format(cursor)
                        list_fmt = QTextListFormat()
                        list_fmt.setStyle(
                            QTextListFormat.Style.ListDecimal
                            if kind == "numbered_item"
                            else QTextListFormat.Style.ListDisc
                        )
                        list_fmt.setIndent(max(1, block.level + 1))
                        cursor.createList(list_fmt)
                else:
                    _clear_list_and_format(cursor)
                    list_fmt = QTextListFormat()
                    list_fmt.setStyle(
                        QTextListFormat.Style.ListDecimal
                        if kind == "numbered_item"
                        else QTextListFormat.Style.ListDisc
                    )
                    list_fmt.setIndent(max(1, block.level + 1))
                    cursor.createList(list_fmt)
                payload = _payload_for_block(block, sid)
                cursor.block().setUserData(BlockMeta(payload))
                _insert_inline_markdown(cursor, block.text, theme)
                need_new_block = True
                previous_list = list_key
                continue

            # Paragraph.
            if need_new_block:
                cursor.insertBlock()
            _clear_list_and_format(cursor)
            bf = QTextBlockFormat()
            bf.setHeadingLevel(0)
            cursor.setBlockFormat(bf)
            payload = _payload_for_block(block, sid)
            cursor.block().setUserData(BlockMeta(payload))
            _insert_inline_markdown(cursor, block.text, theme)
            need_new_block = True
            previous_list = None


def build_rich_document(
    doc: DraftDocument, *, theme: Any = None
) -> QTextDocument:
    """Build and return a fresh ``QTextDocument`` for ``doc``."""
    qdoc = QTextDocument()
    populate_rich_document(qdoc, doc, theme=theme)
    return qdoc


# ---------------------------------------------------------------------------
# Rich QTextDocument -> model
# ---------------------------------------------------------------------------

def _payload_of(block) -> dict[str, Any] | None:
    ud = block.userData()
    if isinstance(ud, BlockMeta) and isinstance(ud.payload, dict):
        return dict(ud.payload)
    payload = getattr(ud, "payload", None)
    if isinstance(payload, dict):
        return dict(payload)
    return None


def _first_image_fragment(block):
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        if frag.isValid() and frag.charFormat().isImageFormat():
            return frag
        it += 1
    return None


def _extract_image(block, payload: dict[str, Any], image_frag) -> tuple[Any, str, str, Any]:
    src = str(payload.get("src") or "")
    alt = str(payload.get("alt") or "")
    width = payload.get("width")
    if not src and image_frag is not None:
        name = image_frag.charFormat().toImageFormat().name()
        if name.startswith("file:"):
            src = QUrl(name).toLocalFile() or name
        else:
            src = name
    raw = block.text().replace("\ufffc", "")
    if CAPTION_SEP in raw:
        caption = raw.split(CAPTION_SEP, 1)[1]
    else:
        caption = ""
    if width is None and image_frag is not None:
        w = image_frag.charFormat().toImageFormat().width()
        if w and w > 0:
            width = int(w)
    return src, alt, caption, width


def _section_defs(sections: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if sections:
        for raw in sections:
            if isinstance(raw, Section):
                result.append(
                    {
                        "id": raw.id,
                        "title": raw.title,
                        "meta": dict(raw.meta),
                    }
                )
            elif isinstance(raw, dict):
                result.append(
                    {
                        "id": str(raw.get("id") or new_id("sec")),
                        "title": str(raw.get("title") or ""),
                        "meta": dict(raw.get("meta") or {}),
                    }
                )
    return result


def section_skeletons(doc: DraftDocument) -> list[dict[str, Any]]:
    """Return lightweight section metadata/ID skeletons for ``doc``."""
    return [
        {"id": s.id, "title": s.title, "meta": dict(s.meta)}
        for s in (doc.sections if doc is not None else [])
    ]


def rich_document_to_model(
    qdoc: QTextDocument,
    *,
    doc_id: str | None = None,
    title: str = "",
    meta: dict[str, Any] | None = None,
    schema_version: int = 1,
    sections: Any = None,
    default_section_id: str | None = None,
) -> DraftDocument:
    """Convert an edited ``QTextDocument`` back into a ``DraftDocument``.

    Existing block IDs/meta (from :class:`BlockMeta` user data or table format
    properties) are reused.  Blocks created by editing do not have user data;
    they receive a fresh ID which is written back to the block so repeated
    conversions are stable.
    """
    defs = _section_defs(sections)
    if not defs:
        defs = [
            {
                "id": str(default_section_id or new_id("sec")),
                "title": "",
                "meta": {},
            }
        ]
    order: list[str] = []
    sections_map: dict[str, Section] = {}
    for item in defs:
        sid = item["id"]
        if sid in sections_map:
            continue
        order.append(sid)
        sections_map[sid] = Section(
            id=sid,
            title=item.get("title") or "",
            meta=dict(item.get("meta") or {}),
            blocks=[],
        )
    current_sid = order[0]
    seen_ids: set[str] = set()

    def unique_id(candidate: str | None) -> str:
        bid = str(candidate or "") or new_id("blk")
        if bid in seen_ids:
            bid = new_id("blk")
        seen_ids.add(bid)
        return bid

    block = qdoc.begin()
    processed_tables: set[tuple[int, int]] = set()
    while block.isValid():
        cur = QTextCursor(block)
        table = cur.currentTable()
        if table is not None:
            key = (table.firstPosition(), table.lastPosition())
            if key not in processed_tables:
                processed_tables.add(key)
                payload = _table_payload(table)
                bid = unique_id(payload.get("id"))
                sid = payload.get("section_id")
                if sid not in sections_map:
                    sid = current_sid
                current_sid = sid
                new_payload = {
                    "id": bid,
                    "kind": "table",
                    "section_id": sid,
                    "meta": dict(payload.get("meta") or {}),
                }
                _write_table_payload(table, new_payload)
                sections_map[sid].blocks.append(
                    Block.table(
                        _extract_table_rows(table),
                        id=bid,
                        meta=dict(new_payload["meta"]),
                    )
                )
            block = block.next()
            continue

        payload = _payload_of(block)
        if payload and payload.get("section_title"):
            sid = payload.get("section_id")
            if sid not in sections_map:
                sid = current_sid
            sections_map[sid].title = _inline_markdown_from_block(block)
            block = block.next()
            continue

        kind = None
        if payload and payload.get("kind") in BLOCK_KINDS:
            if payload["kind"] != "table":
                kind = payload["kind"]
        image_frag = _first_image_fragment(block)
        text_md = _inline_markdown_from_block(block)
        if kind is None:
            if block.text().strip() == PAGE_BREAK_RICH_TEXT:
                kind = "page_break"
            elif image_frag is not None:
                kind = "image"
            elif block.textList() is not None:
                style = block.textList().format().style()
                kind = (
                    "numbered_item"
                    if style == QTextListFormat.Style.ListDecimal
                    else "bullet_item"
                )
            elif block.blockFormat().headingLevel() > 0:
                kind = "heading"
            else:
                kind = "paragraph"

        if kind in ("paragraph", "heading", "bullet_item", "numbered_item"):
            if not text_md.strip():
                block = block.next()
                continue

        bid = unique_id((payload or {}).get("id"))
        sid = (payload or {}).get("section_id")
        if sid not in sections_map:
            sid = current_sid
        current_sid = sid
        meta_dict = dict((payload or {}).get("meta") or {})

        new_payload: dict[str, Any] = {
            "id": bid,
            "kind": kind,
            "section_id": sid,
            "meta": meta_dict,
        }
        if kind == "heading":
            lvl = block.blockFormat().headingLevel()
            if lvl <= 0:
                lvl = int((payload or {}).get("level") or 1)
            lvl = min(6, max(1, lvl))
            new_payload["level"] = lvl
            model_block = Block(
                kind="heading",
                id=bid,
                text=text_md,
                level=lvl,
                meta=meta_dict,
            )
        elif kind in LIST_KINDS:
            if payload is not None and "level" in payload:
                lvl = int(payload.get("level") or 0)
            else:
                tl = block.textList()
                lvl = max(0, tl.format().indent() - 1) if tl else 0
            new_payload["level"] = lvl
            model_block = Block(
                kind=kind,
                id=bid,
                text=text_md,
                level=lvl,
                meta=meta_dict,
            )
        elif kind == "page_break":
            model_block = Block.page_break(id=bid, meta=meta_dict)
        elif kind == "image":
            src, alt, caption, width = _extract_image(
                block, payload or {}, image_frag
            )
            new_payload.update(
                {
                    "src": src,
                    "alt": alt,
                    "caption": caption,
                    "width": width,
                }
            )
            model_block = Block.image(
                src=src,
                alt=alt,
                caption=caption,
                width=width,
                id=bid,
                meta=meta_dict,
            )
        else:
            model_block = Block.paragraph(
                text_md, id=bid, meta=meta_dict
            )
        block.setUserData(BlockMeta(new_payload))
        sections_map[sid].blocks.append(model_block)
        block = block.next()

    section_list = [sections_map[sid] for sid in order]
    return DraftDocument(
        title=title,
        sections=section_list,
        id=doc_id or new_id("doc"),
        schema_version=schema_version,
        meta=dict(meta or {}),
    )


def clone_document(doc: DraftDocument) -> DraftDocument:
    """Return a deep copy of ``doc`` via its JSON-friendly dict form."""
    if doc is None:
        return None
    return DraftDocument.from_dict(doc.to_dict())
