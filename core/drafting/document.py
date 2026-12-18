"""core/drafting/document.py — Qt-free structured drafting document model.

The model is the single source of truth for a draft's content::

    DraftDocument
      └── Section (stable id, title, meta)
            └── Block (stable id, kind, payload)
                  kinds: heading, paragraph, numbered_item, bullet_item,
                         table, image, page_break

Inline formatting lives in ``Block.text`` as a small, documented Markdown
subset: ``**bold**``, ``*italic*``, `` `code` ``, ``[label](href)``.  That
keeps the model plain, renderer-agnostic and lossless through JSON while the
HTML helper turns the markup into escaped tags.  Table blocks store a list of
rows (first row is the header row).  Image blocks carry ``src``, ``alt``,
``caption`` and optional ``width``.

Serialization:
* ``to_json()`` / ``from_json()`` — canonical schema-versioned JSON that
  preserves document/section/block IDs.
* ``to_markdown()`` / ``from_markdown()`` — deterministic Markdown for a
  source-mode editor and import; headings, paragraphs, bullet/numbered lists,
  pipe tables, images (``![alt](src)``) and ``<!-- page-break -->`` markers
  round-trip.  Parsing always creates fresh stable IDs.
* ``to_html()`` — deterministic escaped HTML fragment for preview/export.

No Qt imports live here; a future web editor or a PDF renderer can consume the
same model or its JSON directly.
"""

from __future__ import annotations

import html
import json
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterator

SCHEMA_VERSION = 1
PAGE_BREAK_MARKER = "<!-- page-break -->"
BLOCK_KINDS = (
    "heading",
    "paragraph",
    "numbered_item",
    "bullet_item",
    "table",
    "image",
    "page_break",
)
LIST_KINDS = ("bullet_item", "numbered_item")

_IMAGE_RE = re.compile(r'^!\[(.*?)\]\((\S+?)(?:\s+"(.*)")?\)\s*$')
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_NUMBERED_RE = re.compile(r"^(\s*)(\d+)[.)]\s+(.*)$")
_INLINE_RE = re.compile(
    r"(\*\*.+?\*\*|\*[^*\n]+?\*|`[^`\n]+`|\[[^\]]+\]\([^)]+\))"
)
_SEPARATOR_CELL_RE = re.compile(r"^:?-{1,}:?$")


