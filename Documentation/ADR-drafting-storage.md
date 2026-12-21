# ADR-11 — Drafting workspace storage: SQLite + rebuildable cache

- **Date:** 2026-12-18
- **Issue:** [#151](https://github.com/dkbholusaria/AayDocCapio/issues/151) (Phase 0 of epic [#131](https://github.com/dkbholusaria/AayDocCapio/issues/131))
- **Status:** Accepted (Phase 0)

## Context

The drafting workspace will hold draft bodies, structured document JSON, version snapshots,
source-document records, page/chunk search indexes, annexure/ground/authority registries, AI audit
trail and export manifests. The existing vault (`tax_vault.json`) is a single JSON document
rewritten atomically on every setting change and is already home to clients, download history,
matters, fees and calendar settings. Pushing large draft bodies, snapshots and search indexes into
that file would rewrite the whole vault on each autosave, grow it without bound and make
full-text search and background scans fragile.

The Python environment already includes stdlib `sqlite3` 3.45.1 with FTS5 enabled on Linux and
SQLite is bundled with Python on Windows. The project targets Windows 10/11 and Linux, and the
existing vault must keep storing credentials encrypted with Fernet.

## Decision

1. Use a dedicated SQLite database at `<app data dir>/drafting/drafting.db`, opened with WAL
   mode, foreign keys and `PRAGMA user_version` migrations (schema version 1 in Phase 0). All
   access lives behind `core/drafting/store.py` (Qt-free).
2. Keep large, rebuildable artefacts such as extracted page text and rendered page images in a
   sibling `drafting/cache/` folder keyed by file SHA-256. They can be deleted and regenerated.
3. The encrypted vault keeps only small drafting settings: provider profiles (non-secret fields
   plus API keys encrypted through the existing vault cipher) and user preferences. Draft content,
   snapshots, document index, citations, audit entries and manifests live in SQLite.
4. Persist draft content as the structured document model JSON (schema-versioned, stable IDs).
   Autosave updates the draft row; periodic snapshots are zlib-compressed in `draft_snapshots`;
   a reopen restores the latest autosaved content and reports unfinished editing sessions.
5. Tables: `drafts`, `draft_snapshots`, `source_documents`, `document_pages`,
   `document_chunks`, `annexures`, `grounds`, `authorities`, `citations`, `templates`,
   `precedent_items`, `ai_audit_log`, `matter_consents`, `action_audit`, `bundle_exports`,
   `export_manifest`, plus FTS5 virtual tables (`document_fts`, `draft_fts`).
6. Stable IDs: draft UUID; source document deterministic ID tied to case UID + document identity,
   with content SHA-256 recorded separately; case link stores `UnifiedCase.uid` and
   module/native ID. Rescans mark documents present/missing/changed; they do not replace IDs.
7. Encryption at rest: stdlib SQLite has no database encryption. The database and cache inherit
   the user-profile folder permissions; secrets (AI keys) stay in the Fernet-encrypted vault.
   Client source documents are already plaintext on disk in the download root. If a stronger
   draft encryption requirement appears later, SQLCipher (native packaging) or encrypting
   snapshot blobs (with a separate non-FTS index decision) can be revisited in Phase 1.
8. Backup/restore integration must include the `drafting/` folder in a later task before users
   rely on backups; this ADR records that gap rather than silently leaving drafts out.

## Rejected alternatives

- **Extend `tax_vault.json`:** whole-file rewrite per autosave, no FTS/index querying, large
  snapshots/blobs would bloat the vault and risk slowing every app action.
- **Loose per-draft JSON files:** human-readable, but atomic multi-table updates, migrations,
  full-text search, concurrency with background scans and audit queries become ad hoc.
- **SQLCipher from day one:** defeats the zero-new-native-library advantage of stdlib SQLite and
  complicates Windows packaging; no requirement currently demands it over OS permissions.

## Spike evidence (Phase 0)

- Storage/journal CRUD, compressed snapshot/restore, migration/idempotent reopen, source-document
  checksum/missing-status and FTS5 matter-scoped search are covered by
  `test_drafting_store.py` and pass with synthetic data.
- Document model JSON/Markdown/HTML round-trip and stable IDs are covered by
  `test_drafting_document.py`.

## Implications

- The existing backup repository does not yet copy `drafting/`; add it to backup scope before
  drafts become user-critical.
- SQLite migrations must remain additive and tested; never write real client data into tests.
- Draft search remains available offline because FTS5 is local and rebuildable from source files.


## Phase 2 update (2026-12-21)

- The existing `templates` table is now used by `core/drafting/templates.py::TemplateLibrary` for custom templates (built-ins stay in code). Additive `DraftStore` methods save/get/list/delete template records; schema version stays 1 and template JSON includes version history metadata.
