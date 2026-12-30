"""core/drafting/index.py — Qt-free document extraction, preview and FTS5 index.

Phase 0 spike module for Decision D (ADR-14): PDF text extraction with
page/paragraph/line anchors, page rendering for the in-app viewer, a
SHA-256-keyed extraction cache and a matter-scoped SQLite FTS5 search index.

Design notes
------------
* **No Qt imports.**  PyMuPDF (``pymupdf`` / ``fitz``) is imported lazily so
  the rest of the drafting core can be imported without it; a missing install
  raises a clear :class:`ImportError` only when a PDF operation is attempted.
* **Anchors.**  Paragraphs are PyMuPDF text blocks; their bounding boxes and
  the bounding boxes of their lines are in PDF points with a top-left origin
  (``[x0, y0, x1, y1]``).  Line numbers are *never* invented: a line entry
  carries only text and bbox unless an OCR engine explicitly supplies more.
* **OCR hook.**  Pages whose embedded text layer is empty / very short are
  marked ``source = \"none\"`` unless an OCR callable succeeds.  An OCR
  callable has the signature::

      ocr_page(png_bytes, page_number=1, width=595.0, height=842.0) -> dict | str

  and may return a string, or a dict with any of ``text``, ``lines``,
  ``paragraphs`` (list of strings or ``{text, bbox}`` dicts) and
  ``confidence`` (float or None).  No mandatory dependency on Tesseract or
  RapidOCR: :func:`ocr_engine_status` reports an optional local engine
  (pytesseract + the ``tesseract`` binary) when present, and tests / callers
  can inject their own callable through :func:`extract_document` or
  :func:`extract_cached`.  When no engine is available the page is reported
  as ``source = \"none\"`` with no invented text.
* **Cache.**  :class:`ExtractionCache` writes one JSON file per SHA-256 under
  ``cache_dir`` atomically; corrupt files are ignored and overwritten.
* **Search.**  :class:`DocumentSearchIndex` uses plain SQLite with WAL mode
  and an FTS5 virtual table (``doc_index_chunks`` + ``doc_index_fts``).  All
  SQL is parameterised and every query can be restricted to one ``case_uid``
  so a matter never sees another matter's text.
"""

from __future__ import annotations

import csv
import hashlib
import html as _html
import io
import json
import os
import re
import shutil
import sqlite3
import textwrap
from datetime import datetime, timezone

EXTRACTION_SCHEMA_VERSION = 1

#: A page with fewer non-whitespace characters than this is treated as
#: having no usable text layer and is sent to OCR (when an engine exists).
OCR_TEXT_MIN_CHARS = 8

#: Non-PDF document formats handled by the Phase 10 text/spreadsheet extractor.
TEXT_EXTS = (".txt", ".md", ".csv", ".tsv", ".log", ".json", ".xml",
             ".html", ".htm")
SPREADSHEET_EXTS = (".xlsx", ".xlsm")

#: Zoom used for the rendered image handed to an OCR callable.
OCR_RENDER_ZOOM = 2.0

__all__ = [
    "EXTRACTION_SCHEMA_VERSION",
    "OCR_TEXT_MIN_CHARS",
    "DocumentSearchIndex",
    "ExtractionCache",
    "extract_document",
    "extract_cached",
    "file_sha256",
    "file_pages",
    "find_hits",
    "ocr_engine_status",
    "page_count",
    "render_page",
]


# ---------------------------------------------------------------------------
# Lazy PyMuPDF import
# ---------------------------------------------------------------------------

def _pymupdf():
    """Import PyMuPDF lazily with an actionable error message."""
    try:
        import pymupdf  # type: ignore
        return pymupdf
    except ImportError:
        try:
            import fitz as pymupdf  # type: ignore
            return pymupdf
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise ImportError(
                "PyMuPDF is required for PDF extraction and page rendering. "
                "Install it with: pip install pymupdf"
            ) from exc


# ---------------------------------------------------------------------------
# Small file helpers
# ---------------------------------------------------------------------------

