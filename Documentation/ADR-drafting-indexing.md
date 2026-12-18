# ADR-14 — Document indexing, preview and OCR: PyMuPDF + SQLite FTS5, OCR behind an interface

- **Date:** 2026-12-18
- **Issue:** [#151](https://github.com/dkbholusaria/AayDocCapio/issues/151) (Phase 0 of epic [#131](https://github.com/dkbholusaria/AayDocCapio/issues/131))
- **Status:** Accepted (Phase 0); OCR engine selection remains interface-based

## Context

The drafting Documents tab needs an in-app PDF/image viewer, text extraction, full-text search
across a matter, page/paragraph/highlight anchors for AI citations, checksum/duplicate/missing
checks and OCR for scanned notices. Today e-Proceedings opens documents externally with
`QDesktopServices`; there is no in-app viewer or text index.

The environment has PyQt6 without `QtPdf`/`QtPdfWidgets`, and stdlib SQLite 3.45 with FTS5
enabled. `ddddocr` and `onnxruntime` exist for GST captcha reading, not legal-document OCR.
PyMuPDF (AGPL-3.0, matching this AGPL-3.0 app) provides cross-platform wheels for rendering,
extraction and bounding boxes without shipping poppler or a QtPdf binding.

## Decision

1. Use **PyMuPDF** for PDF page rendering, text extraction with block/line bounding boxes and
   in-document search. Encrypted PDFs continue through the existing
   `automation/pdf_unlocker.py` flow before indexing. Add PyMuPDF to `requirements.txt` after the
   Phase 0 packaging check; AGPL-3.0 is compatible with the project licence.
2. **Index storage:** SQLite FTS5 tables scoped by case UID + document ID, with chunk rows
   carrying document ID, page (1-based), paragraph/block index, character/line context, bbox,
   text source (`embedded`/`ocr`/`none`) and OCR confidence where available. Extracted JSON and
   page renders are cached by file SHA-256 and rebuildable. Chunk IDs are deterministic
   (`doc_id:p{page}:para{n}`).
3. **Citations:** anchor at page + paragraph + highlighted text (bbox). Line numbers are exposed
   only when the PDF text layer genuinely preserves lines; never synthesise a line number.
4. **Preview:** `render_page` returns PNG bytes + pixel dimensions rendered off the UI thread;
   the viewer supports page navigation, zoom, search hits and bbox highlight overlays. Images
   preview directly. Missing/moved/modified files are detected via path + SHA-256 and surfaced
   as warnings.
5. **Shared case sources:** `core/drafting/sources.py` collects documents from the existing
   e-Proceedings/GST models (lazy imports to keep core Qt-free) and explicit filesystem paths,
   producing unified records with stable IDs, checksums and missing/duplicate status. The B-145
   vault presence filter is respected by relying on the existing model builders; the scanner
   never walks `_Deleted Clients` on its own.
6. **OCR:** only pages whose embedded text layer is empty/very short go to an injected OCR hook.
   Phase 0 ships the interface and simulated-injection tests; the real engine choice compares
   RapidOCR on existing ONNX Runtime (preferred packaging footprint) vs Tesseract bundled binary
   and traineddata (accuracy baseline), with Docling as a later option. If no engine meets the
   synthetic scan accuracy/footprint bar, Phase 1 ships embedded-layer search and marks
   image-only documents clearly; OCR is revisited before AI grounding (Phase 4).

## Rejected alternatives

- **External viewer only (`QDesktopServices`):** cannot jump to a cited page or highlight it;
  contradicts the "every answer traceable" principle.
- **poppler/pdf2image external binaries:** Linux-first and not packaged on Windows.
- **Relying on `QtPdf`:** absent from the current PyQt6 install and another native packaging
  dependency; PyMuPDF covers rendering + extraction with one wheel.
- **Heavy OCR stacks (PaddleOCR/Docling) as default:** installer footprint and Windows packaging
  risk before accuracy is proven on scanned Indian notices.

## Spike evidence (Phase 0)

- `test_drafting_index.py` covers synthetic text-layer extraction (page/paragraph/bbox/source),
  PNG rendering, 1-based page validation, FTS5 search scoped by case, remove/cache/corrupt-cache
  handling, multi-word hits and injected OCR metadata/flags.
- `test_drafting_sources.py` covers synthetic e-Proceedings folder scanning, stable IDs across
  rescans, missing/duplicate detection, B-145 client-presence filtering and extra filesystem
  paths. All fixtures use invented Sample Client content only.

## Implications

- PyMuPDF is a new dependency in `requirements.txt`; verify Nuitka/PyInstaller hooks on Windows
  during Phase 1 packaging checks.
- OCR remains behind `index.py` hooks so Phase 1 does not block on choosing a heavy engine.
- Source documents remain on disk as downloaded; the index/cache can always be rebuilt and the
  scanner never renames or erases files.


## Phase 1 update (2026-12-18)

- `ui/drafting/viewer.py` now exposes in-document search via `find_hits` (`search`, `next_hit`, `previous_hit`, `clear_search`), hit count, bbox highlight jumps and text-source/zoom status; preview selection also caches page/chunk rows into the local SQLite store/FTS5 via `documentLoaded`.
- Shared case scanner additions from Phase 0 were exercised by the page for drag-and-drop/missing/duplicate handling; tests in `test_drafting_viewer.py` and `test_drafting_phase1.py`.