def new_id(prefix: str = "id") -> str:
    """Return a new stable random identifier with a readable prefix."""
    return f"{prefix}_{uuid.uuid4().hex}"


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass
class Block:
    """A single content block with a stable ID.

    Fields other than ``kind``/``id`` are payload-specific:
    * heading: ``text`` + ``level`` (1..6)
    * paragraph / numbered_item / bullet_item: ``text`` (+ ``level`` for lists)
    * table: ``rows`` (list of cell-value lists; row 0 is the header)
    * image: ``src``, ``alt``, ``caption``, ``width``
    * page_break: no payload
    * any kind: optional free-form ``meta`` dict
    """

    kind: str
    id: str = field(default_factory=lambda: new_id("blk"))
    text: str = ""
    level: int = 0
    rows: list[list[str]] = field(default_factory=list)
    src: str = ""
    alt: str = ""
    caption: str = ""
    width: int | str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in BLOCK_KINDS:
            raise ValueError(f"Unsupported block kind: {self.kind!r}")
        self.id = str(self.id) if self.id else new_id("blk")
        self.text = "" if self.text is None else str(self.text)
        self.level = _as_int(self.level, 0)
        if self.kind == "heading":
            self.level = min(6, max(1, self.level or 1))
        if self.kind == "table":
            cleaned: list[list[str]] = []
            for row in self.rows or []:
                if isinstance(row, dict):
                    row = list(row.values())
                cleaned.append(["" if c is None else str(c) for c in row])
            self.rows = cleaned
        self.meta = dict(self.meta or {})

    # -- convenience constructors -------------------------------------
    @classmethod
    def heading(cls, text: str, level: int = 1, **kwargs: Any) -> "Block":
        return cls(kind="heading", text=text, level=level, **kwargs)

    @classmethod
    def paragraph(cls, text: str, **kwargs: Any) -> "Block":
        return cls(kind="paragraph", text=text, **kwargs)

    @classmethod
    def bullet(cls, text: str, level: int = 0, **kwargs: Any) -> "Block":
        return cls(kind="bullet_item", text=text, level=level, **kwargs)

    @classmethod
    def numbered(cls, text: str, level: int = 0, **kwargs: Any) -> "Block":
        return cls(kind="numbered_item", text=text, level=level, **kwargs)

    @classmethod
    def table(cls, rows: list[list[str]], **kwargs: Any) -> "Block":
        return cls(kind="table", rows=rows, **kwargs)

    @classmethod
    def image(
        cls,
        src: str,
        alt: str = "",
        caption: str = "",
        width: int | str | None = None,
        **kwargs: Any,
    ) -> "Block":
        return cls(
            kind="image",
            src=src,
            alt=alt,
            caption=caption,
            width=width,
            **kwargs,
        )

    @classmethod
    def page_break(cls, **kwargs: Any) -> "Block":
        return cls(kind="page_break", **kwargs)

    # -- serialization ------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "text": self.text,
            "level": self.level,
            "rows": [list(r) for r in self.rows],
            "src": self.src,
            "alt": self.alt,
            "caption": self.caption,
            "width": self.width,
            "meta": dict(self.meta),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Block":
        if not isinstance(data, dict):
            raise TypeError("Block.from_dict expects a dict")
        kind = str(data.get("kind") or "paragraph")
        if kind not in BLOCK_KINDS:
            raise ValueError(f"Unsupported block kind: {kind!r}")
        rows = data.get("rows") or []
        return cls(
            kind=kind,
            id=str(data.get("id") or new_id("blk")),
            text=data.get("text") or "",
            level=_as_int(data.get("level"), 0),
            rows=rows,
            src=str(data.get("src") or ""),
            alt=str(data.get("alt") or ""),
            caption=str(data.get("caption") or ""),
            width=data.get("width"),
            meta=dict(data.get("meta") or {}),
        )


@dataclass
class Section:
    """An ordered section grouping blocks; has its own stable ID."""

    title: str = ""
    blocks: list[Block] = field(default_factory=list)
    id: str = field(default_factory=lambda: new_id("sec"))
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.id = str(self.id) if self.id else new_id("sec")
        self.title = "" if self.title is None else str(self.title)
        self.blocks = list(self.blocks or [])
        self.meta = dict(self.meta or {})

    def add_block(self, block: Block | str, **fields: Any) -> Block:
        if isinstance(block, Block):
            blk = block
        else:
            blk = Block(kind=str(block), **fields)
        self.blocks.append(blk)
        return blk

    @property
    def block_ids(self) -> list[str]:
        return [b.id for b in self.blocks]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "meta": dict(self.meta),
            "blocks": [b.to_dict() for b in self.blocks],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Section":
        if not isinstance(data, dict):
            raise TypeError("Section.from_dict expects a dict")
        blocks: list[Block] = []
        for raw in data.get("blocks") or []:
            if isinstance(raw, Block):
                blocks.append(raw)
            elif isinstance(raw, dict):
                blocks.append(Block.from_dict(raw))
        return cls(
            id=str(data.get("id") or new_id("sec")),
            title=data.get("title") or "",
            meta=dict(data.get("meta") or {}),
            blocks=blocks,
        )