def file_sha256(path) -> str:
    """Return the lowercase hex SHA-256 of the file at *path*."""
    digest = hashlib.sha256()
    with open(os.fspath(path), "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _round_box(box) -> list[float]:
    return [round(float(value), 2) for value in box]


def _normalise_text(text: str) -> str:
    return " ".join((text or "").split())


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# OCR engine probing and normalisation
# ---------------------------------------------------------------------------

def ocr_engine_status() -> dict:
    """Report whether an optional local OCR engine is usable.

    Returns ``{"available": bool, "engine": str, "reason": str}``.  The only
    built-in probe is ``pytesseract`` plus a ``tesseract`` binary on PATH;
    callers can always inject their own OCR callable instead.
    """
    try:
        import pytesseract  # noqa: F401  # type: ignore
    except Exception:
        return {
            "available": False,
            "engine": "",
            "reason": (
                "No optional OCR engine installed (pytesseract/tesseract not "
                "found). Image-only pages will be marked source='none'; pass "
                "an ocr_page callable to enable OCR."
            ),
        }
    binary = shutil.which("tesseract")
    if not binary:
        return {
            "available": False,
            "engine": "",
            "reason": (
                "pytesseract is installed but the tesseract binary is not on "
                "PATH. Image-only pages will be marked source='none'."
            ),
        }
    return {"available": True, "engine": "tesseract", "reason": ""}


def _builtin_ocr_page(png_bytes, page_number, width, height):
    """Fallback OCR via pytesseract when it is installed (optional).

    Returns the same shape accepted by :func:`_normalise_ocr_result`.  Any
    failure returns ``None`` so extraction degrades to ``source = \"none\"``.
    """
    try:
        from PIL import Image
        import pytesseract
    except Exception:
        return None
    try:
        image = Image.open(io.BytesIO(png_bytes))
        pixel_w, pixel_h = image.size
        data = pytesseract.image_to_data(
            image, output_type=pytesseract.Output.DICT)
    except Exception:
        return None

    scale_x = (float(width) / pixel_w) if pixel_w else 1.0
    scale_y = (float(height) / pixel_h) if pixel_h else 1.0
    grouped: dict[tuple, dict] = {}
    count = len(data.get("text") or [])
    for index in range(count):
        word = (data["text"][index] or "").strip()
        if not word:
            continue
        try:
            conf = float(data["conf"][index])
        except (TypeError, ValueError):
            conf = None
        left = float(data["left"][index])
        top = float(data["top"][index])
        w = float(data["width"][index])
        h = float(data["height"][index])
        key = (
            data.get("block_num", [0] * count)[index],
            data.get("par_num", [0] * count)[index],
            data.get("line_num", [0] * count)[index],
        )
        entry = grouped.get(key)
        if entry is None:
            grouped[key] = {
                "words": [word],
                "bbox": [left, top, left + w, top + h],
                "confs": [conf] if conf is not None else [],
            }
        else:
            entry["words"].append(word)
            box = entry["bbox"]
            entry["bbox"] = [
                min(box[0], left),
                min(box[1], top),
                max(box[2], left + w),
                max(box[3], top + h),
            ]
            if conf is not None:
                entry["confs"].append(conf)

    paragraphs = []
    all_confs = []
    for item in grouped.values():
        box = [
            item["bbox"][0] * scale_x,
            item["bbox"][1] * scale_y,
            item["bbox"][2] * scale_x,
            item["bbox"][3] * scale_y,
        ]
        all_confs.extend(item["confs"])
        text = " ".join(item["words"])
        paragraphs.append({
            "text": text,
            "bbox": box,
            "lines": [{"text": text, "bbox": box}],
        })
    if not paragraphs:
        return None
    confidence = (sum(all_confs) / len(all_confs) / 100.0) if all_confs else None
    return {"paragraphs": paragraphs, "confidence": confidence,
            "engine": "tesseract"}


def _normalise_ocr_result(result, page_bbox, page_number):
    """Normalise an OCR callable result into ``(paragraphs, confidence)``."""
    if result is None:
        return [], None
    if isinstance(result, str):
        result = {"text": result}
    if not isinstance(result, dict):
        return [], None

    confidence = result.get("confidence")
    if confidence is not None:
        try:
            confidence = float(confidence)
        except (TypeError, ValueError):
            confidence = None

    def _box(value):
        if isinstance(value, (list, tuple)) and len(value) == 4:
            return _round_box(value)
        return _round_box(page_bbox)

    def _lines(raw_lines):
        lines = []
        for item in raw_lines or []:
            if isinstance(item, str):
                text = item.strip()
                if text:
                    lines.append({"text": text, "bbox": _round_box(page_bbox)})
            elif isinstance(item, dict):
                text = (item.get("text") or "").strip()
                if text:
                    lines.append({"text": text, "bbox": _box(item.get("bbox"))})
        return lines

    paragraphs = []
    raw_paragraphs = result.get("paragraphs")
    if raw_paragraphs:
        for item in raw_paragraphs:
            if isinstance(item, str):
                text = item.strip()
                if text:
                    paragraphs.append({
                        "index": len(paragraphs),
                        "id": f"p{len(paragraphs)}",
                        "text": text,
                        "bbox": _round_box(page_bbox),
                        "lines": [],
                    })
            elif isinstance(item, dict):
                lines = _lines(item.get("lines"))
                text = (item.get("text") or "").strip()
                if not text and lines:
                    text = "\n".join(line["text"] for line in lines)
                if not text:
                    continue
                paragraphs.append({
                    "index": len(paragraphs),
                    "id": f"p{len(paragraphs)}",
                    "text": text,
                    "bbox": _box(item.get("bbox")),
                    "lines": lines,
                })
    else:
        text = (result.get("text") or "").strip()
        lines = _lines(result.get("lines"))
        if not text and lines:
            text = "\n".join(line["text"] for line in lines)
        if text:
            chunks = [part.strip() for part in re.split(r"\n\s*\n", text)
                      if part.strip()]
            if not chunks:
                chunks = [text]
            for chunk in chunks:
                paragraphs.append({
                    "index": len(paragraphs),
                    "id": f"p{len(paragraphs)}",
                    "text": chunk,
                    "bbox": _round_box(page_bbox),
                    "lines": lines if len(chunks) == 1 else [],
                })

    for index, paragraph in enumerate(paragraphs):
        paragraph["index"] = index
        paragraph["id"] = f"p{index}"
    return paragraphs, confidence


# ---------------------------------------------------------------------------
# Text extraction
# ---------------------------------------------------------------------------

def _extract_embedded_blocks(page, page_bbox):
    """Extract paragraphs/lines with bboxes from the embedded PDF text layer."""
    try:
        data = page.get_text("dict")
    except Exception:
        return []
    paragraphs = []
    for block in data.get("blocks") or []:
        if block.get("type", 0) != 0:
            continue
        raw_lines = []
        for line in block.get("lines") or []:
            text = "".join(
                span.get("text", "") for span in line.get("spans") or []
            ).strip()
            if not text:
                continue
            raw_lines.append({
                "text": text,
                "bbox": _round_box(line.get("bbox") or page_bbox),
            })
        if not raw_lines:
            continue
        combined = "\n".join(line["text"] for line in raw_lines)
        if not combined.strip():
            continue
        paragraphs.append({
            "index": len(paragraphs),
            "id": f"p{len(paragraphs)}",
            "text": combined,
            "bbox": _round_box(block.get("bbox") or page_bbox),
            "lines": raw_lines,
        })
    return paragraphs


def _render_page_png(page, zoom):
    pymupdf = _pymupdf()
    pixmap = page.get_pixmap(
        matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    return pixmap.tobytes("png")


# ---------------------------------------------------------------------------
# Non-PDF (text / JSON / CSV / HTML / XLSX) extraction and preview (Phase 10)
# ---------------------------------------------------------------------------

_TEXT_PAGE_WIDTH = 595.0
_TEXT_PAGE_HEIGHT = 842.0
_TEXT_MARGIN = 42.0
_TEXT_TOP = 56.0
_TEXT_LINE_HEIGHT = 13.6
_TEXT_FONT_SIZE = 10.0
_TEXT_WRAP_CHARS = 94
_TEXT_MAX_LINES = 53
_XLSX_MAX_ROWS_PER_SHEET = 4000


def document_format(path) -> str:
    """Return ``pdf``, ``text``, ``spreadsheet`` or ``other`` by extension."""
    ext = os.path.splitext(os.fspath(path))[1].lower()
    if ext == ".pdf":
        return "pdf"
    if ext in TEXT_EXTS:
        return "text"
    if ext in SPREADSHEET_EXTS:
        return "spreadsheet"
    if ext in (".xls", ".ods"):
        return "spreadsheet"
    return "other"


def _html_to_text(text: str) -> str:
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text or "")
    text = re.sub(r"(?i)<br\s*/?>|</(?:p|div|tr|li|h[1-6])>", "\n", text)
    text = re.sub(r"(?i)</t[dh]>", " | ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = _html.unescape(text)
    lines = []
    for raw in text.splitlines():
        clean = re.sub(r"[ \t]+", " ", raw).strip(" |\t ")
        if clean:
            lines.append(clean)
    return "\n".join(lines)


def _text_document_lines(path: str) -> list[str]:
    ext = os.path.splitext(path)[1].lower()
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        raw = handle.read()
    if ext == ".json":
        try:
            return json.dumps(json.loads(raw), indent=2,
                              ensure_ascii=False).splitlines()
        except ValueError:
            return raw.splitlines()
    if ext in (".html", ".htm"):
        return _html_to_text(raw).splitlines()
    if ext in (".csv", ".tsv"):
        delimiter = "\t" if ext == ".tsv" else ","
        lines = []
        try:
            for row in csv.reader(io.StringIO(raw), delimiter=delimiter):
                cells = [(str(cell or "").strip())[:200] for cell in row]
                if any(cells):
                    lines.append(" | ".join(cells))
        except csv.Error:
            return raw.splitlines()
        return lines
    return raw.splitlines()


def _spreadsheet_lines(path: str) -> list[tuple[str, list[str]]]:
    """Return ``[(sheet_title, lines)]`` for an XLSX/XLSM workbook."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in SPREADSHEET_EXTS:
        raise ValueError(
            f"Unsupported spreadsheet format {ext}; convert it to .xlsx for preview")
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover - depends on optional install
        raise RuntimeError(
            "openpyxl is required to preview spreadsheets") from exc
    workbook = load_workbook(filename=path, read_only=True, data_only=True)
    out: list[tuple[str, list[str]]] = []
    try:
        for sheet in workbook.worksheets:
            lines: list[str] = []
            rows = 0
            for row in sheet.iter_rows(values_only=True):
                cells = []
                for value in row or ():
                    if value is None:
                        cells.append("")
                    else:
                        cells.append(str(value).replace("\n", " ")[:200])
                if not any(c.strip() for c in cells):
                    continue
                lines.append(" | ".join(cells).strip())
                rows += 1
                if rows >= _XLSX_MAX_ROWS_PER_SHEET:
                    lines.append(
                        f"... (truncated after {_XLSX_MAX_ROWS_PER_SHEET} rows)")
                    break
            out.append((str(sheet.title or "Sheet"), lines))
    finally:
        try:
            workbook.close()
        except Exception:
            pass
    return out


def _layout_text_pages(lines: list[str], *, page_start: int = 1) -> list[dict]:
    """Lay out lines on A4-like text pages with deterministic bboxes."""
    wrapped: list[str] = []
    for line in lines or []:
        clean = str(line or "").replace("\t", "    ").rstrip()
        if not clean.strip():
            continue
        parts = textwrap.wrap(
            clean, width=_TEXT_WRAP_CHARS, break_long_words=True,
            break_on_hyphens=False, replace_whitespace=False,
            drop_whitespace=True) or [clean[:200]]
        wrapped.extend(parts)
    if not wrapped:
        wrapped = [""]
    pages = []
    chunk_size = _TEXT_MAX_LINES
    for offset in range(0, len(wrapped), chunk_size):
        chunk = wrapped[offset:offset + chunk_size]
        paragraphs = []
        for idx, text in enumerate(chunk):
            y = _TEXT_TOP + idx * _TEXT_LINE_HEIGHT
            x0 = _TEXT_MARGIN
            x1 = _TEXT_MARGIN + max(12.0, min(
                _TEXT_PAGE_WIDTH - 2 * _TEXT_MARGIN,
                len(text) * _TEXT_FONT_SIZE * 0.56))
            bbox = [round(x0, 2), round(y - _TEXT_FONT_SIZE, 2),
                    round(x1, 2), round(y + 3.0, 2)]
            paragraphs.append({
                "index": idx,
                "id": f"p{idx}",
                "text": text,
                "bbox": bbox,
                "lines": [{"text": text, "bbox": list(bbox)}],
            })
        pages.append({
            "page_number": page_start + len(pages),
            "width": _TEXT_PAGE_WIDTH,
            "height": _TEXT_PAGE_HEIGHT,
            "source": "embedded" if any(p["text"] for p in paragraphs) else "none",
            "ocr_confidence": None,
            "paragraphs": paragraphs if any(p["text"] for p in paragraphs) else [],
        })
    return pages


def _extract_non_pdf_document(source_path: str, fmt: str) -> dict:
    digest = file_sha256(source_path)
    size = os.path.getsize(source_path)
    if fmt == "text":
        pages = _layout_text_pages(_text_document_lines(source_path))
        kind = "text"
    elif fmt == "spreadsheet":
        pages = []
        for title, lines in _spreadsheet_lines(source_path):
            sheet_pages = _layout_text_pages(
                [f"Sheet: {title}", *lines],
                page_start=len(pages) + 1)
            pages.extend(sheet_pages)
        if not pages:
            pages = _layout_text_pages([""])
        kind = "spreadsheet"
    else:
        raise ValueError(
            f"Unsupported document type for preview: "
            f"{os.path.splitext(source_path)[1] or 'file'}")
    return {
        "schema_version": EXTRACTION_SCHEMA_VERSION,
        "path": source_path,
        "filename": os.path.basename(source_path),
        "sha256": digest,
        "size": size,
        "page_count": len(pages),
        "extracted_at": _utc_now(),
        "document_format": kind,
        "pages": pages,
    }


def _render_non_pdf_page(path: str, page_number: int, zoom: float) -> dict:
    pymupdf = _pymupdf()
    data = extract_document(path)
    total = int(data.get("page_count") or 0)
    if page_number < 1 or page_number > total:
        raise ValueError(
            f"page_number {page_number} out of range (1..{total})")
    info = data["pages"][page_number - 1]
    width = float(info.get("width") or _TEXT_PAGE_WIDTH)
    height = float(info.get("height") or _TEXT_PAGE_HEIGHT)
    document = pymupdf.open()
    try:
        page = document.new_page(width=width, height=height)
        for para in info.get("paragraphs") or []:
            text = str(para.get("text") or "")
            if not text:
                continue
            bbox = para.get("bbox") or [_TEXT_MARGIN, 70.0,
                                        width - _TEXT_MARGIN, 84.0]
            # Baseline sits near the bottom of the line bbox.
            page.insert_text(
                (float(bbox[0]), float(bbox[3]) - 2.0), text,
                fontsize=_TEXT_FONT_SIZE, fontname="helv", color=(0, 0, 0))
        pixmap = page.get_pixmap(
            matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        png = pixmap.tobytes("png")
        return {
            "png": png,
            "width": pixmap.width,
            "height": pixmap.height,
            "page_count": total,
            "page_number": page_number,
            "zoom": zoom,
        }
    finally:
        document.close()


def extract_document(path, *, ocr_page=None) -> dict:
    """Extract page geometry, paragraphs and line spans from a PDF.

    ``path`` must be a PDF file.  The returned dict is JSON-serialisable and
    has the shape::

        {
          "schema_version": 1,
          "path": "/abs/file.pdf",
          "filename": "file.pdf",
          "sha256": "<hex>",
          "size": 1234,
          "page_count": 2,
          "extracted_at": "2026-12-18T10:00:00+00:00",
          "pages": [
            {
              "page_number": 1,
              "width": 595.0,
              "height": 842.0,
              "source": "embedded" | "ocr" | "none",
              "ocr_confidence": None | float,
              "paragraphs": [
                {"index": 0, "id": "p0", "text": "...",
                 "bbox": [x0, y0, x1, y1],
                 "lines": [{"text": "...", "bbox": [x0, y0, x1, y1]}]}
              ],
            }
          ],
        }

    For image-only pages the embedded text layer is empty/very short.  If
    ``ocr_page`` (or an installed optional OCR engine) returns text, the page
    is marked ``source = \"ocr\"`` with its confidence; otherwise it is
    ``source = \"none\"`` with no paragraphs.
    """
    source_path = os.path.abspath(os.fspath(path))
    if not os.path.isfile(source_path):
        raise FileNotFoundError(source_path)
    fmt = document_format(source_path)
    if fmt != "pdf":
        return _extract_non_pdf_document(source_path, fmt)

    pymupdf = _pymupdf()
    ocr_callable = ocr_page
    if ocr_callable is None:
        if ocr_engine_status().get("available"):
            ocr_callable = _builtin_ocr_page

    digest = file_sha256(source_path)
    size = os.path.getsize(source_path)
    pages = []

    document = pymupdf.open(source_path)
    try:
        page_total = len(document)
        for page_index in range(page_total):
            page = document[page_index]
            page_number = page_index + 1
            rect = page.rect
            width = round(float(rect.width), 2)
            height = round(float(rect.height), 2)
            page_bbox = [0.0, 0.0, width, height]

            paragraphs = _extract_embedded_blocks(page, page_bbox)
            joined_text = " ".join(
                paragraph["text"] for paragraph in paragraphs)
            source = "embedded"
            ocr_confidence = None

            if len(_normalise_text(joined_text)) < OCR_TEXT_MIN_CHARS:
                ocr_paragraphs = []
                confidence = None
                if ocr_callable is not None:
                    try:
                        png = _render_page_png(page, OCR_RENDER_ZOOM)
                        result = ocr_callable(
                            png,
                            page_number=page_number,
                            width=width,
                            height=height,
                        )
                        ocr_paragraphs, confidence = _normalise_ocr_result(
                            result, page_bbox, page_number)
                    except Exception:
                        ocr_paragraphs, confidence = [], None
                ocr_text = " ".join(
                    paragraph["text"] for paragraph in ocr_paragraphs)
                if _normalise_text(ocr_text):
                    paragraphs = ocr_paragraphs
                    source = "ocr"
                    ocr_confidence = confidence
                else:
                    paragraphs = []
                    source = "none"
                    ocr_confidence = None

            pages.append({
                "page_number": page_number,
                "width": width,
                "height": height,
                "source": source,
                "ocr_confidence": ocr_confidence,
                "paragraphs": paragraphs,
            })
    finally:
        document.close()

    return {
        "schema_version": EXTRACTION_SCHEMA_VERSION,
        "path": source_path,
        "filename": os.path.basename(source_path),
        "sha256": digest,
        "size": size,
        "page_count": len(pages),
        "extracted_at": _utc_now(),
        "pages": pages,
    }


def file_pages(path) -> list[dict]:
    """Return lightweight ``[{page_number, width, height}]`` for a document."""
    source_path = os.path.abspath(os.fspath(path))
    if not os.path.isfile(source_path):
        raise FileNotFoundError(source_path)
    fmt = document_format(source_path)
    if fmt != "pdf":
        data = _extract_non_pdf_document(source_path, fmt)
        return [{"page_number": p["page_number"],
                 "width": p["width"], "height": p["height"]}
                for p in data["pages"]]
    pymupdf = _pymupdf()
    document = pymupdf.open(source_path)
    try:
        result = []
        for index in range(len(document)):
            rect = document[index].rect
            result.append({
                "page_number": index + 1,
                "width": round(float(rect.width), 2),
                "height": round(float(rect.height), 2),
            })
        return result
    finally:
        document.close()


def page_count(path) -> int:
    """Return the number of pages in a PDF without extracting text."""
    return len(file_pages(path))


def render_page(path, page_number, zoom=1.5) -> dict:
    """Render one 1-based PDF page to PNG bytes for preview.

    Returns ``{"png": bytes, "width": int, "height": int,
    "page_count": int, "page_number": int, "zoom": float}`` where width and
    height are rendered pixel dimensions.  Out-of-range page numbers raise
    :class:`ValueError`.
    """
    source_path = os.path.abspath(os.fspath(path))
    if not os.path.isfile(source_path):
        raise FileNotFoundError(source_path)
    try:
        number = int(page_number)
    except (TypeError, ValueError) as exc:
        raise ValueError("page_number must be an integer") from exc
    if isinstance(page_number, bool) or number != page_number:
        raise ValueError("page_number must be an integer")
    try:
        zoom_value = float(zoom)
    except (TypeError, ValueError) as exc:
        raise ValueError("zoom must be a positive number") from exc
    if zoom_value <= 0:
        raise ValueError("zoom must be a positive number")

    fmt = document_format(source_path)
    if fmt != "pdf":
        return _render_non_pdf_page(source_path, number, zoom_value)

    pymupdf = _pymupdf()
    document = pymupdf.open(source_path)
    try:
        total = len(document)
        if number < 1 or number > total:
            raise ValueError(
                f"page_number {number} out of range (1..{total})")
        page = document[number - 1]
        pixmap = page.get_pixmap(
            matrix=pymupdf.Matrix(zoom_value, zoom_value), alpha=False)
        png = pixmap.tobytes("png")
        return {
            "png": png,
            "width": pixmap.width,
            "height": pixmap.height,
            "page_count": total,
            "page_number": number,
            "zoom": zoom_value,
        }
    finally:
        document.close()


# ---------------------------------------------------------------------------
# Extraction cache
# ---------------------------------------------------------------------------

class ExtractionCache:
    """Per-SHA-256 JSON cache of :func:`extract_document` results.

    Files live at ``<cache_dir>/<sha256>.json``.  Writes are atomic; a
    corrupt or unreadable cache entry is ignored by :meth:`get` and replaced
    on the next :meth:`put`.
    """

    def __init__(self, cache_dir):
        self.cache_dir = os.path.abspath(os.fspath(cache_dir))
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
        except OSError:
            pass

    def _path(self, sha256: str) -> str:
        safe = re.sub(r"[^0-9a-fA-F]", "", str(sha256 or "")).lower()
        return os.path.join(self.cache_dir, f"{safe}.json")

    def get(self, sha256: str):
        """Return cached extraction data or ``None`` when absent/corrupt."""
        if not sha256:
            return None
        path = self._path(sha256)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict) or "pages" not in data:
            return None
        return data

    def put(self, sha256: str, data: dict):
        """Persist extraction *data* for *sha256* atomically."""
        if not sha256 or not isinstance(data, dict):
            return None
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
        except OSError:
            return None
        target = self._path(sha256)
        temp = f"{target}.tmp-{os.getpid()}"
        try:
            with open(temp, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False)
            os.replace(temp, target)
        except OSError:
            try:
                if os.path.exists(temp):
                    os.remove(temp)
            except OSError:
                pass
            return None
        return target


def extract_cached(path, cache=None, *, ocr_page=None) -> dict:
    """Extract *path* using *cache* (an :class:`ExtractionCache`) when given."""
    if cache is None:
        return extract_document(path, ocr_page=ocr_page)
    sha = file_sha256(path)
    cached = cache.get(sha)
    if cached is not None:
        return cached
    data = extract_document(path, ocr_page=ocr_page)
    cache.put(sha, data)
    return data


# ---------------------------------------------------------------------------
# In-document hit finding
# ---------------------------------------------------------------------------

def _snippet(text: str, start: int, end: int, width: int = 70) -> str:
    clean = " ".join((text or "").split())
    if not clean:
        return ""
    # Map the original offsets roughly after whitespace normalisation: fall
    # back to the surrounding raw text, which is clearer than mis-mapping.
    raw = (text or "").replace("\n", " ")
    left = max(0, start - width)
    right = min(len(raw), end + width)
    prefix = "..." if left > 0 else ""
    suffix = "..." if right < len(raw) else ""
    return (prefix + raw[left:right].strip() + suffix).strip()


def _find_matches(text: str, query: str):
    """Yield ``(start, end)`` spans for *query* in *text* (phrase or AND)."""
    tokens = [token for token in query.split() if token]
    if not tokens or not text:
        return []
    pattern = r"\s+".join(re.escape(token) for token in tokens)
    spans = [
        (match.start(), match.end())
        for match in re.finditer(pattern, text, flags=re.IGNORECASE)
    ]
    if spans or len(tokens) < 2:
        return spans
    # Fallback for multi-word queries whose words are not adjacent: require
    # every token to occur in the paragraph and anchor from first to last.
    positions = []
    lowered = text.lower()
    for token in tokens:
        pos = lowered.find(token.lower())
        if pos < 0:
            return []
        positions.append((pos, pos + len(token)))
    return [(min(p[0] for p in positions), max(p[1] for p in positions))]


def _line_bbox_for_span(paragraph: dict, start: int, end: int):
    lines = paragraph.get("lines") or []
    if not lines:
        return None
    offset = 0
    for line in lines:
        line_text = line.get("text") or ""
        line_start = offset
        line_end = offset + len(line_text)
        if line_start <= start and end <= line_end:
            bbox = line.get("bbox")
            if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
                return _round_box(bbox)
        offset = line_end + 1  # paragraph text joins lines with "\n"
    return None


def find_hits(extracted: dict, query: str) -> list[dict]:
    """Search one extracted document in memory (case-insensitive).

    Supports multi-word queries (whitespace-flexible phrase match, or all
    words present in the same paragraph).  Each hit returns page number,
    paragraph index, snippet, highlight bbox (line bbox when the match sits
    inside one line, else paragraph bbox) and character offsets relative to
    the paragraph text.
    """
    if not isinstance(extracted, dict):
        return []
    query = (query or "").strip()
    if not query:
        return []
    hits = []
    for page in extracted.get("pages") or []:
        page_number = page.get("page_number")
        for position, paragraph in enumerate(page.get("paragraphs") or []):
            text = paragraph.get("text") or ""
            if not text:
                continue
            paragraph_index = paragraph.get("index", position)
            spans = _find_matches(text, query)
            for start, end in spans:
                bbox = (_line_bbox_for_span(paragraph, start, end)
                        or paragraph.get("bbox"))
                if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
                    bbox = _round_box(bbox)
                hits.append({
                    "page": page_number,
                    "paragraph": paragraph_index,
                    "snippet": _snippet(text, start, end),
                    "bbox": bbox,
                    "char_start": start,
                    "char_end": end,
                })
    return hits


# ---------------------------------------------------------------------------
# SQLite FTS5 search index
# ---------------------------------------------------------------------------

class DocumentSearchIndex:
    """Matter-scoped FTS5 index over extracted document paragraphs.

    Tables: ``doc_index_chunks`` (anchor + metadata rows) and
    ``doc_index_fts`` (FTS5 text index).  The database is opened in WAL mode;
    SQLite connection is not shared across threads.
    """

    def __init__(self, db_path):
        self.db_path = os.path.abspath(os.fspath(db_path))
        parent = os.path.dirname(self.db_path)
        if parent:
            try:
                os.makedirs(parent, exist_ok=True)
            except OSError:
                pass
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.DatabaseError:
            pass
        self._create_schema()

    def _create_schema(self):
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS doc_index_chunks (
                    chunk_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    case_uid TEXT NOT NULL,
                    page INTEGER NOT NULL,
                    paragraph INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    bbox_json TEXT,
                    source TEXT NOT NULL,
                    ocr_confidence REAL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_doc_index_chunks_doc "
                "ON doc_index_chunks(doc_id)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_doc_index_chunks_case "
                "ON doc_index_chunks(case_uid)"
            )
            self._conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS doc_index_fts USING fts5(
                    chunk_id UNINDEXED,
                    doc_id UNINDEXED,
                    case_uid UNINDEXED,
                    page UNINDEXED,
                    paragraph UNINDEXED,
                    text
                )
                """
            )

    def index_document(self, doc_id, case_uid, path_or_extracted,
                       cache=None, *, ocr_page=None) -> dict:
        """Extract (if needed) and index one document's paragraphs.

        ``path_or_extracted`` is either a filesystem path or an already
        extracted dict.  Any previous rows for ``doc_id`` are deleted first,
        so re-indexing is idempotent.  Chunk ids are stable:
        ``f"{doc_id}:p{page}:para{paragraph_index}"``.
        """
        doc_id = str(doc_id)
        case_uid = str(case_uid)
        if isinstance(path_or_extracted, dict):
            extracted = path_or_extracted
        else:
            extracted = extract_cached(
                path_or_extracted, cache=cache, ocr_page=ocr_page)

        rows = []
        pages = extracted.get("pages") or []
        for page_position, page in enumerate(pages, start=1):
            page_number = int(page.get("page_number") or page_position)
            source = page.get("source") or "none"
            confidence = page.get("ocr_confidence")
            if confidence is not None:
                try:
                    confidence = float(confidence)
                except (TypeError, ValueError):
                    confidence = None
            for paragraph_position, paragraph in enumerate(
                    page.get("paragraphs") or []):
                text = (paragraph.get("text") or "").strip()
                if not text:
                    continue
                paragraph_index = paragraph.get("index", paragraph_position)
                try:
                    paragraph_index = int(paragraph_index)
                except (TypeError, ValueError):
                    paragraph_index = paragraph_position
                chunk_id = f"{doc_id}:p{page_number}:para{paragraph_index}"
                bbox = paragraph.get("bbox")
                bbox_json = None
                if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
                    bbox_json = json.dumps(_round_box(bbox))
                rows.append((
                    chunk_id, doc_id, case_uid, page_number,
                    paragraph_index, text, bbox_json, source, confidence,
                ))

        with self._conn:
            self._conn.execute(
                "DELETE FROM doc_index_fts WHERE doc_id = ?", (doc_id,))
            self._conn.execute(
                "DELETE FROM doc_index_chunks WHERE doc_id = ?", (doc_id,))
            for row in rows:
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO doc_index_chunks (
                        chunk_id, doc_id, case_uid, page, paragraph,
                        text, bbox_json, source, ocr_confidence
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    row,
                )
                chunk_id, doc_id_v, case_uid_v, page_v, paragraph_v, text_v = row[:6]
                self._conn.execute(
                    """
                    INSERT INTO doc_index_fts (
                        chunk_id, doc_id, case_uid, page, paragraph, text
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (chunk_id, doc_id_v, case_uid_v, page_v, paragraph_v,
                     text_v),
                )

        return {
            "doc_id": doc_id,
            "case_uid": case_uid,
            "chunks": len(rows),
            "pages": len(pages),
            "sha256": extracted.get("sha256", ""),
            "path": extracted.get("path", ""),
        }

    @staticmethod
    def _fts_query(query: str):
        tokens = [token for token in (query or "").split() if token]
        if not tokens:
            return ""
        # Quote every token so punctuation (143(3), 01-Oct-2026) is treated
        # as literal token text by the FTS5 query parser.
        return " ".join(
            '"' + token.replace('"', '""') + '"' for token in tokens)

    @staticmethod
    def _decode_row(row) -> dict:
        bbox = None
        raw_bbox = row["bbox_json"]
        if raw_bbox:
            try:
                value = json.loads(raw_bbox)
                if isinstance(value, list) and len(value) == 4:
                    bbox = _round_box(value)
            except (TypeError, ValueError):
                bbox = None
        return {
            "chunk_id": row["chunk_id"],
            "doc_id": row["doc_id"],
            "case_uid": row["case_uid"],
            "page": row["page"],
            "paragraph": row["paragraph"],
            "text": row["text"],
            "bbox": bbox,
            "source": row["source"],
            "ocr_confidence": row["ocr_confidence"],
        }

    def search(self, query, case_uid=None, limit=20) -> list[dict]:
        """Search indexed paragraphs, optionally scoped to one matter.

        When ``case_uid`` is provided the SQL filters on it, so hits from any
        other matter are never returned.  An empty query returns ``[]``.
        """
        match_expr = self._fts_query(query)
        if not match_expr:
            return []
        try:
            limit_value = int(limit)
        except (TypeError, ValueError):
            limit_value = 20
        if limit_value <= 0:
            return []

        sql = [
            "SELECT c.chunk_id, c.doc_id, c.case_uid, c.page, c.paragraph,",
            "       c.text, c.bbox_json, c.source, c.ocr_confidence,",
            "       bm25(doc_index_fts) AS rank",
            "FROM doc_index_fts",
            "JOIN doc_index_chunks AS c ON c.chunk_id = doc_index_fts.chunk_id",
            "WHERE doc_index_fts MATCH ?",
        ]
        params: list = [match_expr]
        if case_uid is not None:
            sql.append("AND c.case_uid = ?")
            params.append(str(case_uid))
        sql.append(
            "ORDER BY rank ASC, c.doc_id ASC, c.page ASC, c.paragraph ASC "
            "LIMIT ?"
        )
        params.append(limit_value)

        try:
            rows = self._conn.execute("\n".join(sql), params).fetchall()
        except sqlite3.OperationalError:
            return []

        hits = []
        for row in rows:
            item = self._decode_row(row)
            item["snippet"] = _snippet(
                item["text"], 0, 0)
            # Build a snippet around the first query token.
            for token in (query or "").split():
                pos = item["text"].lower().find(token.lower())
                if pos >= 0:
                    item["snippet"] = _snippet(
                        item["text"], pos, pos + len(token))
                    break
            rank = row["rank"]
            item["rank"] = float(rank) if rank is not None else 0.0
            hits.append(item)
        return hits

    def document_chunks(self, doc_id) -> list[dict]:
        """Return all chunks of one document ordered by page/paragraph."""
        rows = self._conn.execute(
            """
            SELECT chunk_id, doc_id, case_uid, page, paragraph, text,
                   bbox_json, source, ocr_confidence
            FROM doc_index_chunks
            WHERE doc_id = ?
            ORDER BY page ASC, paragraph ASC
            """,
            (str(doc_id),),
        ).fetchall()
        return [self._decode_row(row) for row in rows]

    def remove_document(self, doc_id) -> int:
        """Delete all indexed rows for *doc_id*; returns removed chunk count."""
        doc_id = str(doc_id)
        row = self._conn.execute(
            "SELECT COUNT(*) AS n FROM doc_index_chunks WHERE doc_id = ?",
            (doc_id,),
        ).fetchone()
        count = int(row["n"]) if row is not None else 0
        with self._conn:
            self._conn.execute(
                "DELETE FROM doc_index_fts WHERE doc_id = ?", (doc_id,))
            self._conn.execute(
                "DELETE FROM doc_index_chunks WHERE doc_id = ?", (doc_id,))
        return count

    def list_documents(self, case_uid=None) -> list[dict]:
        """List distinct indexed documents (optionally scoped to a matter)."""
        sql = (
            "SELECT DISTINCT doc_id, case_uid FROM doc_index_chunks "
        )
        params = []
        if case_uid is not None:
            sql += "WHERE case_uid = ? "
            params.append(str(case_uid))
        sql += "ORDER BY case_uid ASC, doc_id ASC"
        rows = self._conn.execute(sql, params).fetchall()
        return [{"doc_id": row["doc_id"], "case_uid": row["case_uid"]}
                for row in rows]

    def close(self):
        """Close the SQLite connection (safe to call more than once)."""
        if getattr(self, "_conn", None) is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False
