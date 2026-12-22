# ADR-12 — Drafting editor: structured model first, native Qt views in Phase 1

- **Date:** 2026-12-18
- **Issue:** [#151](https://github.com/dkbholusaria/AayDocCapio/issues/151) (Phase 0 of epic [#131](https://github.com/dkbholusaria/AayDocCapio/issues/131))
- **Status:** Accepted (Phase 0)

## Context

The drafting workspace needs a rich-text (WYSIWYG) editor and a Markdown source mode over the
same document. It must support headings, numbered paragraphs, bullet lists, tables, images,
page breaks, footnotes/comments hooks, stable paragraph anchors, cross-references, TOC/TOA and
large (100+ page) matters without freezing the UI.

Current dependencies include PyQt6 6.12 with `QtCore`, `QtGui`, `QtWidgets`, `QtPrintSupport` and
`QtSql`. `PyQt6-WebEngine` and `QtPdf` are not installed or declared, and adding a web runtime
would materially increase installer size and packaging risk on Windows/Linux. The existing
`QTextEdit` usage is only plain logging/note text, so the drafting editor is new work.

## Decision

1. Build the source of truth as a Qt-free structured model in `core/drafting/document.py`:
   ordered sections -> typed blocks (heading, paragraph, numbered/bullet item, table, image,
   page break, quote/note) -> inline text with marks and citation/link tokens. Every block and
   section carries a stable ID that survives serialization, edits and undo/redo.
2. Persist canonical JSON; provide deterministic `to_markdown()` / `from_markdown()` and
   `to_html()` renderers. Markdown is a first-class mode, not an export afterthought.
3. In Phase 1, render the model with native Qt widgets: `QTextEdit`/`QTextDocument` for the
   WYSIWYG view and a plain-text Markdown editor for source mode. Switching modes goes through
   the model (no raw HTML round-trip). The model is renderer-agnostic so an embedded web editor
   can replace only the view if the PDF/formatting spike proves native Qt insufficient.
4. Keep comment/track-change and citation hooks in the model from the start; their full UI is
   deferred per the epic.

## Rejected alternatives

- **`QTextEdit` HTML as the storage format:** quick to start, but loses structure, stable IDs
  and deterministic Markdown; cross-reference and numbering engine cannot rely on it.
- **Embedded web editor (WebEngine + TipTap/ProseMirror) now:** mature editing mechanics, but
  new heavy dependency, offline asset bundling and Windows/Linux packaging work before any
  requirement proves it necessary. Reconsider only if the native PDF spike fails.

## Spike evidence (Phase 0)

- `test_drafting_document.py` covers model construction, stable IDs, JSON/Markdown/HTML
  round-trip (headings, lists, tables, image, page break) and deterministic output.
- `test_drafting_export.py` renders the same structured blocks to a paged PDF, proving the
  renderer-agnostic contract in practice.

## Implications

- Phase 1 must implement the WYSIWYG adapter carefully around the model; native Qt widgets are
  not the source of truth.
- Large-document performance must be measured in Phase 1 with tables/images; the Phase 0 PDF
  spike gives a baseline for paged rendering and block iteration.


## Phase 1 update (2026-12-18)

- Native Qt rich-text toolbar and bidirectional conversion now live in `ui/drafting/richtext_io.py`: heading levels, paragraphs, bullet/numbered lists, tables, embedded images with captions, page-break marker blocks and inline marks convert to/from `DraftDocument`; block metadata/user-data preserves stable IDs, sections and payloads where possible.
- Markdown remains first-class; mode switches and toolbar actions go through the model. Find/replace and keyboard shortcuts are implemented in `ui/drafting/editor.py`; tests in `test_drafting_editor.py`.


## Phase 2 update (2026-12-21)

- Structured sections now carry `meta` keys `section_key`, `included` and `required`; the rich-text conversion preserves section metadata while reordering/including/excluding sections in `DraftingPage`. Excluded sections are filtered from PDF export; required merge fields and unresolved tokens are checked before export.


## Phase 3 update (2026-12-21)

- Cross-references resolve deterministically from registries (`core/drafting/numbering.py`) and cover pages are stored as a top `cover_page` section plus `doc.meta["cover_page"]`, so the editor/section navigator, snapshots and PDF export all see the same structure. Registrar metadata persists through rich/Markdown conversion.


## Phase 7 update (2026-12-21)

- Review data stays in `doc.meta` (`comments`, `suggestions`, `citation_status`, `redaction`) with stable block anchors so snapshots/autosave preserve it. Added compare/redline helpers, citation status report, draft/PDF redaction and a unified Review dialog; Drafting shell exposes shortcuts/accessibility names and a full user/training guide (`Documentation/DRAFTING_USER_GUIDE.md`).