@dataclass
class DraftDocument:
    """Ordered sections of structured blocks with a stable document ID."""

    title: str = ""
    sections: list[Section] = field(default_factory=list)
    id: str = field(default_factory=lambda: new_id("doc"))
    schema_version: int = SCHEMA_VERSION
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.id = str(self.id) if self.id else new_id("doc")
        self.title = "" if self.title is None else str(self.title)
        self.sections = list(self.sections or [])
        self.schema_version = _as_int(self.schema_version, SCHEMA_VERSION)
        self.meta = dict(self.meta or {})

    # -- editing helpers ----------------------------------------------
    def add_section(
        self,
        title: str = "",
        *,
        position: int | None = None,
        meta: dict[str, Any] | None = None,
        section_id: str | None = None,
    ) -> Section:
        section = Section(
            title=title,
            id=section_id or new_id("sec"),
            meta=meta or {},
        )
        if position is None:
            self.sections.append(section)
        else:
            self.sections.insert(max(0, int(position)), section)
        return section

    def add_block(
        self,
        block: Block | str,
        *,
        section_id: str | None = None,
        **fields: Any,
    ) -> Block:
        blk = block if isinstance(block, Block) else Block(kind=str(block), **fields)
        if section_id is not None:
            for section in self.sections:
                if section.id == section_id:
                    section.blocks.append(blk)
                    return blk
            raise KeyError(f"Unknown section id: {section_id}")
        if not self.sections:
            self.sections.append(Section())
        self.sections[-1].blocks.append(blk)
        return blk

    def find_section(self, section_id: str) -> Section | None:
        for section in self.sections:
            if section.id == section_id:
                return section
        return None

    def iter_blocks(self) -> Iterator[Block]:
        for section in self.sections:
            yield from section.blocks

    def find_block(self, block_id: str) -> Block | None:
        for block in self.iter_blocks():
            if block.id == block_id:
                return block
        return None

    def text_content(self) -> str:
        """Plain-text extraction (no inline markup stripping beyond blocks)."""
        parts: list[str] = []
        for block in self.iter_blocks():
            if block.kind == "table":
                for row in block.rows:
                    parts.append("\t".join(row))
            elif block.kind == "image":
                parts.append(block.caption or block.alt)
            elif block.kind == "page_break":
                parts.append("\f")
            else:
                parts.append(block.text)
        return "\n".join(p for p in parts if p)

    # -- JSON ---------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "title": self.title,
            "meta": dict(self.meta),
            "sections": [s.to_dict() for s in self.sections],
        }

    def to_json(self, *, indent: int | None = None) -> str:
        data = self.to_dict()
        if indent is None:
            return json.dumps(
                data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
        return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=indent)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DraftDocument":
        if not isinstance(data, dict):
            raise TypeError("DraftDocument.from_dict expects a dict")
        version = _as_int(data.get("schema_version", SCHEMA_VERSION), SCHEMA_VERSION)
        if version > SCHEMA_VERSION or version < 1:
            raise ValueError(f"Unsupported document schema version: {version}")
        sections: list[Section] = []
        for raw in data.get("sections") or []:
            if isinstance(raw, Section):
                sections.append(raw)
            elif isinstance(raw, dict):
                sections.append(Section.from_dict(raw))
        return cls(
            id=str(data.get("id") or new_id("doc")),
            title=data.get("title") or "",
            schema_version=version,
            meta=dict(data.get("meta") or {}),
            sections=sections,
        )

    @classmethod
    def from_json(cls, data: str | bytes | dict[str, Any]) -> "DraftDocument":
        if isinstance(data, DraftDocument):
            return data
        if isinstance(data, dict):
            return cls.from_dict(data)
        if isinstance(data, (bytes, bytearray)):
            data = data.decode("utf-8")
        if not isinstance(data, str):
            raise TypeError("DraftDocument.from_json expects JSON text, bytes or dict")
        return cls.from_dict(json.loads(data))

    # -- Markdown -----------------------------------------------------
    def to_markdown(self, *, include_title: bool = False) -> str:
        """Render the document as deterministic Markdown.

        ``include_title`` prepends ``# <title>`` when a title is present.
        Section titles are emitted as level-1 headings.
        """
        chunks: list[str] = []
        if include_title and self.title.strip():
            chunks.append(f"# {self.title.strip()}")
        for section in self.sections:
            body = _section_to_markdown(section)
            if body:
                chunks.append(body)
        return "\n\n".join(chunks) + ("\n" if chunks else "")

    @classmethod
    def from_markdown(
        cls,
        text: str,
        *,
        title: str = "",
        meta: dict[str, Any] | None = None,
        doc_id: str | None = None,
    ) -> "DraftDocument":
        """Parse Markdown into a single-section document with fresh IDs."""
        blocks = _parse_markdown_blocks(text or "")
        section = Section(title="", blocks=blocks)
        return cls(
            title=title,
            id=doc_id or new_id("doc"),
            meta=dict(meta or {}),
            sections=[section],
        )

    # -- HTML ---------------------------------------------------------
    def to_html(self, *, include_title: bool = True) -> str:
        """Render a deterministic, escaped HTML fragment for preview/export."""
        parts: list[str] = [
            (
                '<article class="draft-document" '
                f'data-document-id="{html.escape(self.id, quote=True)}" '
                f'data-schema-version="{self.schema_version}">'
            )
        ]
        if include_title and self.title.strip():
            parts.append(
                f'<h1 class="draft-title">{html.escape(self.title)}</h1>'
            )
        for section in self.sections:
            sid = html.escape(section.id, quote=True)
            parts.append(
                f'<section class="draft-section" data-section-id="{sid}">'
            )
            if section.title.strip():
                parts.append(
                    '<h2 class="draft-section-title">'
                    f"{html.escape(section.title)}</h2>"
                )
            parts.append(_blocks_to_html(section.blocks))
            parts.append("</section>")
        parts.append("</article>")
        return "\n".join(p for p in parts if p)


