"""Case-bundle spike: merge PDFs, bookmarks/pagination and Bates marks.

Phase 0 proves the mechanics only:

* merge draft + annexure PDFs in registry order with ``pikepdf``,
* add PDF outline bookmarks pointing at the right merged pages,
* overlay continuous page numbers and optional Bates numbers (prefix, start,
  zero padding, corner position) using PyMuPDF text insertion,
* record an export manifest with checksums and page ranges.

The full bundle builder (volumes, tabs, separator sheets, late inserts,
e-filing presets) arrives in Phase 6.
"""

from __future__ import annotations

import os

from core.drafting.export.manifest import (
    build_export_manifest,
    sha256_file,
    write_manifest,
)


def _pikepdf():
    try:
        import pikepdf
    except ImportError as exc:  # pragma: no cover - optional runtime guard
        raise RuntimeError(
            "pikepdf is required for PDF bundle merging; install requirements.txt") from exc
    return pikepdf


def _fitz():
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf  # type: ignore
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "PyMuPDF is required for bundle stamps; install requirements.txt") from exc
    return pymupdf


def _page_count(path: str) -> int:
    fitz = _fitz()
    with fitz.open(path) as doc:
        return int(doc.page_count)


def merge_pdfs(inputs, output_path: str | os.PathLike, *,
               bookmarks=None, bates=None, page_numbering=True,
               manifest_path: str | None = None,
               manifest_name: str = "bundle") -> dict:
    """Merge PDFs and return bundle metadata.

    ``inputs`` entries are paths or dicts ``{path, label}``. ``bookmarks`` is a
    list of ``{title, page}`` where ``page`` is 1-based in the merged output.
    ``bates`` may be ``{prefix, start, padding, position}`` with position one
    of ``bottom-right``, ``bottom-left``, ``top-right``, ``top-left``.
    """
    pikepdf = _pikepdf()
    fitz = _fitz()
    entries = []
    for item in inputs or []:
        if isinstance(item, str):
            item = {"path": item}
        path = os.fspath(item["path"])
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        entries.append({"path": path,
                        "label": item.get("label") or os.path.basename(path),
                        "kind": item.get("kind", "pdf")})
    if not entries:
        raise ValueError("No input PDFs to merge")
    output_path = os.fspath(output_path)
    os.makedirs(os.path.dirname(os.path.abspath(output_path)) or ".", exist_ok=True)

    out_pdf = pikepdf.Pdf.new()
    page_ranges = []
    next_page = 1
    try:
        for entry in entries:
            with pikepdf.Pdf.open(entry["path"]) as src:
                count = len(src.pages)
                for page in src.pages:
                    out_pdf.pages.append(page)
                page_ranges.append({"label": entry["label"],
                                    "pages": count,
                                    "page_start": next_page,
                                    "page_end": next_page + count - 1})
                next_page += count
        total_pages = next_page - 1

        if bookmarks:
            outline_items = []
            for mark in bookmarks:
                title = str(mark.get("title", ""))
                try:
                    page_idx = int(mark.get("page", 1)) - 1
                except (TypeError, ValueError):
                    page_idx = 0
                page_idx = max(0, min(page_idx, total_pages - 1))
                outline_items.append((title, page_idx))
            with out_pdf.open_outline() as outline:
                for title, page_idx in outline_items:
                    outline.root.append(
                        pikepdf.OutlineItem(title, page_idx))
        out_pdf.save(output_path)
    finally:
        out_pdf.close()

    stamps = []
    if page_numbering or bates:
        bates_cfg = dict(bates or {})
        bates_enabled = bool(bates)
        prefix = str(bates_cfg.get("prefix", ""))
        start = int(bates_cfg.get("start", 1))
        padding = int(bates_cfg.get("padding", 4))
        position = str(bates_cfg.get("position", "bottom-right"))
        with fitz.open(output_path) as pdf:
            for index in range(pdf.page_count):
                page = pdf[index]
                rect = page.rect
                margin = 24
                if page_numbering:
                    text = f"Page {index + 1} of {pdf.page_count}"
                    _insert_stamp(page, text, rect, "bottom-center", margin)
                if bates_enabled:
                    value = f"{prefix}{start + index:0{padding}d}"
                    _insert_stamp(page, value, rect, position, margin)
                    stamps.append(value)
            pdf.saveIncr()
        # PyMuPDF saveIncr modifies in place; checksum changes after stamps.
    result = {
        "path": output_path,
        "page_count": total_pages,
        "bytes": os.path.getsize(output_path),
        "sha256": sha256_file(output_path),
        "page_ranges": page_ranges,
        "toc": [{"title": str(m.get("title", "")),
                 "page": max(1, min(int(m.get("page", 1)), total_pages))}
                for m in (bookmarks or [])],
        "bates_stamps": stamps,
    }

    if manifest_path:
        manifest_entries = []
        # The merged output is the first entry; inputs are not copied next to
        # the manifest, so only record the merged file unless the caller passes
        # per-file entries later.
        manifest_entries.append({
            "path": output_path,
            "label": os.path.basename(output_path),
            "kind": "bundle",
            "pages": total_pages,
            "page_start": 1,
            "page_end": total_pages,
        })
        manifest = build_export_manifest(manifest_entries, name=manifest_name)
        write_manifest(manifest_path, manifest)
        result["manifest_path"] = manifest_path
    return result


def _insert_stamp(page, text: str, rect, position: str, margin: float = 24):
    """Draw ``text`` near a page corner/edge using a built-in PDF font."""
    fontsize = 9
    width = max(1.0, len(text) * fontsize * 0.5)
    if position == "top-left":
        point = (rect.x0 + margin, rect.y0 + margin + fontsize)
    elif position == "top-right":
        point = (rect.x1 - margin - width, rect.y0 + margin + fontsize)
    elif position in ("bottom-left",):
        point = (rect.x0 + margin, rect.y1 - margin)
    elif position in ("bottom-center",):
        point = ((rect.x0 + rect.x1) / 2 - width / 2, rect.y1 - margin)
    else:  # bottom-right default
        point = (rect.x1 - margin - width, rect.y1 - margin)
    page.insert_text(point, text, fontname="helv", fontsize=fontsize,
                     color=(0, 0, 0))
