"""Case bundle builder and advanced export for Phase 6.

Compiles the draft PDF, annexures (in registry/override order) with separator
sheets, front-matter index (with real global page ranges), draft TOC (global
page numbers), table of authorities, chronology and compilation certificate
into one or more volumes with bookmarks, continuous pagination and optional
Bates numbering. Includes e-filing presets, plan validation, versioned output
names and a checksum manifest.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from core.drafting.document import Block, DraftDocument, Section
from core.drafting.export.manifest import (
    build_export_manifest,
    sha256_file,
    write_manifest,
)
from core.drafting.export.pdf import PageOptions, render_draft_pdf


@dataclass
class EFilingPreset:
    id: str
    name: str
    max_size_mb: float = 100.0
    naming_pattern: str = "{title}_v{version}"
    bookmarks: bool = True
    searchable: bool = True
    metadata: dict[str, str] = field(default_factory=dict)


EFILING_PRESETS: dict[str, EFilingPreset] = {
    "default": EFilingPreset(
        "default", "Default bundle", max_size_mb=100.0,
        naming_pattern="{title}_v{version}",
        metadata={"creator": "AayDocCapio Drafting"}),
    "itat": EFilingPreset(
        "itat", "ITAT e-filing", max_size_mb=100.0,
        naming_pattern="{case_number}_ITA_v{version}",
        metadata={"forum": "ITAT"}),
    "gst": EFilingPreset(
        "gst", "GST / GSTAT e-filing", max_size_mb=50.0,
        naming_pattern="{case_number}_GST_Appeal_v{version}",
        metadata={"forum": "GST"}),
    "gstat": EFilingPreset(
        "gstat", "GSTAT e-filing", max_size_mb=50.0,
        naming_pattern="{case_number}_GSTAT_Appeal_v{version}",
        metadata={"forum": "GSTAT"}),
    "high_court": EFilingPreset(
        "high_court", "High Court e-filing", max_size_mb=50.0,
        naming_pattern="{case_number}_HighCourt_v{version}",
        metadata={"forum": "High Court"}),
}

_PDF_FORMATS = ("pdf",)
_IMAGE_FORMATS = ("image",)
_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp")


@dataclass
class BundleOptions:
    title: str = ""
    preset: str = "default"
    volume_max_pages: int | None = None
    include_index: bool = True
    include_toc: bool = True
    include_toa: bool = True
    include_chronology: bool = True
    include_certificate: bool = True
    separator_sheets: bool = True
    bookmarks: bool = True
    page_numbering: bool = True
    bates: dict | None = None
    chronology: list | None = None
    annexure_order: list[str] | None = None
    allow_unresolved: bool = False
    version: int = 1
    max_size_mb: float | None = None
    place: str = ""
    filing_date: str = ""
    advocate_name: str = ""
    certificate_text: str = ""
    include_toc_numbers: bool = True


def coerce_options(options: BundleOptions | Mapping[str, Any] | None) -> BundleOptions:
    if isinstance(options, BundleOptions):
        return options
    if isinstance(options, Mapping):
        known = {k: v for k, v in options.items()
                 if k in BundleOptions.__dataclass_fields__}
        return BundleOptions(**known)
    return BundleOptions()


def get_preset(preset_id: str | None) -> EFilingPreset:
    return EFILING_PRESETS.get(str(preset_id or "default"),
                               EFILING_PRESETS["default"])


def suggest_bundle_filename(options: BundleOptions | Mapping[str, Any] | None,
                            doc: DraftDocument | None = None) -> str:
    opts = coerce_options(options)
    preset = get_preset(opts.preset)
    values = _case_values(doc)
    title = (opts.title or values.get("case_title") or values.get("client_name")
             or "bundle")
    mapping = {
        "title": title,
        "case_number": values.get("case_number") or "case",
        "client_name": values.get("client_name") or "client",
        "assessment_year": values.get("assessment_year") or "",
        "version": str(int(opts.version or 1)),
        "preset": preset.id,
    }
    try:
        name = preset.naming_pattern.format(**mapping)
    except Exception:
        name = f"{title}_v{opts.version}"
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-") or "bundle"
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    return name


def _case_values(doc: DraftDocument | None) -> dict[str, str]:
    meta = getattr(doc, "meta", {}) or {}
    details = (meta.get("case_details") or {}).get("values") or {}
    values = {str(k): ("" if v is None else str(v)) for k, v in details.items()}
    values.setdefault("case_title", meta.get("template_name") or
                      (doc.title if doc is not None else "") or "bundle")
    values.setdefault("case_number", values.get("case_number") or
                      values.get("client_name") or "case")
    return values


def _resolve_annexure_docs(doc: DraftDocument, documents: Iterable[Any],
                           options: BundleOptions):
    from core.drafting import numbering
    dmap = {}
    for d in documents or []:
        if isinstance(d, Mapping):
            did = d.get("id") or d.get("doc_id")
            if did:
                dmap[str(did)] = d
    annexures = numbering.list_annexures(doc)
    order = options.annexure_order
    if order:
        by_id = {a["id"]: a for a in annexures}
        ordered = [by_id[aid] for aid in order if aid in by_id]
        ordered.extend(a for a in annexures if a not in ordered)
        annexures = ordered
    out = []
    for item in annexures:
        source_id = str(item.get("source_document_id") or "")
        doc_item = dmap.get(source_id)
        out.append({"annexure": item, "source_document": doc_item})
    return out


def _format_supported(doc_item: Mapping[str, Any] | None, path: str = "") -> bool:
    if not doc_item:
        return False
    fmt = str(doc_item.get("format") or "").lower()
    ext = os.path.splitext(path or str(doc_item.get("path") or ""))[1].lower()
    return fmt in _PDF_FORMATS or fmt in _IMAGE_FORMATS or ext == ".pdf" \
        or ext in _IMAGE_EXTS


def validate_bundle_plan(doc: DraftDocument, documents: Iterable[Any],
                         options: BundleOptions | Mapping[str, Any] | None = None,
                         source_documents: Iterable[Any] | None = None) -> dict:
    opts = coerce_options(options)
    errors: list[str] = []
    warnings: list[str] = []
    resolved = _resolve_annexure_docs(doc, documents, opts)
    for entry in resolved:
        annex = entry["annexure"]
        src = entry["source_document"]
        label = annex.get("label") or "Annexure"
        name = annex.get("title") or ""
        if not annex.get("source_document_id"):
            errors.append(f"{label} ({name}) has no source document linked")
            continue
        if src is None:
            errors.append(f"{label} ({name}) source document is not in this case's documents")
            continue
        if src.get("exists") is False or src.get("status") == "missing":
            errors.append(f"{label} ({name}) source document file is missing")
            continue
        path = str(src.get("path") or "")
        if not path or not os.path.isfile(path):
            errors.append(f"{label} ({name}) source document file not found: {path or 'no path'}")
            continue
        if not _format_supported(src, path):
            errors.append(f"{label} ({name}) uses an unsupported file type")
    try:
        from core.drafting import numbering, templates
        draft_report = templates.validate_draft(doc)
        if not draft_report.get("ok"):
            messages = []
            for item in draft_report.get("missing_fields") or []:
                messages.append(f"Missing required field: {item.get('label')}")
            for token in draft_report.get("unresolved_fields") or []:
                messages.append(f"Unresolved merge field: {token}")
            for sec in draft_report.get("missing_sections") or []:
                messages.append(f"Required section needs content: {sec.get('title')}")
            target = warnings if opts.allow_unresolved else errors
            target.extend(messages)
        refs = numbering.validate_references(doc)
        if refs.get("unresolved"):
            messages = [f"Unresolved reference: {r.get('token')}"
                        for r in refs["unresolved"]]
            target = warnings if opts.allow_unresolved else errors
            target.extend(messages)
        regs = numbering.validate_registries(doc, source_documents=documents)
        for item in regs.get("annexures", {}).get("duplicate", []):
            warnings.append(f"Duplicate annexure entry: {item.get('label')} "
                            f"{item.get('title', '')}".strip())
        for item in regs.get("annexures", {}).get("unused", []):
            warnings.append(f"Annexure not cross-referenced: {item.get('label')} "
                            f"{item.get('title', '')}".strip())
    except Exception as exc:
        warnings.append(f"Validation helper issue: {exc}")
    preset = get_preset(opts.preset)
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "annexures": [
            {"id": e["annexure"]["id"],
             "label": e["annexure"].get("label", ""),
             "title": e["annexure"].get("title", ""),
             "source_document_id": e["annexure"].get("source_document_id", "")}
            for e in resolved
        ],
        "preset": preset.id,
        "max_size_mb": opts.max_size_mb if opts.max_size_mb is not None else preset.max_size_mb,
    }


# ---------------------------------------------------------------------------
# Internal page/PDF helpers
# ---------------------------------------------------------------------------

def _page_count(path: str) -> int:
    import pymupdf
    with pymupdf.open(path) as pdf:
        return int(pdf.page_count)


def _image_to_pdf(image_path: str, out_path: str) -> None:
    from PIL import Image
    image = Image.open(image_path)
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGB")
    image.save(out_path, "PDF")
    image.close()


def _render_blocks_pdf(blocks: list[dict], path: str, *,
                       title: str = "", page_numbers: bool = False) -> int:
    result = render_draft_pdf(
        {"blocks": blocks}, path,
        options=PageOptions(title=title, include_toc=False,
                            page_numbers=page_numbers, margins_cm=(2.54, 2.54, 2.54, 2.54)))
    return int(result["page_count"])


def _msg_doc(title: str, rows: list[list[str]]) -> list[dict]:
    blocks = [{"type": "heading", "level": 1, "text": title}]
    if rows:
        blocks.append({"type": "table", "rows": rows})
    return blocks


def _draft_toc_entries(doc: DraftDocument) -> list[dict]:
    try:
        from core.drafting import numbering
        from core.drafting.templates import visible_document
        visible = visible_document(doc)
        return numbering.build_toc(visible)
    except Exception:
        return []


def _draft_chronology_events(doc: DraftDocument) -> list[dict]:
    events = []
    for section in doc.sections:
        key = (section.meta or {}).get("section_key")
        title = (section.title or "").lower()
        if key != "timeline" and "timeline" not in title and "chronology" not in title:
            continue
        for block in section.blocks:
            if block.kind == "table":
                for row in block.rows or []:
                    if not row or str(row[0]).strip().lower() == "date":
                        continue
                    events.append({
                        "date": row[0] if len(row) > 0 else "",
                        "description": row[1] if len(row) > 1 else "",
                        "source": row[2] if len(row) > 2 else "",
                    })
    return events


def _global_toc_for_draft(toc_entries: list[dict], draft_path: str,
                          draft_global_start: int) -> list[dict]:
    """Find the first page of each heading in the rendered draft PDF."""
    import pymupdf
    page_texts = []
    with pymupdf.open(draft_path) as pdf:
        for page in pdf:
            page_texts.append(re.sub(r"\s+", " ", page.get_text()).lower())
    out = []
    for entry in toc_entries:
        title = str(entry.get("title") or "").strip()
        needle = re.sub(r"\s+", " ", title).lower()
        local_page = 1
        if needle:
            for idx, text in enumerate(page_texts):
                if needle in text:
                    local_page = idx + 1
                    break
        out.append({
            "title": title,
            "level": int(entry.get("level") or 1),
            "page": draft_global_start + local_page - 1,
        })
    return out


def _insert_stamp(page, text: str, rect, position: str, margin: float = 22):
    fontsize = 9
    width = max(1.0, len(text) * fontsize * 0.5)
    if position == "top-left":
        point = (rect.x0 + margin, rect.y0 + margin + fontsize)
    elif position == "top-right":
        point = (rect.x1 - margin - width, rect.y0 + margin + fontsize)
    elif position == "bottom-left":
        point = (rect.x0 + margin, rect.y1 - margin)
    elif position == "bottom-center":
        point = ((rect.x0 + rect.x1) / 2 - width / 2, rect.y1 - margin)
    else:
        point = (rect.x1 - margin - width, rect.y1 - margin)
    page.insert_text(point, text, fontname="helv", fontsize=fontsize,
                     color=(0, 0, 0))


def _choose_output_base(output_path: str | None, options: BundleOptions,
                        doc: DraftDocument, volume_count: int):
    """Return (base_stem_with_directory, version_used, files_for_version_fn)."""
    version = max(1, int(options.version or 1))
    if output_path is None:
        directory = os.getcwd()
        stem = os.path.splitext(suggest_bundle_filename(options, doc))[0]
    else:
        path = os.fspath(output_path)
        if path.endswith(os.sep) or os.path.isdir(path):
            directory = path.rstrip(os.sep) or os.sep
            stem = os.path.splitext(suggest_bundle_filename(options, doc))[0]
        else:
            directory = os.path.dirname(os.path.abspath(path)) or "."
            filename = os.path.basename(path)
            stem = os.path.splitext(filename)[0] or "bundle"
    os.makedirs(directory, exist_ok=True)

    def files_for(st: str):
        if volume_count <= 1:
            return [os.path.join(directory, f"{st}.pdf")]
        return [os.path.join(directory, f"{st}-vol{i}.pdf")
                for i in range(1, volume_count + 1)]

    base_stem = stem
    for candidate_version in range(version, version + 1000):
        candidate_stem = (base_stem if candidate_version == version
                          else f"{base_stem}-v{candidate_version}")
        if not any(os.path.exists(p) for p in files_for(candidate_stem)):
            return directory, candidate_stem, candidate_version, files_for
    return directory, f"{base_stem}-v{version + 1000}", version + 1000, files_for


# ---------------------------------------------------------------------------
# Bundle builder
# ---------------------------------------------------------------------------

def build_bundle(doc: DraftDocument, documents: Iterable[Any],
                 output_path: str | None = None,
                 options: BundleOptions | Mapping[str, Any] | None = None, *,
                 source_documents: Iterable[Any] | None = None) -> dict:
    """Build the case bundle and return metadata (volumes, manifest, bookmarks)."""
    if doc is None:
        raise ValueError("A draft document is required")
    opts = coerce_options(options)
    preset = get_preset(opts.preset)
    options = opts
    documents = list(documents or [])
    if options.bookmarks is False and preset.bookmarks is False:
        pass
    plan = validate_bundle_plan(doc, documents, options,
                                source_documents=source_documents)
    if not plan["ok"]:
        raise ValueError("Bundle validation failed: " + "; ".join(plan["errors"]))

    import pymupdf
    from core.drafting import numbering
    from core.drafting.templates import visible_document

    workdir = tempfile.mkdtemp(prefix="adc-bundle-")
    try:
        draft_doc = numbering.resolve_references(doc)
        if (draft_doc.meta or {}).get("number_paragraphs"):
            draft_doc = numbering.number_paragraphs_for_export(draft_doc)
        draft_doc = visible_document(draft_doc)
        draft_title = options.title or (doc.meta or {}).get("template_name") \
            or doc.title or "Draft"
        draft_pdf = os.path.join(workdir, "draft.pdf")
        draft_render = render_draft_pdf(
            draft_doc, draft_pdf,
            options=PageOptions(
                title=draft_title, include_toc=False,
                page_numbers=False,
                header_text="", footer_text=""))
        draft_pages = int(draft_render["page_count"])

        # Annexure PDFs (in plan/override order).
        resolved_annexures = _resolve_annexure_docs(doc, documents, options)
        annexure_components = []
        for idx, entry in enumerate(resolved_annexures, start=1):
            annex = entry["annexure"]
            src = entry["source_document"]
            src_path = str(src.get("path") or "")
            fmt = str(src.get("format") or "").lower()
            ext = os.path.splitext(src_path)[1].lower()
            pdf_path = src_path
            if fmt in _IMAGE_FORMATS or ext in _IMAGE_EXTS:
                pdf_path = os.path.join(workdir, f"annexure-{idx}.pdf")
                _image_to_pdf(src_path, pdf_path)
            pages = _page_count(pdf_path)
            label = annex.get("label") or f"A-{idx}"
            title = annex.get("title") or os.path.basename(src_path)
            start_component_idx = len(annexure_components)
            if options.separator_sheets:
                sep_path = os.path.join(workdir, f"separator-{idx}.pdf")
                sep_blocks = [
                    {"type": "heading", "level": 1, "text": f"ANNEXURE {label}"},
                    {"type": "paragraph", "text": title},
                ]
                sep_pages = _render_blocks_pdf(sep_blocks, sep_path,
                                               title=f"Annexure {label}")
                annexure_components.append({
                    "kind": "separator", "title": f"Annexure {label} — {title}",
                    "path": sep_path, "pages": sep_pages,
                    "bookmark": f"Annexure {label} — {title}",
                    "annexure_id": annex["id"], "label": label,
                })
            annexure_components.append({
                "kind": "annexure", "title": f"Annexure {label} — {title}",
                "path": pdf_path, "pages": pages,
                "bookmark": None if options.separator_sheets
                else f"Annexure {label} — {title}",
                "annexure_id": annex["id"], "label": label,
            })

        # Draft chronology from options or draft timeline table.
        chronology_events = list(options.chronology or []) \
            if options.chronology is not None else _draft_chronology_events(doc)

        # Front-matter companions before index/toc (fixed once).
        toa_component = None
        if options.include_toa:
            toa = numbering.table_of_authorities(doc)
            if toa:
                try:
                    from core.drafting.citation_check import citation_report
                    status_by_cit = {
                        (it.get("citation") or "").strip().lower():
                            it.get("status") or "unverified"
                        for it in citation_report(doc).get("items") or []
                    }
                except Exception:
                    status_by_cit = {}
                rows = [["Citation", "Title / Forum", "Cited", "Status"]]
                for item in toa:
                    cit = item.get("citation") or ""
                    rows.append([
                        cit,
                        " — ".join(x for x in (item.get("title") or "",
                                               item.get("forum") or "") if x),
                        "Yes" if item.get("cited") else "No",
                        status_by_cit.get(cit.strip().lower(), "unverified"),
                    ])
                path = os.path.join(workdir, "toa.pdf")
                pages = _render_blocks_pdf(
                    _msg_doc("Table of Authorities", rows), path,
                    title="Table of Authorities")
                toa_component = {"kind": "toa", "title": "Table of Authorities",
                                 "path": path, "pages": pages,
                                 "bookmark": "Table of Authorities"}

        chronology_component = None
        if options.include_chronology and chronology_events:
            rows = [["Date", "Event", "Source"]]
            for ev in chronology_events:
                if isinstance(ev, Mapping):
                    rows.append([str(ev.get("date") or ""),
                                 str(ev.get("description") or ev.get("event") or ""),
                                 str(ev.get("source") or "")])
            path = os.path.join(workdir, "chronology.pdf")
            pages = _render_blocks_pdf(
                _msg_doc("Chronology of Events", rows), path,
                title="Chronology of Events")
            chronology_component = {
                "kind": "chronology", "title": "Chronology of Events",
                "path": path, "pages": pages,
                "bookmark": "Chronology of Events"}

        certificate_component = None
        if options.include_certificate:
            case_vals = _case_values(doc)
            cert_blocks = [
                {"type": "heading", "level": 1,
                 "text": "COMPILATION CERTIFICATE"},
                {"type": "paragraph", "text":
                    options.certificate_text or (
                        f"I/We hereby certify that the accompanying compilation "
                        f"in the matter of {case_vals.get('client_name') or 'the client'} "
                        f"({case_vals.get('case_title') or draft_title}) has been "
                        "checked and arranged in order for filing.")},
                {"type": "table", "rows": [
                    ["Particulars", "Details"],
                    ["Client", case_vals.get("client_name") or "—"],
                    ["Case / Appeal", case_vals.get("case_number") or "—"],
                    ["Assessment Year / Period", case_vals.get("assessment_year") or "—"],
                    ["Authority / Forum", case_vals.get("authority") or preset.metadata.get("forum") or "—"],
                    ["Advocate / CA", options.advocate_name or case_vals.get("advocate_name") or "—"],
                    ["Place", options.place or case_vals.get("place") or "—"],
                    ["Date", options.filing_date or "—"],
                ]},
            ]
            path = os.path.join(workdir, "certificate.pdf")
            pages = _render_blocks_pdf(cert_blocks, path,
                                       title="Compilation Certificate")
            certificate_component = {
                "kind": "certificate", "title": "Compilation Certificate",
                "path": path, "pages": pages,
                "bookmark": "Compilation Certificate"}

        draft_component = {
            "kind": "draft", "title": draft_title, "path": draft_pdf,
            "pages": draft_pages, "bookmark": draft_title}

        middle_components = []
        if toa_component:
            middle_components.append(toa_component)
        if chronology_component:
            middle_components.append(chronology_component)
        if certificate_component:
            middle_components.append(certificate_component)
        middle_components.append(draft_component)
        middle_components.extend(annexure_components)

        toc_entries = _draft_toc_entries(doc) if options.include_toc else []
        # Iteratively stabilise page counts for index and TOC front matter.
        index_pages = 1 if options.include_index else 0
        toc_pages = 1 if toc_entries else 0
        index_component = None
        toc_component = None
        for _ in range(4):
            toc_pages_new = toc_pages
            cursor = 1 + index_pages + toc_pages
            # Assign component global starts after index + toc.
            for comp in middle_components:
                comp["global_start"] = cursor
                comp["global_end"] = cursor + comp["pages"] - 1
                cursor += comp["pages"]
            # Build TOC content.
            if toc_entries:
                draft_comp = draft_component
                toc_global = _global_toc_for_draft(
                    toc_entries, draft_pdf, draft_comp["global_start"])
                toc_rows = [["Particulars", "Page"]]
                for entry in toc_global:
                    indent = "  " * max(0, entry["level"] - 1)
                    toc_rows.append([indent + entry["title"], str(entry["page"])])
                toc_path = os.path.join(workdir, "toc.pdf")
                new_toc_pages = _render_blocks_pdf(
                    _msg_doc("Table of Contents", toc_rows), toc_path,
                    title="Table of Contents")
                toc_pages_new = new_toc_pages if toc_entries else 0
                toc_component = {
                    "kind": "toc", "title": "Table of Contents",
                    "path": toc_path, "pages": toc_pages_new,
                    "bookmark": "Table of Contents"}
            # The index lists the TOC's real global page range, so place the
            # TOC after the (possibly multi-page) index before rendering it.
            if toc_component is not None:
                toc_component["global_start"] = 1 + index_pages
                toc_component["global_end"] = index_pages + toc_pages_new
            # Build index content with global page ranges.
            if options.include_index:
                rows = [["Particulars", "Pages"]]
                entries_for_index = []
                if toc_component:
                    entries_for_index.append(toc_component)
                entries_for_index.extend(middle_components)
                i = 0
                while i < len(entries_for_index):
                    comp = entries_for_index[i]
                    nxt = entries_for_index[i + 1] if i + 1 < len(entries_for_index) else None
                    if (comp["kind"] == "separator" and nxt is not None
                            and nxt["kind"] == "annexure"
                            and comp.get("annexure_id") == nxt.get("annexure_id")):
                        title = comp["title"]
                        start = comp.get("global_start", 1)
                        end = nxt.get("global_end", start)
                        i += 2
                    else:
                        if comp["kind"] == "draft":
                            title = f"Draft — {comp['title']}"
                        else:
                            title = comp["title"]
                        start = comp.get("global_start", 1)
                        end = comp.get("global_end", start)
                        i += 1
                    rows.append([title, f"{start}–{end}" if end != start else str(start)])
                index_path = os.path.join(workdir, "index.pdf")
                new_index_pages = _render_blocks_pdf(
                    _msg_doc("INDEX", rows), index_path, title="Index")
                index_component = {
                    "kind": "index", "title": "Index", "path": index_path,
                    "pages": new_index_pages, "bookmark": "Index"}
            else:
                new_index_pages = 0
                index_component = None
            if new_index_pages == index_pages and toc_pages_new == toc_pages:
                index_pages = new_index_pages
                toc_pages = toc_pages_new
                break
            index_pages = new_index_pages
            toc_pages = toc_pages_new

        components = []
        if index_component is not None:
            components.append(index_component)
        if toc_component is not None:
            components.append(toc_component)
        components.extend(middle_components)
        # Recompute final global starts (exact).
        start = 1
        bookmarks = []
        for comp in components:
            comp["global_start"] = start
            comp["global_end"] = start + comp["pages"] - 1
            start += comp["pages"]
            if comp.get("bookmark"):
                bookmarks.append({
                    "title": comp["bookmark"],
                    "page": comp["global_start"],
                    "kind": comp["kind"],
                })
        index_entries = []
        i = 0
        while i < len(components):
            comp = components[i]
            nxt = components[i + 1] if i + 1 < len(components) else None
            if (comp["kind"] == "separator" and nxt is not None
                    and nxt["kind"] == "annexure"
                    and comp.get("annexure_id") == nxt.get("annexure_id")):
                index_entries.append({
                    "title": comp["title"], "kind": "annexure",
                    "page_start": comp["global_start"],
                    "page_end": nxt["global_end"],
                })
                i += 2
                continue
            if comp["kind"] != "separator":
                index_entries.append({
                    "title": comp["title"], "kind": comp["kind"],
                    "page_start": comp["global_start"],
                    "page_end": comp["global_end"],
                })
            i += 1
        total_pages = start - 1

        # Build flat page plan: (component, page_index_in_component, global_page_1based)
        page_plan = []
        g = 1
        for comp in components:
            for local in range(comp["pages"]):
                page_plan.append((comp, local, g))
                g += 1
        volume_max = int(options.volume_max_pages or 0)
        if volume_max > 0:
            volumes = [page_plan[i:i + volume_max]
                       for i in range(0, len(page_plan), volume_max)]
        else:
            volumes = [page_plan]

        directory, stem, used_version, files_for = _choose_output_base(
            output_path, options, doc, len(volumes))
        volume_paths = files_for(stem)
        bookmarks_by_volume = [dict() for _ in volumes]
        for bm in bookmarks:
            gpage = bm["page"]
            for vidx, chunk in enumerate(volumes):
                if not chunk:
                    continue
                first = chunk[0][2]
                last = chunk[-1][2]
                if first <= gpage <= last:
                    local_index = gpage - first
                    # Point to the start of the component bookmarked (if a
                    # component continues from previous page, local_index is
                    # accurate because global page == bookmark page).
                    bookmarks_by_volume[vidx][local_index] = bm["title"]
                    break

        bates_cfg = dict(options.bates or {})
        bates_enabled = bool(options.bates)
        prefix = str(bates_cfg.get("prefix", ""))
        bates_start = int(bates_cfg.get("start", 1))
        bates_padding = int(bates_cfg.get("padding", 4))
        bates_position = str(bates_cfg.get("position", "bottom-right"))
        bates_stamps = []
        journal = []

        # Merge each volume with pikepdf, add bookmarks, stamp pages.
        for vidx, chunk in enumerate(volumes):
            vol_path = volume_paths[vidx]
            try:
                import pikepdf
                out_pdf = pikepdf.Pdf.new()
                src_cache = {}
                try:
                    for comp, local_page, _global in chunk:
                        path = comp["path"]
                        if path not in src_cache:
                            src_cache[path] = pikepdf.Pdf.open(path)
                        out_pdf.pages.append(
                            src_cache[path].pages[local_page])
                    if options.bookmarks and preset.bookmarks:
                        items = sorted(bookmarks_by_volume[vidx].items())
                        if items:
                            with out_pdf.open_outline() as outline:
                                for local_idx, title in items:
                                    outline.root.append(
                                        pikepdf.OutlineItem(title, local_idx))
                    # Carry the e-filing preset metadata into the PDF itself
                    # so filing desks/properties can identify the bundle.
                    out_pdf.docinfo["/Title"] = draft_title
                    out_pdf.docinfo["/Creator"] = (
                        preset.metadata.get("creator")
                        or "AayDocCapio Drafting")
                    if preset.metadata.get("forum"):
                        out_pdf.docinfo["/Subject"] = (
                            f"{preset.metadata['forum']} e-filing bundle")
                    out_pdf.save(vol_path)
                finally:
                    for src_pdf in src_cache.values():
                        src_pdf.close()
                    out_pdf.close()

                # Stamp global page numbers and Bates numbers.
                if options.page_numbering or bates_enabled:
                    with pymupdf.open(vol_path) as pdf:
                        for local_idx, page in enumerate(pdf):
                            global_n = chunk[local_idx][2]
                            rect = page.rect
                            if options.page_numbering:
                                _insert_stamp(
                                    page,
                                    f"Page {global_n} of {total_pages}",
                                    rect, "bottom-center")
                            if bates_enabled:
                                value = (f"{prefix}"
                                         f"{bates_start + global_n - 1:0{bates_padding}d}")
                                _insert_stamp(page, value, rect,
                                              bates_position)
                                bates_stamps.append(value)
                        pdf.saveIncr()
                size_bytes = os.path.getsize(vol_path)
                pages = len(chunk)
                journal.append({
                    "path": vol_path,
                    "filename": os.path.basename(vol_path),
                    "volume": vidx + 1,
                    "pages": pages,
                    "page_start": chunk[0][2],
                    "page_end": chunk[-1][2],
                    "bytes": size_bytes,
                    "sha256": sha256_file(vol_path),
                    "label": f"Volume {vidx + 1}",
                    "kind": "bundle_volume",
                })
            except Exception:
                # Clean partially written file on failure.
                try:
                    if os.path.exists(vol_path):
                        os.unlink(vol_path)
                except OSError:
                    pass
                raise

        # E-filing preset size check per volume.
        max_mb = options.max_size_mb if options.max_size_mb is not None \
            else preset.max_size_mb
        if max_mb:
            limit = float(max_mb) * 1024 * 1024
            for vol in journal:
                if vol["bytes"] > limit:
                    for p in volume_paths:
                        try:
                            if os.path.exists(p):
                                os.unlink(p)
                        except OSError:
                            pass
                    raise ValueError(
                        f"{vol['filename']} ({vol['bytes']} bytes) exceeds the "
                        f"{max_mb} MB e-filing preset limit")
        # Manifest next to outputs.
        manifest_dir = directory
        manifest_stem = stem
        manifest_path = os.path.join(manifest_dir,
                                     f"{manifest_stem}.manifest.json")
        manifest_entries = []
        for vol in journal:
            manifest_entries.append({
                "path": vol["path"], "label": vol["label"],
                "kind": "bundle_volume", "pages": vol["pages"],
                "page_start": vol["page_start"],
                "page_end": vol["page_end"],
            })
        manifest = build_export_manifest(manifest_entries,
                                         name=options.title or draft_title)
        write_manifest(manifest_path, manifest)

        result = {
            "ok": True,
            "preset": preset.id,
            "version": used_version,
            "output_dir": directory,
            "base_stem": stem,
            "volumes": journal,
            "files": [v["path"] for v in journal],
            "page_count": total_pages,
            "bookmarks": bookmarks,
            "index_entries": index_entries,
            "bates_stamps": bates_stamps,
            "manifest_path": manifest_path,
            "validation": plan,
            "warnings": list(plan.get("warnings") or []),
            "max_size_mb": max_mb,
            "searchable": bool(preset.searchable),
            "metadata": dict(preset.metadata),
        }
        return result
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
