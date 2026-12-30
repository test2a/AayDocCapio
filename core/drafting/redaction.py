"""Text/document/PDF redaction helpers (Phase 7)."""

from __future__ import annotations

import copy
import os
import re
import tempfile
from datetime import datetime, timezone

from core.drafting.document import DraftDocument

REDACTION_PRESETS: dict[str, str] = {
    "pan": r"\b[A-Z]{5}[0-9]{4}[A-Z]\b",
    "tan": r"\b[A-Z]{4}[0-9]{5}[A-Z]\b",
    "gstin": r"\b\d{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z]\b",
    "aadhaar": r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b",
    "email": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
    "phone": r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)",
    "bank_account": r"\b\d{9,18}\b",
    "dob": r"\b\d{2}[-/.]\d{2}[-/.]\d{4}\b",
}


def build_patterns(terms=None, presets=None, patterns=None):
    """Return compiled regex patterns (terms sorted longest-first)."""
    compiled = []
    for name in presets or []:
        key = str(name).lower()
        if key not in REDACTION_PRESETS:
            raise ValueError(f"Unknown redaction preset: {name}")
        compiled.append((key, re.compile(REDACTION_PRESETS[key], re.IGNORECASE)))
    for term in sorted({str(t) for t in (terms or []) if str(t)},
                       key=len, reverse=True):
        compiled.append((f"term:{term}", re.compile(re.escape(term),
                                                    re.IGNORECASE)))
    for pat in patterns or []:
        if isinstance(pat, (re.Pattern, type(re.compile("")))):
            compiled.append((getattr(pat, "pattern", str(pat)), pat))
        else:
            compiled.append((str(pat), re.compile(str(pat), re.IGNORECASE)))
    return compiled


def redact_text(text: str, *, terms=None, presets=None, patterns=None,
                replacement: str = "[REDACTED]") -> str:
    result = "" if text is None else str(text)
    for _name, rx in build_patterns(terms, presets, patterns):
        result = rx.sub(replacement, result)
    return result