# ---------------------------------------------------------------------------
# Markdown helpers
# ---------------------------------------------------------------------------

def _escape_table_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _split_table_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells: list[str] = []
    current: list[str] = []
    escaped = False
    for ch in s:
        if escaped:
            current.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == "|":
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    cells.append("".join(current).strip())
    return cells


def _is_separator_row(cells: list[str]) -> bool:
    return bool(cells) and all(
        bool(_SEPARATOR_CELL_RE.match(cell.strip())) for cell in cells
    )


def _block_to_markdown_lines(
    block: Block, number_state: dict[int, int]
) -> tuple[list[str], bool]:
    """Return (lines, is_list_item) for one block."""
    kind = block.kind
    if kind == "heading":
        level = min(6, max(1, block.level or 1))
        return [f"{'#' * level} {block.text}"], False
    if kind == "paragraph":
        return [line for line in block.text.splitlines()] or [""], False
    if kind == "bullet_item":
        number_state.clear()
        indent = "  " * max(0, block.level)
        return [f"{indent}- {block.text}"], True
    if kind == "numbered_item":
        level = max(0, block.level)
        for deeper in [k for k in number_state if k > level]:
            del number_state[deeper]
        n = number_state.get(level, 0) + 1
        number_state[level] = n
        indent = "  " * level
        return [f"{indent}{n}. {block.text}"], True
    if kind == "page_break":
        number_state.clear()
        return [PAGE_BREAK_MARKER], False
    if kind == "table":
        number_state.clear()
        rows = block.rows or []
        if not rows:
            return [], False
        width = max(len(r) for r in rows)
        norm = [[_escape_table_cell(c) for c in r] + [""] * (width - len(r)) for r in rows]
        lines = ["| " + " | ".join(norm[0]) + " |"]
        lines.append("| " + " | ".join("---" for _ in range(width)) + " |")
        for row in norm[1:]:
            lines.append("| " + " | ".join(row) + " |")
        return lines, False
    if kind == "image":
        alt = block.alt.replace("]", "\\]")
        target = block.src + (f' "{block.caption}"' if block.caption else "")
        number_state.clear()
        return [f"![{alt}]({target})"], False
    return [], False


def _section_to_markdown(section: Section) -> str:
    items: list[tuple[list[str], bool]] = []
    if section.title.strip():
        items.append(([f"# {section.title.strip()}"], False))
    number_state: dict[int, int] = {}
    for block in section.blocks:
        lines, is_list = _block_to_markdown_lines(block, number_state)
        if not lines:
            continue
        if block.kind not in LIST_KINDS:
            number_state.clear()
        items.append((lines, is_list))
    if not items:
        return ""
    out: list[str] = []
    previous_list = False
    for lines, is_list in items:
        if out:
            out.append("\n" if (is_list and previous_list) else "\n\n")
        out.append("\n".join(lines))
        previous_list = is_list
    return "".join(out)


