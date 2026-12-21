# ADR-13 — Draft PDF export: native Qt paged layout, pikepdf bundle mechanics

- **Date:** 2026-12-18
- **Issue:** [#151](https://github.com/dkbholusaria/AayDocCapio/issues/151) (Phase 0 of epic [#131](https://github.com/dkbholusaria/AayDocCapio/issues/131))
- **Status:** Accepted for Phase 0 spike; revisit Chromium fallback only if Phase 1 fidelity/perf fails

## Context

Drafts must export as paged PDFs with Indian filing conventions (A4, Times New Roman 12–14pt,
1.5 spacing, justified text, 2–4 cm margins, headers/footers, "Page X of Y", paragraph numbering,
TOC, tables, images and page breaks). Later phases merge annexures, cover/index sheets,
bookmarks, continuous pagination and optional Bates numbering, without making LibreOffice a
mandatory install.

The app already ships `pikepdf`, PyQt6 `QtPrintSupport`, and Playwright Chromium (for portal
automation). PyMuPDF is being added for document indexing/preview in ADR-14.

## Decision

1. Use the structured document model as the single export input.
2. **Primary layout engine: native Qt `QTextDocument` + `QPdfWriter`/`QPainter`** with a manual
   two-pass layout: draw content per page, header/footer and "Page X of Y" in the margins,
   compute TOC page numbers from actual laid-out block positions (iterated until stable), and
   support tables, embedded images and explicit page breaks. Resolution is 96 dpi with vector
   text/fonts so the PDF stays crisp and extractable. No new native dependency.
3. **Fallback only if measured fidelity/performance fails:** generate HTML/CSS paged media and
   call the Playwright Chromium already present in the app (`page.pdf()`). Not selected for
   Phase 0 because browser launch/process management adds moving parts; the structured model
   can feed it without changing the source of truth.
4. Post-processing and bundles use `pikepdf` (merge, outlines/bookmarks, metadata, page labels)
   plus PyMuPDF for text stamps (continuous page numbers and Bates/exhibit marks). Output is
   deterministic, versioned on export (never silently overwrite a user file — versioned names
   and a JSON manifest with file list, checksums and page ranges). The manifest writer is atomic.
5. DOCX export is deferred to Phase 6 (epic says "if feasible"); PDF is the v1 canonical output.
   Adding `python-docx`/`lxml` was not justified for Phase 0.

## Rejected alternatives

- **LibreOffice headless as mandatory converter:** external installation/version differences
  break the desktop app's self-contained packaging promise.
- **WeasyPrint/Cairo stack:** strong CSS paged media, but Windows system-library packaging is
  painful for this installer.
- **Committing to a rich HTML->PDF engine before the spike:** the epic explicitly requires a
  page-accuracy spike; native Qt passed the Phase 0 checks.

## Spike evidence (Phase 0)

- `test_drafting_export.py::test_render_pdf_basics_and_text` asserts A4 pages, header/footer,
  "Page X of Y", table/image presence, page breaks, extractable text and TOC omission by default.
- `test_drafting_export.py::test_toc_page_numbers_match_actual_pages` verifies computed TOC page
  numbers equal the real heading pages.
- `test_drafting_export.py::test_large_document_performance` exports a 105-page synthetic document
  in well under the 30s budget.
- `test_drafting_export.py::test_merge_bookmarks_bates_and_manifest` verifies `pikepdf` merge +
  outline bookmarks, `SYN-0001`/`SYN-0002` Bates stamps and page numbers, plus manifest checksum
  tamper detection.

## Implications

- Headers/footers/TOC in Qt require our layout code (kept in `core/drafting/export/pdf.py`), not
  a built-in rich print template. Phase 1 must preserve the two-pass TOC tests.
- If future templates need complex CSS/footnotes or exact Word-like pagination, evaluate the
  Chromium fallback before changing the document model.
- Stamping uses PyMuPDF in Phase 0; Phase 6 should package/verify it alongside indexing and
  benchmark large bundles.


## Phase 3 update (2026-12-21)

- PDF export resolves `[[para|ground|annexure|authority:id]]` references before layout and optionally prefixes body paragraphs with continuous numbers (`doc.meta["number_paragraphs"]`). Tables now use percentage width so cells fill the content width instead of wrapping at ~100px. Excluded cover/sections continue to be filtered before render.


## Phase 6 update (2026-12-21)

- Added `core/drafting/export/bundle_builder.py` + `ui/drafting/bundle_ui.py`: annexure compilation with separator sheets (PDF and image conversion), front-matter index/page-range computation, draft TOC with global page numbers, TOA, chronology, compilation certificate, volumes split by max pages, pikepdf bookmarks, continuous global pagination + optional Bates stamps, e-filing presets/size/naming checks, versioned outputs and checksum manifests. Bundle plan validation blocks missing annexure docs and unresolved refs/fields unless explicitly allowed.