def _redact_value(value, redact):
    """Recursively redact string values inside JSON-like metadata."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [_redact_value(item, redact) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(item, redact) for item in value)
    if isinstance(value, dict):
        # Keep keys (IDs, citation ledger keys, section keys) intact so
        # references and lookups continue to resolve.
        return {key: _redact_value(item, redact)
                for key, item in value.items()}
    return value


def _redact_doc(doc: DraftDocument, compiled, replacement: str) -> int:
    count = 0

    def redact(value: str) -> str:
        nonlocal count
        out = "" if value is None else str(value)
        for _name, rx in compiled:
            out, n = rx.subn(replacement, out)
            count += n
        return out

    doc.title = redact(doc.title)
    for section in doc.sections or []:
        section.title = redact(section.title)
        section.meta = _redact_value(section.meta, redact)
        for block in section.blocks or []:
            block.text = redact(block.text)
            block.caption = redact(block.caption)
            block.alt = redact(block.alt)
            block.meta = _redact_value(block.meta, redact)
            if block.rows:
                block.rows = [[redact(str(cell)) for cell in row]
                              for row in block.rows]
    # Case details, cover-page fields, registries, comments and suggestions
    # all feed exports/cover pages or remain in the stored draft, so redact
    # their string values too rather than leaving sensitive terms behind.
    doc.meta = _redact_value(doc.meta or {}, redact)
    return count


def redact_document(doc: DraftDocument, *, terms=None, presets=None,
                    patterns=None, replacement: str = "[REDACTED]") -> DraftDocument:
    if doc is None:
        raise ValueError("A draft document is required")
    compiled = build_patterns(terms, presets, patterns)
    result = DraftDocument.from_dict(copy.deepcopy(doc.to_dict()))
    count = _redact_doc(result, compiled, replacement)
    result.meta["redaction"] = {
        "presets": [str(p).lower() for p in (presets or [])],
        "terms_count": len([t for t in (terms or []) if str(t)]),
        "patterns_count": len(patterns or []),
        "replacements": count,
        "applied_at": datetime.now(timezone.utc).isoformat(),
    }
    return result


def _span_redaction_rects(doc, compiled):
    """Yield (page_index, rect, text) for matches using raw char boxes.

    Characters from every span on a line are concatenated before matching so
    an identifier split across differently styled spans is still found and
    redacted as one block.
    """
    import pymupdf  # noqa: F401 - ensure dependency available
    hits = []
    seen = set()
    for page_index, page in enumerate(doc):
        raw = page.get_text("rawdict")
        for block in raw.get("blocks", []):
            for line in block.get("lines", []):
                chars = []
                for span in line.get("spans", []):
                    chars.extend(span.get("chars", []) or [])
                if not chars:
                    continue
                text = "".join(ch.get("c", "") for ch in chars)
                if not text:
                    continue
                for _name, rx in compiled:
                    for match in rx.finditer(text):
                        start, end = match.span()
                        boxes = [chars[i].get("bbox")
                                 for i in range(start, min(end, len(chars)))
                                 if chars[i].get("bbox")]
                        if not boxes:
                            continue
                        x0 = min(b[0] for b in boxes)
                        y0 = min(b[1] for b in boxes)
                        x1 = max(b[2] for b in boxes)
                        y1 = max(b[3] for b in boxes)
                        key = (page_index, round(x0, 1), round(y0, 1),
                               round(x1, 1), round(y1, 1))
                        if key in seen:
                            continue
                        seen.add(key)
                        hits.append((page_index, (x0, y0, x1, y1),
                                     match.group(0)))
    return hits


def redact_pdf(input_path: str, output_path: str, *, terms=None, presets=None,
               patterns=None, replacement: str = "[REDACTED]") -> dict:
    """Permanently redact matching text in a PDF using PyMuPDF."""
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("PyMuPDF is required for PDF redaction") from exc
    compiled = build_patterns(terms, presets, patterns)
    out_abs = os.path.abspath(os.fspath(output_path))
    in_abs = os.path.abspath(os.fspath(input_path))
    os.makedirs(os.path.dirname(out_abs) or ".", exist_ok=True)
    same_file = in_abs == out_abs
    temp_out = None
    if same_file:
        fd, temp_out = tempfile.mkstemp(
            prefix=".redact-", suffix=".pdf",
            dir=os.path.dirname(out_abs) or ".")
        os.close(fd)
    save_target = temp_out if same_file else output_path
    doc = pymupdf.open(input_path)
    try:
        hits = _span_redaction_rects(doc, compiled)
        page_hits: dict[int, list] = {}
        for page_index, rect, text in hits:
            page_hits.setdefault(page_index, []).append((rect, text))
        replacements = 0
        for page_index, entries in page_hits.items():
            page = doc[page_index]
            rects = []
            seen = set()
            for rect_tuple, _text in entries:
                key = tuple(round(v, 1) for v in rect_tuple)
                if key in seen:
                    continue
                seen.add(key)
                rect = pymupdf.Rect(*rect_tuple)
                rects.append(rect)
            if not rects:
                continue
            for rect in rects:
                page.add_redact_annot(rect, fill=(0, 0, 0))
            page.apply_redactions()
            for rect in rects:
                fontsize = max(6.0, min(10.0, max(6.0, rect.height - 1.5)))
                try:
                    page.insert_text(
                        (rect.x0 + 1.5, rect.y1 - 1.5), replacement,
                        fontsize=fontsize, color=(1, 1, 1), fontname="helv")
                    replacements += 1
                except Exception:
                    pass
        doc.save(save_target, deflate=True)
        pages = int(doc.page_count)
    except Exception:
        if temp_out:
            try:
                os.unlink(temp_out)
            except OSError:
                pass
        raise
    finally:
        doc.close()
    if same_file:
        os.replace(temp_out, output_path)
    return {
        "input": os.fspath(input_path),
        "output": os.fspath(output_path),
        "matched": len(hits),
        "replacements": replacements,
        "pages": pages,
        "presets": [str(p).lower() for p in (presets or [])],
    }