def _parse_markdown_blocks(text: str) -> list[Block]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[Block] = []
    para: list[str] = []

    def flush_para() -> None:
        if para:
            content = "\n".join(para).strip()
            para.clear()
            if content:
                blocks.append(Block.paragraph(content))

    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        if not stripped:
            flush_para()
            i += 1
            continue
        if stripped == PAGE_BREAK_MARKER:
            flush_para()
            blocks.append(Block.page_break())
            i += 1
            continue
        # Pipe table: one or more consecutive lines starting with '|'.
        if stripped.startswith("|"):
            flush_para()
            table_lines: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_lines.append(lines[i])
                i += 1
            parsed_rows = [_split_table_row(line) for line in table_lines]
            rows = [r for r in parsed_rows if not _is_separator_row(r)]
            if rows:
                width = max(len(r) for r in rows)
                rows = [r + [""] * (width - len(r)) for r in rows]
                blocks.append(Block.table(rows))
            continue
        image_match = _IMAGE_RE.match(stripped)
        if image_match:
            flush_para()
            blocks.append(
                Block.image(
                    src=image_match.group(2),
                    alt=image_match.group(1).replace("\\]", "]"),
                    caption=image_match.group(3) or "",
                )
            )
            i += 1
            continue
        heading_match = _HEADING_RE.match(stripped)
        if heading_match:
            flush_para()
            blocks.append(
                Block.heading(
                    heading_match.group(2).strip(),
                    level=len(heading_match.group(1)),
                )
            )
            i += 1
            continue
        bullet_match = _BULLET_RE.match(raw)
        if bullet_match:
            flush_para()
            level = len(bullet_match.group(1).expandtabs(2)) // 2
            blocks.append(Block.bullet(bullet_match.group(2).strip(), level=level))
            i += 1
            continue
        numbered_match = _NUMBERED_RE.match(raw)
        if numbered_match:
            flush_para()
            level = len(numbered_match.group(1).expandtabs(2)) // 2
            blocks.append(
                Block.numbered(numbered_match.group(3).strip(), level=level)
            )
            i += 1
            continue
        para.append(raw)
        i += 1
    flush_para()
    return blocks


# ---------------------------------------------------------------------------
# HTML helpers
# ---------------------------------------------------------------------------

def _safe_href(href: str) -> str:
    target = (href or "").strip()
    low = target.lower()
    if low.startswith(("javascript:", "vbscript:", "data:")):
        return "#"
    return target


def _render_inline_html(text: str) -> str:
    """Escape text and render the small inline markup subset to HTML."""
    text = "" if text is None else str(text)
    out: list[str] = []
    pos = 0
    for match in _INLINE_RE.finditer(text):
        plain = text[pos:match.start()]
        if plain:
            out.append(html.escape(plain).replace("\n", "<br>"))
        token = match.group(0)
        if token.startswith("**") and token.endswith("**"):
            out.append(f"<strong>{_render_inline_html(token[2:-2])}</strong>")
        elif token.startswith("*") and token.endswith("*") and len(token) >= 2:
            out.append(f"<em>{_render_inline_html(token[1:-1])}</em>")
        elif token.startswith("`") and token.endswith("`"):
            out.append(f"<code>{html.escape(token[1:-1])}</code>")
        elif token.startswith("["):
            link = re.match(r"^\[([^\]]+)\]\(([^)]+)\)$", token)
            if link:
                label = _render_inline_html(link.group(1))
                href = html.escape(_safe_href(link.group(2)), quote=True)
                out.append(f'<a href="{href}">{label}</a>')
            else:
                out.append(html.escape(token))
        else:
            out.append(html.escape(token))
        pos = match.end()
    tail = text[pos:]
    if tail:
        out.append(html.escape(tail).replace("\n", "<br>"))
    return "".join(out)


