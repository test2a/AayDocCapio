"""Version compare / redline between DraftDocuments (Phase 7)."""

from __future__ import annotations

import difflib
import html
import re
from typing import Any

from core.drafting.document import DraftDocument


def _block_repr(block) -> str:
    if block.kind == "table":
        return "\n".join(" | ".join(r) for r in (block.rows or []))
    if block.kind == "image":
        return block.caption or block.alt or f"[image: {block.src}]"
    if block.kind == "page_break":
        return "[page break]"
    prefix = "#" * max(1, block.level) + " " if block.kind == "heading" else ""
    if block.kind in ("bullet_item", "numbered_item"):
        prefix = "- "
    return prefix + (block.text or "")


def _flatten(doc: DraftDocument) -> list[dict]:
    out = []
    for section in doc.sections or []:
        for block in section.blocks or []:
            out.append({
                "section_id": section.id,
                "section_title": section.title,
                "block_id": block.id,
                "kind": block.kind,
                "text": _block_repr(block),
            })
    return out


def _word_redline(old: str, new: str) -> str:
    old_parts = re.split(r"(\s+)", old or "")
    new_parts = re.split(r"(\s+)", new or "")
    matcher = difflib.SequenceMatcher(None, old_parts, new_parts)
    out = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            out.append(html.escape("".join(old_parts[i1:i2])))
        elif tag == "delete":
            out.append("<del>" + html.escape("".join(old_parts[i1:i2])) + "</del>")
        elif tag == "insert":
            out.append("<ins>" + html.escape("".join(new_parts[j1:j2])) + "</ins>")
        else:
            out.append("<del>" + html.escape("".join(old_parts[i1:i2])) + "</del>")
            out.append("<ins>" + html.escape("".join(new_parts[j1:j2])) + "</ins>")
    return "".join(out)


def diff_documents(old: DraftDocument, new: DraftDocument) -> dict[str, Any]:
    """Block-level diff with word-level redline HTML and unified text."""
    old_blocks = _flatten(old)
    new_blocks = _flatten(new)
    old_texts = [b["text"] for b in old_blocks]
    new_texts = [b["text"] for b in new_blocks]
    matcher = difflib.SequenceMatcher(None, old_texts, new_texts)
    changes: list[dict] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag == "delete":
            for idx in range(i1, i2):
                b = old_blocks[idx]
                changes.append({
                    "kind": "removed", "block_id": b["block_id"],
                    "section": b["section_title"], "old": b["text"],
                    "new": "", "redline_html":
                        "<del>" + html.escape(b["text"]) + "</del>",
                })
        elif tag == "insert":
            for idx in range(j1, j2):
                b = new_blocks[idx]
                changes.append({
                    "kind": "added", "block_id": b["block_id"],
                    "section": b["section_title"], "old": "",
                    "new": b["text"], "redline_html":
                        "<ins>" + html.escape(b["text"]) + "</ins>",
                })
        elif tag == "replace":
            old_slice = old_blocks[i1:i2]
            new_slice = new_blocks[j1:j2]
            paired = min(len(old_slice), len(new_slice))
            for k in range(paired):
                old_b = old_slice[k]
                new_b = new_slice[k]
                changes.append({
                    "kind": "changed",
                    "block_id": new_b["block_id"],
                    "old_block_id": old_b["block_id"],
                    "section": new_b["section_title"] or old_b["section_title"],
                    "old": old_b["text"], "new": new_b["text"],
                    "redline_html": _word_redline(old_b["text"], new_b["text"]),
                })
            for old_b in old_slice[paired:]:
                changes.append({
                    "kind": "removed", "block_id": old_b["block_id"],
                    "section": old_b["section_title"], "old": old_b["text"],
                    "new": "", "redline_html":
                        "<del>" + html.escape(old_b["text"]) + "</del>",
                })
            for new_b in new_slice[paired:]:
                changes.append({
                    "kind": "added", "block_id": new_b["block_id"],
                    "section": new_b["section_title"], "old": "",
                    "new": new_b["text"], "redline_html":
                        "<ins>" + html.escape(new_b["text"]) + "</ins>",
                })
    unified = list(difflib.unified_diff(
        [f"[{b['section_title']}] {b['text']}" for b in old_blocks],
        [f"[{b['section_title']}] {b['text']}" for b in new_blocks],
        fromfile="older", tofile="newer", lineterm=""))
    summary = {
        "added": sum(1 for c in changes if c["kind"] == "added"),
        "removed": sum(1 for c in changes if c["kind"] == "removed"),
        "changed": sum(1 for c in changes if c["kind"] == "changed"),
        "total": len(changes),
        "identical": not changes,
    }
    return {
        "changes": changes,
        "summary": summary,
        "unified_text": "\n".join(unified),
        "old_title": getattr(old, "title", "") or "",
        "new_title": getattr(new, "title", "") or "",
    }


def diff_from_json(old_json: str, new_json: str) -> dict[str, Any]:
    return diff_documents(DraftDocument.from_json(old_json),
                          DraftDocument.from_json(new_json))


def render_redline_html(diff: dict[str, Any]) -> str:
    """Render a self-contained HTML fragment for the compare dialog."""
    summary = diff.get("summary") or {}
    header = (
        "<div class='redline-summary'>"
        f"<b>{html.escape(diff.get('old_title') or 'Older')} → "
        f"{html.escape(diff.get('new_title') or 'Newer')}</b> · "
        f"+{summary.get('added', 0)} added · "
        f"-{summary.get('removed', 0)} removed · "
        f"~{summary.get('changed', 0)} changed</div>")
    if not diff.get("changes"):
        return header + "<p>No differences.</p>"
    rows = []
    for change in diff["changes"]:
        rows.append(
            "<div class='redline-row'>"
            f"<div class='redline-meta'>{html.escape(str(change.get('kind')))}"
            f" · {html.escape(str(change.get('section') or ''))}</div>"
            f"<div class='redline-text'>{change.get('redline_html', '')}</div>"
            "</div>")
    return ("<div class='redline'>" + header + "".join(rows) + "</div>")