def _block_to_html(block: Block) -> str:
    bid = html.escape(block.id, quote=True)
    kind = block.kind
    if kind == "heading":
        level = min(6, max(1, block.level or 1))
        return (
            f'<h{level} data-block-id="{bid}">'
            f"{_render_inline_html(block.text)}</h{level}>"
        )
    if kind == "paragraph":
        return (
            f'<p data-block-id="{bid}">'
            f"{_render_inline_html(block.text)}</p>"
        )
    if kind == "page_break":
        return (
            f'<div class="page-break" data-block-id="{bid}" '
            'data-page-break="true"></div>'
        )
    if kind == "image":
        src = html.escape(block.src or "", quote=True)
        alt = html.escape(block.alt or "", quote=True)
        width_attr = ""
        if block.width not in (None, ""):
            width_attr = f' width="{html.escape(str(block.width), quote=True)}"'
        parts = [
            f'<figure class="draft-image" data-block-id="{bid}">',
            f'<img src="{src}" alt="{alt}"{width_attr}>',
        ]
        if block.caption:
            parts.append(
                f"<figcaption>{_render_inline_html(block.caption)}</figcaption>"
            )
        parts.append("</figure>")
        return "".join(parts)
    if kind == "table":
        rows = block.rows or []
        parts = [f'<table class="draft-table" data-block-id="{bid}">']
        if rows:
            header = "".join(
                f"<th>{_render_inline_html(c)}</th>" for c in rows[0]
            )
            parts.append(f"<thead><tr>{header}</tr></thead>")
            if len(rows) > 1:
                body_rows = []
                for row in rows[1:]:
                    cells = "".join(
                        f"<td>{_render_inline_html(c)}</td>" for c in row
                    )
                    body_rows.append(f"<tr>{cells}</tr>")
                parts.append("<tbody>" + "".join(body_rows) + "</tbody>")
        parts.append("</table>")
        return "".join(parts)
    return ""


def _render_list_html(blocks: list[Block]) -> str:
    out: list[str] = []
    stack: list[dict[str, Any]] = []
    for block in blocks:
        tag = "ol" if block.kind == "numbered_item" else "ul"
        level = max(0, block.level)
        while stack and level > stack[-1]["level"]:
            if not stack[-1]["li_open"]:
                out.append("<li>")
                stack[-1]["li_open"] = True
            out.append(f'<{tag} class="draft-list" data-level="{level}">')
            stack.append({"tag": tag, "level": level, "li_open": False})
            break
        while stack and (
            stack[-1]["level"] > level
            or (stack[-1]["level"] == level and stack[-1]["tag"] != tag)
        ):
            ctx = stack.pop()
            if ctx["li_open"]:
                out.append("</li>")
            out.append(f'</{ctx["tag"]}>')
        if not stack or level > stack[-1]["level"]:
            out.append(f'<{tag} class="draft-list" data-level="{level}">')
            stack.append({"tag": tag, "level": level, "li_open": False})
        if stack[-1]["li_open"]:
            out.append("</li>")
            stack[-1]["li_open"] = False
        out.append(
            f'<li data-block-id="{html.escape(block.id, quote=True)}">'
            f"{_render_inline_html(block.text)}"
        )
        stack[-1]["li_open"] = True
    while stack:
        ctx = stack.pop()
        if ctx["li_open"]:
            out.append("</li>")
        out.append(f'</{ctx["tag"]}>')
    return "".join(out)


def _blocks_to_html(blocks: list[Block]) -> str:
    parts: list[str] = []
    i = 0
    while i < len(blocks):
        block = blocks[i]
        if block.kind in LIST_KINDS:
            j = i
            while j < len(blocks) and blocks[j].kind in LIST_KINDS:
                j += 1
            parts.append(_render_list_html(blocks[i:j]))
            i = j
            continue
        rendered = _block_to_html(block)
        if rendered:
            parts.append(rendered)
        i += 1
    return "\n".join(parts)


def new_document(
    title: str = "",
    *,
    sections: list[Section] | None = None,
    meta: dict[str, Any] | None = None,
    doc_id: str | None = None,
) -> DraftDocument:
    """Create a new document with a stable ID and one empty section.

    Pass ``sections`` explicitly to start with custom sections instead of the
    default single blank section.
    """
    if sections is None:
        sections = [Section()]
    return DraftDocument(
        title=title,
        sections=list(sections),
        id=doc_id or new_id("doc"),
        meta=dict(meta or {}),
    )
