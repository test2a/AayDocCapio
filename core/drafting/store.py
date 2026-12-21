"""core/drafting/store.py — Qt-free SQLite store for the drafting workspace.

A dedicated SQLite database (recommended ``drafting/drafting.db`` under the app
data directory) storing drafts, compressed snapshots, source-document index,
chunk/page anchors, FTS5 full-text indexes, structured records, audit rows,
consents, templates and export manifests.

Design notes
------------
* Pure Python stdlib (``sqlite3``, ``zlib``, ``json``, ``hashlib``) — no Qt.
* WAL journal mode, foreign keys ON, ``PRAGMA user_version`` migrations.
  Schema version 1 is created from version 0 with ``IF NOT EXISTS`` statements
  so reopening (or re-running migration) is idempotent.
* One connection per ``DraftStore`` instance with ``check_same_thread=False``
  and a re-entrant lock around every operation.  That makes a single store
  usable from background scan threads safely while keeping transactions
  simple.  Create one store per process/thread group as needed; SQLite WAL
  allows other connections to read while one writes.
* Every SQL value is passed via parameters.  Dynamic ``IN (...)`` clause
  placeholders are generated from the number of supplied values only.
* Methods accept document JSON as a string, bytes, dict or ``DraftDocument``
  where noted, and are tolerant of malformed stored JSON on read paths.
* Use as a context manager or call ``close()``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from core.drafting.document import DraftDocument, new_document, new_id

SCHEMA_VERSION = 1

_DOC_KEYS = ("title", "text", "caption", "alt", "content")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _dumps(value: Any, default: Any) -> str:
    """Canonical JSON for dict/list/scalar; falls back to default on failure."""
    if value is None:
        value = default
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        return json.dumps(default, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _loads(raw: Any, default: Any) -> Any:
    if raw is None or raw == "":
        return default
    if isinstance(raw, (dict, list, int, float, bool)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _json_input(raw: Any, default: Any) -> Any:
    """Coerce a stored JSON string or Python value into a JSON-able value."""
    if raw is None:
        return default
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", errors="replace")
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return default
        try:
            return json.loads(text)
        except ValueError:
            return raw
    return raw


def _fts_match(query: str) -> str | None:
    """Build a safe FTS5 MATCH expression from user text.

    Tokens are quoted and joined with implicit AND (FTS5 space = AND), so
    punctuation / FTS operators in user input cannot break the query.
    """
    terms = re.findall(r"\w+", query or "", flags=re.UNICODE)
    if not terms:
        return None
    return " ".join('"' + t.replace('"', '""') + '"' for t in terms)


def _normalize_doc_input(doc: Any, title: str = "") -> str:
    """Return document JSON text from DraftDocument, dict, bytes or string."""
    if doc is None:
        return new_document(title=title).to_json()
    if isinstance(doc, DraftDocument):
        return doc.to_json()
    if isinstance(doc, (bytes, bytearray)):
        return doc.decode("utf-8")
    if isinstance(doc, str):
        return doc
    if isinstance(doc, dict):
        return json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    raise TypeError(f"Unsupported draft document payload: {type(doc).__name__}")


def _doc_schema_version(doc_json: str) -> int:
    try:
        data = json.loads(doc_json) if isinstance(doc_json, str) else doc_json
    except (TypeError, ValueError):
        return SCHEMA_VERSION
    if isinstance(data, dict):
        try:
            version = int(data.get("schema_version", SCHEMA_VERSION))
        except (TypeError, ValueError):
            return SCHEMA_VERSION
        return version if version >= 1 else SCHEMA_VERSION
    return SCHEMA_VERSION


def _extract_doc_text(doc_json: Any) -> str:
    """Best-effort plain-text extraction for the draft FTS index."""
    if isinstance(doc_json, (bytes, bytearray)):
        doc_json = doc_json.decode("utf-8", errors="replace")
    if isinstance(doc_json, str):
        try:
            data = json.loads(doc_json)
        except ValueError:
            return doc_json
    else:
        data = doc_json
    parts: list[str] = []

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            for key in _DOC_KEYS:
                value = obj.get(key)
                if isinstance(value, str) and value.strip():
                    parts.append(value)
            rows = obj.get("rows")
            if isinstance(rows, list):
                for row in rows:
                    if isinstance(row, list):
                        parts.extend(str(c) for c in row if c is not None)
                    elif isinstance(row, dict):
                        walk(row)
                    elif row is not None:
                        parts.append(str(row))
            items = obj.get("items")
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, str):
                        parts.append(item)
                    else:
                        walk(item)
            for key in ("sections", "blocks"):
                value = obj.get(key)
                if isinstance(value, list):
                    for child in value:
                        walk(child)
        elif isinstance(obj, list):
            for child in obj:
                walk(child)
        elif isinstance(obj, str):
            parts.append(obj)

    walk(data)
    return "\n".join(p for p in parts if p)


def _source_path_candidates(
    record: dict[str, Any], base_dir: Path | None
) -> list[Path]:
    candidates: list[Path] = []
    raw_path = str(record.get("path") or "").strip()
    rel_path = str(record.get("relative_path") or "").strip()
    for raw in (raw_path, rel_path):
        if not raw:
            continue
        p = Path(raw)
        if p.is_absolute():
            candidates.append(p)
        else:
            if base_dir is not None:
                candidates.append(base_dir / p)
            candidates.append(p)
    # de-dupe preserving order
    seen: set[str] = set()
    unique: list[Path] = []
    for cand in candidates:
        key = str(cand)
        if key not in seen:
            seen.add(key)
            unique.append(cand)
    return unique


def sha256_file(path: str | os.PathLike[str]) -> str | None:
    """Return SHA-256 hex digest of a file, or None if unreadable/missing."""
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return None


_SCHEMA_V1_SQL = """
CREATE TABLE IF NOT EXISTS drafts (
    id TEXT PRIMARY KEY,
    case_uid TEXT NOT NULL DEFAULT '',
    module TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    doc_json TEXT NOT NULL,
    schema_version INTEGER NOT NULL DEFAULT 1,
    revision INTEGER NOT NULL DEFAULT 1,
    dirty INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_drafts_case ON drafts(case_uid);
CREATE INDEX IF NOT EXISTS idx_drafts_updated ON drafts(updated_at);

CREATE TABLE IF NOT EXISTS draft_sections (
    id TEXT NOT NULL,
    draft_id TEXT NOT NULL REFERENCES drafts(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT '',
    position INTEGER NOT NULL DEFAULT 0,
    meta_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (draft_id, id)
);
CREATE INDEX IF NOT EXISTS idx_draft_sections_draft
    ON draft_sections(draft_id, position);

CREATE TABLE IF NOT EXISTS draft_settings (
    draft_id TEXT PRIMARY KEY REFERENCES drafts(id) ON DELETE CASCADE,
    settings_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS draft_snapshots (
    id TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL REFERENCES drafts(id) ON DELETE CASCADE,
    label TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    doc_json_z BLOB NOT NULL,
    doc_sha256 TEXT NOT NULL,
    raw_size INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_draft_snapshots_draft
    ON draft_snapshots(draft_id, created_at);

CREATE TABLE IF NOT EXISTS source_documents (
    id TEXT PRIMARY KEY,
    case_uid TEXT NOT NULL DEFAULT '',
    module TEXT NOT NULL DEFAULT '',
    native_id TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    issued TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL DEFAULT '',
    relative_path TEXT NOT NULL DEFAULT '',
    filename TEXT NOT NULL DEFAULT '',
    sha256 TEXT NOT NULL DEFAULT '',
    size INTEGER,
    mtime REAL,
    pages INTEGER,
    status TEXT NOT NULL DEFAULT 'present',
    status_note TEXT NOT NULL DEFAULT '',
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_source_documents_case ON source_documents(case_uid);
CREATE INDEX IF NOT EXISTS idx_source_documents_sha ON source_documents(sha256);

CREATE TABLE IF NOT EXISTS document_pages (
    doc_id TEXT NOT NULL REFERENCES source_documents(id) ON DELETE CASCADE,
    page_number INTEGER NOT NULL,
    case_uid TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    width REAL,
    height REAL,
    text_source TEXT NOT NULL DEFAULT 'embedded',
    ocr_confidence REAL,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (doc_id, page_number)
);
CREATE INDEX IF NOT EXISTS idx_document_pages_case ON document_pages(case_uid);

CREATE TABLE IF NOT EXISTS document_chunks (
    chunk_id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL REFERENCES source_documents(id) ON DELETE CASCADE,
    case_uid TEXT NOT NULL DEFAULT '',
    page_number INTEGER NOT NULL DEFAULT 0,
    paragraph_index INTEGER NOT NULL DEFAULT 0,
    char_start INTEGER,
    char_end INTEGER,
    text TEXT NOT NULL DEFAULT '',
    bbox_json TEXT NOT NULL DEFAULT '[]',
    source TEXT NOT NULL DEFAULT 'embedded',
    ocr_confidence REAL,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_document_chunks_doc
    ON document_chunks(doc_id, page_number);
CREATE INDEX IF NOT EXISTS idx_document_chunks_case ON document_chunks(case_uid);

CREATE VIRTUAL TABLE IF NOT EXISTS document_fts USING fts5(
    chunk_id UNINDEXED,
    doc_id UNINDEXED,
    case_uid UNINDEXED,
    page_number UNINDEXED,
    paragraph_index UNINDEXED,
    text,
    tokenize = 'unicode61'
);

CREATE VIRTUAL TABLE IF NOT EXISTS draft_fts USING fts5(
    draft_id UNINDEXED,
    case_uid UNINDEXED,
    title,
    content,
    tokenize = 'unicode61'
);

CREATE TABLE IF NOT EXISTS annexures (
    id TEXT PRIMARY KEY,
    case_uid TEXT NOT NULL DEFAULT '',
    draft_id TEXT REFERENCES drafts(id) ON DELETE SET NULL,
    label TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    position INTEGER NOT NULL DEFAULT 0,
    source_document_id TEXT REFERENCES source_documents(id) ON DELETE SET NULL,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_annexures_case ON annexures(case_uid);

CREATE TABLE IF NOT EXISTS grounds (
    id TEXT PRIMARY KEY,
    case_uid TEXT NOT NULL DEFAULT '',
    draft_id TEXT REFERENCES drafts(id) ON DELETE SET NULL,
    number INTEGER,
    title TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_grounds_case ON grounds(case_uid);

CREATE TABLE IF NOT EXISTS authorities (
    id TEXT PRIMARY KEY,
    case_uid TEXT NOT NULL DEFAULT '',
    citation TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    forum TEXT NOT NULL DEFAULT '',
    year INTEGER,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_authorities_case ON authorities(case_uid);

CREATE TABLE IF NOT EXISTS citations (
    id TEXT PRIMARY KEY,
    draft_id TEXT REFERENCES drafts(id) ON DELETE CASCADE,
    block_id TEXT NOT NULL DEFAULT '',
    chunk_id TEXT NOT NULL DEFAULT '',
    doc_id TEXT NOT NULL DEFAULT '',
    quote TEXT NOT NULL DEFAULT '',
    locator_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_citations_draft ON citations(draft_id);
CREATE INDEX IF NOT EXISTS idx_citations_chunk ON citations(chunk_id);

CREATE TABLE IF NOT EXISTS templates (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    doc_json TEXT NOT NULL DEFAULT '{}',
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS precedent_items (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    court TEXT NOT NULL DEFAULT '',
    citation TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_audit_log (
    id TEXT PRIMARY KEY,
    case_uid TEXT NOT NULL DEFAULT '',
    draft_id TEXT REFERENCES drafts(id) ON DELETE SET NULL,
    provider TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT '',
    consent_id TEXT,
    request_json TEXT NOT NULL DEFAULT '{}',
    response_json TEXT NOT NULL DEFAULT '{}',
    citations_json TEXT NOT NULL DEFAULT '[]',
    chunk_ids_json TEXT NOT NULL DEFAULT '[]',
    duration_ms REAL,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_audit_case ON ai_audit_log(case_uid);
CREATE INDEX IF NOT EXISTS idx_ai_audit_draft ON ai_audit_log(draft_id);

CREATE TABLE IF NOT EXISTS matter_consents (
    id TEXT PRIMARY KEY,
    case_uid TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'cloud',
    scope TEXT NOT NULL DEFAULT 'drafting_ai',
    granted INTEGER NOT NULL DEFAULT 1,
    note TEXT NOT NULL DEFAULT '',
    granted_at TEXT,
    revoked_at TEXT,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_matter_consents_case ON matter_consents(case_uid);

CREATE TABLE IF NOT EXISTS action_audit (
    id TEXT PRIMARY KEY,
    case_uid TEXT NOT NULL DEFAULT '',
    draft_id TEXT REFERENCES drafts(id) ON DELETE SET NULL,
    actor TEXT NOT NULL DEFAULT 'user',
    action TEXT NOT NULL,
    target_type TEXT NOT NULL DEFAULT '',
    target_id TEXT NOT NULL DEFAULT '',
    detail_json TEXT NOT NULL DEFAULT '{}',
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_action_audit_case ON action_audit(case_uid);
CREATE INDEX IF NOT EXISTS idx_action_audit_draft ON action_audit(draft_id);

CREATE TABLE IF NOT EXISTS bundle_exports (
    id TEXT PRIMARY KEY,
    case_uid TEXT NOT NULL DEFAULT '',
    draft_id TEXT REFERENCES drafts(id) ON DELETE SET NULL,
    title TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    output_path TEXT NOT NULL DEFAULT '',
    sha256 TEXT NOT NULL DEFAULT '',
    page_count INTEGER,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bundle_exports_case ON bundle_exports(case_uid);

CREATE TABLE IF NOT EXISTS export_manifest (
    id TEXT PRIMARY KEY,
    export_id TEXT NOT NULL REFERENCES bundle_exports(id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    source_path TEXT NOT NULL DEFAULT '',
    sha256 TEXT NOT NULL DEFAULT '',
    page_start INTEGER,
    page_end INTEGER,
    file_size INTEGER,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_export_manifest_export
    ON export_manifest(export_id, sequence);

CREATE TABLE IF NOT EXISTS provider_profiles_ref (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    vault_key TEXT NOT NULL DEFAULT '',
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class DraftStore:
    """SQLite-backed store for drafting drafts, sources, indexes and audits."""

    SCHEMA_VERSION = SCHEMA_VERSION

    def __init__(
        self,
        db_path: str | os.PathLike[str],
        *,
        base_dir: str | os.PathLike[str] | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.base_dir = Path(base_dir) if base_dir is not None else None
        self._lock = threading.RLock()
        self._closed = False
        target = str(self.db_path)
        if target != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            target,
            check_same_thread=False,
            timeout=10.0,
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA busy_timeout = 10000")
            if target != ":memory:":
                self._conn.execute("PRAGMA journal_mode = WAL")
            self._migrate()

    # -- lifecycle ----------------------------------------------------
    def _migrate(self) -> None:
        row = self._conn.execute("PRAGMA user_version").fetchone()
        version = int(row[0]) if row else 0
        if version > self.SCHEMA_VERSION:
            raise RuntimeError(
                f"Drafting database schema {version} is newer than supported "
                f"version {self.SCHEMA_VERSION}"
            )
        if version < self.SCHEMA_VERSION:
            self._conn.executescript(_SCHEMA_V1_SQL)
            self._conn.execute(f"PRAGMA user_version = {self.SCHEMA_VERSION}")
            self._conn.commit()
        else:
            # Idempotent safety net (creates any missing table/index).
            self._conn.executescript(_SCHEMA_V1_SQL)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._conn.close()
                self._closed = True

    def __enter__(self) -> "DraftStore":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    @property
    def schema_version(self) -> int:
        with self._lock:
            row = self._conn.execute("PRAGMA user_version").fetchone()
            return int(row[0]) if row else 0

    # -- draft CRUD ---------------------------------------------------
    def _sync_sections(self, draft_id: str, doc_json: Any, now: str) -> None:
        self._conn.execute("DELETE FROM draft_sections WHERE draft_id = ?", (draft_id,))
        data = _json_input(doc_json, None)
        if not isinstance(data, dict):
            return
        sections = data.get("sections")
        if not isinstance(sections, list):
            return
        for position, section in enumerate(sections):
            if not isinstance(section, dict):
                continue
            sid = str(section.get("id") or new_id("sec"))
            title = str(section.get("title") or "")
            meta = section.get("meta") if isinstance(section.get("meta"), dict) else {}
            self._conn.execute(
                "INSERT OR REPLACE INTO draft_sections "
                "(id, draft_id, title, position, meta_json, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (sid, draft_id, title, position, _dumps(meta, {}), now),
            )

    def _sync_draft_fts(
        self, draft_id: str, case_uid: str, title: str, doc_json: Any
    ) -> None:
        self._conn.execute("DELETE FROM draft_fts WHERE draft_id = ?", (draft_id,))
        extracted = _extract_doc_text(doc_json)
        content = (f"{title}\n{extracted}" if title else extracted).strip()
        self._conn.execute(
            "INSERT INTO draft_fts (draft_id, case_uid, title, content) "
            "VALUES (?, ?, ?, ?)",
            (draft_id, case_uid or "", title or "", content),
        )

    @staticmethod
    def _sort_dict(row: sqlite3.Row) -> dict[str, Any]:
        return dict(row)

    def _draft_row(
        self, row: sqlite3.Row, *, include_doc: bool = True
    ) -> dict[str, Any]:
        data = dict(row)
        data["dirty"] = bool(data.get("dirty"))
        if not include_doc:
            data.pop("doc_json", None)
        return data

    def create_draft(
        self,
        case_uid: str,
        module: str,
        title: str,
        doc: Any = None,
        *,
        draft_id: str | None = None,
    ) -> dict[str, Any]:
        now = _now()
        did = draft_id or new_id("draft")
        doc_json = _normalize_doc_input(doc, title=title)
        resolved_title = title or ""
        if not resolved_title:
            try:
                parsed = DraftDocument.from_json(doc_json)
                resolved_title = parsed.title
            except Exception:
                resolved_title = ""
        schema_version = _doc_schema_version(doc_json)
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO drafts (id, case_uid, module, title, doc_json, "
                "schema_version, revision, dirty, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?, ?)",
                (
                    did,
                    case_uid or "",
                    module or "",
                    resolved_title,
                    doc_json,
                    schema_version,
                    now,
                    now,
                ),
            )
            self._sync_sections(did, doc_json, now)
            self._sync_draft_fts(did, case_uid or "", resolved_title, doc_json)
        result = self.get_draft(did)
        assert result is not None
        return result

    def get_draft(self, draft_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM drafts WHERE id = ?", (draft_id,)
            ).fetchone()
        return self._draft_row(row) if row else None

    def get_draft_document(self, draft_id: str) -> DraftDocument | None:
        draft = self.get_draft(draft_id)
        if not draft:
            return None
        try:
            return DraftDocument.from_json(draft["doc_json"])
        except Exception:
            return None

    def list_drafts(
        self,
        case_uid: str | None = None,
        *,
        module: str | None = None,
    ) -> list[dict[str, Any]]:
        sql = (
            "SELECT id, case_uid, module, title, schema_version, revision, "
            "dirty, created_at, updated_at FROM drafts"
        )
        clauses: list[str] = []
        params: list[Any] = []
        if case_uid is not None:
            clauses.append("case_uid = ?")
            params.append(case_uid)
        if module is not None:
            clauses.append("module = ?")
            params.append(module)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY updated_at DESC, id ASC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [self._draft_row(r, include_doc=False) for r in rows]

    def save_draft(
        self,
        draft_id: str,
        doc: Any,
        *,
        title: str | None = None,
    ) -> dict[str, Any] | None:
        """Autosave document content; bumps revision and clears the dirty flag."""
        with self._lock:
            existing = self._conn.execute(
                "SELECT id, case_uid, title, revision FROM drafts WHERE id = ?",
                (draft_id,),
            ).fetchone()
            if not existing:
                return None
            new_title = existing["title"] if title is None else title
            doc_json = _normalize_doc_input(doc, title=new_title)
            schema_version = _doc_schema_version(doc_json)
            now = _now()
            with self._conn:
                self._conn.execute(
                    "UPDATE drafts SET doc_json = ?, title = ?, schema_version = ?, "
                    "revision = revision + 1, dirty = 0, updated_at = ? WHERE id = ?",
                    (doc_json, new_title, schema_version, now, draft_id),
                )
                self._sync_sections(draft_id, doc_json, now)
                self._sync_draft_fts(
                    draft_id, existing["case_uid"], new_title, doc_json
                )
        return self.get_draft(draft_id)

    def save_draft_content(
        self, draft_id: str, doc: Any, *, title: str | None = None
    ) -> dict[str, Any] | None:
        """Alias for ``save_draft`` used by debounced autosave callers."""
        return self.save_draft(draft_id, doc, title=title)

    def set_draft_dirty(self, draft_id: str, dirty: bool = True) -> bool:
        """Set/clear the unsaved-work (crash recovery) marker."""
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE drafts SET dirty = ? WHERE id = ?",
                (1 if dirty else 0, draft_id),
            )
            return cur.rowcount > 0

    def set_draft_title(self, draft_id: str, title: str) -> bool:
        with self._lock:
            existing = self._conn.execute(
                "SELECT id, case_uid, doc_json FROM drafts WHERE id = ?", (draft_id,)
            ).fetchone()
            if not existing:
                return False
            now = _now()
            with self._conn:
                self._conn.execute(
                    "UPDATE drafts SET title = ?, updated_at = ? WHERE id = ?",
                    (title, now, draft_id),
                )
                self._sync_draft_fts(
                    draft_id, existing["case_uid"], title, existing["doc_json"]
                )
            return True

    def delete_draft(self, draft_id: str) -> bool:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM draft_fts WHERE draft_id = ?", (draft_id,))
            cur = self._conn.execute("DELETE FROM drafts WHERE id = ?", (draft_id,))
            return cur.rowcount > 0

    def get_draft_sections(self, draft_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, draft_id, title, position, meta_json, updated_at "
                "FROM draft_sections WHERE draft_id = ? ORDER BY position ASC",
                (draft_id,),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["meta"] = _loads(item.pop("meta_json", "{}"), {})
            out.append(item)
        return out

    # -- snapshots ----------------------------------------------------
    def add_snapshot(
        self,
        draft_id: str,
        *,
        label: str = "",
        reason: str = "",
        doc: Any = None,
    ) -> dict[str, Any] | None:
        """Store a zlib-compressed snapshot of the draft document."""
        with self._lock:
            draft = self.get_draft(draft_id)
            if not draft:
                return None
            doc_json = (
                draft["doc_json"]
                if doc is None
                else _normalize_doc_input(doc, title=draft["title"])
            )
            raw = doc_json.encode("utf-8")
            blob = zlib.compress(raw, 6)
            snapshot_id = new_id("snap")
            now = _now()
            digest = hashlib.sha256(raw).hexdigest()
            with self._conn:
                self._conn.execute(
                    "INSERT INTO draft_snapshots (id, draft_id, label, reason, "
                    "doc_json_z, doc_sha256, raw_size, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        snapshot_id,
                        draft_id,
                        label or "",
                        reason or "",
                        sqlite3.Binary(blob),
                        digest,
                        len(raw),
                        now,
                    ),
                )
        return {
            "id": snapshot_id,
            "draft_id": draft_id,
            "label": label or "",
            "reason": reason or "",
            "sha256": digest,
            "size_bytes": len(raw),
            "compressed_size": len(blob),
            "created_at": now,
        }

    def list_snapshots(self, draft_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, draft_id, label, reason, doc_sha256, raw_size, "
                "length(doc_json_z) AS compressed_size, created_at "
                "FROM draft_snapshots WHERE draft_id = ? "
                "ORDER BY created_at DESC, rowid DESC",
                (draft_id,),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "draft_id": r["draft_id"],
                "label": r["label"],
                "reason": r["reason"],
                "sha256": r["doc_sha256"],
                "size_bytes": r["raw_size"],
                "compressed_size": r["compressed_size"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def restore_snapshot(
        self,
        snapshot_id: str,
        *,
        apply: bool = False,
        as_draft: bool = False,
    ) -> str | DraftDocument | None:
        """Return decompressed document JSON (or DraftDocument) for a snapshot.

        With ``apply=True`` the draft's current content is replaced by the
        snapshot (autosave-style update).  Returns ``None`` when the snapshot
        id does not exist; raises ``ValueError`` if the stored blob is corrupt.
        """
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM draft_snapshots WHERE id = ?", (snapshot_id,)
            ).fetchone()
            if not row:
                return None
            try:
                raw = zlib.decompress(bytes(row["doc_json_z"]))
                doc_json = raw.decode("utf-8")
                json.loads(doc_json)
            except Exception as exc:
                raise ValueError(f"Snapshot {snapshot_id} is corrupted") from exc
            if apply:
                draft = self._conn.execute(
                    "SELECT id, case_uid, title FROM drafts WHERE id = ?",
                    (row["draft_id"],),
                ).fetchone()
                if draft:
                    now = _now()
                    with self._conn:
                        self._conn.execute(
                            "UPDATE drafts SET doc_json = ?, schema_version = ?, "
                            "revision = revision + 1, dirty = 0, updated_at = ? "
                            "WHERE id = ?",
                            (
                                doc_json,
                                _doc_schema_version(doc_json),
                                now,
                                draft["id"],
                            ),
                        )
                        self._sync_sections(draft["id"], doc_json, now)
                        self._sync_draft_fts(
                            draft["id"], draft["case_uid"], draft["title"], doc_json
                        )
            if as_draft:
                return DraftDocument.from_json(doc_json)
            return doc_json

    # -- source documents --------------------------------------------
    _SOURCE_COLUMNS = (
        "id",
        "case_uid",
        "module",
        "native_id",
        "kind",
        "title",
        "issued",
        "path",
        "relative_path",
        "filename",
        "sha256",
        "size",
        "mtime",
        "pages",
        "status",
        "status_note",
    )

    _SOURCE_ALIASES = {
        "id": ("id", "doc_id", "document_id"),
        "case_uid": ("case_uid",),
        "module": ("module",),
        "native_id": ("native_id",),
        "kind": ("kind", "type", "doc_type"),
        "title": ("title", "label"),
        "issued": ("issued", "issue_date", "date"),
        "path": ("path", "file_path"),
        "relative_path": ("relative_path",),
        "filename": ("filename", "file_name", "name"),
        "sha256": ("sha256", "hash", "content_sha256"),
        "size": ("size", "file_size"),
        "mtime": ("mtime",),
        "pages": ("pages", "page_count"),
        "status": ("status",),
        "status_note": ("status_note", "note"),
    }

    def _source_row(
        self, row: sqlite3.Row, *, merge_meta: bool = False
    ) -> dict[str, Any]:
        data = dict(row)
        meta = _loads(data.get("meta_json"), {})
        if not isinstance(meta, dict):
            meta = {}
        data["meta"] = meta
        if merge_meta:
            for key, value in meta.items():
                data.setdefault(key, value)
        return data

    def get_source_document(self, doc_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM source_documents WHERE id = ?", (doc_id,)
            ).fetchone()
        return self._source_row(row) if row else None

    def upsert_source_document(self, record: dict[str, Any]) -> dict[str, Any]:
        """Insert/update a stable source-document record keyed by ``id``.

        Accepts either a dict of columns (with common aliases such as
        ``doc_id``/``document_id``, ``type``, ``issue_date``) plus optional
        ``meta`` dict; unknown keys are retained in ``meta_json``.  Fields not
        supplied on an update keep their existing values so a partial re-scan
        does not wipe metadata.  ``status`` defaults to ``"present"``.
        """
        if not isinstance(record, dict):
            raise TypeError("upsert_source_document expects a dict")
        rec = dict(record)
        doc_id = None
        for key in self._SOURCE_ALIASES["id"]:
            if rec.get(key):
                doc_id = str(rec[key])
                break
        if not doc_id:
            raise ValueError("source document record requires a stable 'id'")
        rec["id"] = doc_id

        with self._lock:
            existing_row = self._conn.execute(
                "SELECT * FROM source_documents WHERE id = ?", (doc_id,)
            ).fetchone()
            existing = self._source_row(existing_row) if existing_row else None
            now = _now()

            values: dict[str, Any] = {}
            for column in self._SOURCE_COLUMNS:
                supplied = False
                raw_value: Any = None
                for alias in self._SOURCE_ALIASES.get(column, (column,)):
                    if alias in rec and rec.get(alias) is not None:
                        raw_value = rec.get(alias)
                        supplied = True
                        break
                if supplied:
                    values[column] = raw_value
                elif existing is not None:
                    values[column] = existing.get(column)
                else:
                    defaults = {
                        "id": doc_id,
                        "case_uid": "",
                        "module": "",
                        "native_id": "",
                        "kind": "",
                        "title": "",
                        "issued": "",
                        "path": "",
                        "relative_path": "",
                        "filename": "",
                        "sha256": "",
                        "size": None,
                        "mtime": None,
                        "pages": None,
                        "status": "present",
                        "status_note": "",
                    }
                    values[column] = defaults.get(column)

            values["id"] = doc_id
            for text_col in (
                "case_uid",
                "module",
                "native_id",
                "kind",
                "title",
                "issued",
                "path",
                "relative_path",
                "filename",
                "sha256",
                "status",
                "status_note",
            ):
                if values.get(text_col) is None:
                    values[text_col] = "present" if text_col == "status" else ""
                else:
                    values[text_col] = str(values[text_col])
            if values["status"] not in ("present", "missing", "changed"):
                values["status"] = "present"
            for num_col, cast in (
                ("size", int),
                ("mtime", float),
                ("pages", int),
            ):
                raw_num = values.get(num_col)
                if raw_num is None or raw_num == "":
                    values[num_col] = None
                else:
                    try:
                        values[num_col] = cast(raw_num)
                    except (TypeError, ValueError):
                        values[num_col] = None

            meta: dict[str, Any] = {}
            if existing and isinstance(existing.get("meta"), dict):
                meta.update(existing["meta"])
            incoming_meta = rec.get("meta")
            if isinstance(incoming_meta, str):
                parsed_meta = _json_input(incoming_meta, {})
                if isinstance(parsed_meta, dict):
                    incoming_meta = parsed_meta
            if isinstance(incoming_meta, dict):
                meta.update(incoming_meta)
            elif "meta_json" in rec and rec.get("meta_json") is not None:
                parsed_meta = _json_input(rec.get("meta_json"), {})
                if isinstance(parsed_meta, dict):
                    meta.update(parsed_meta)
            known_keys = set(self._SOURCE_COLUMNS) | {"meta", "meta_json"}
            for alias_list in self._SOURCE_ALIASES.values():
                known_keys.update(alias_list)
            for key, value in rec.items():
                if key not in known_keys:
                    meta[key] = value
            meta_json = _dumps(meta, {})

            created_at = existing["created_at"] if existing else now
            cols = list(self._SOURCE_COLUMNS) + ["meta_json", "created_at", "updated_at"]
            params = [values[c] for c in self._SOURCE_COLUMNS] + [
                meta_json,
                created_at,
                now,
            ]
            placeholders = ", ".join("?" for _ in cols)
            updates = ", ".join(f"{c} = excluded.{c}" for c in cols if c != "id")
            with self._conn:
                self._conn.execute(
                    f"INSERT INTO source_documents ({', '.join(cols)}) "
                    f"VALUES ({placeholders}) ON CONFLICT(id) DO UPDATE SET {updates}",
                    params,
                )
        result = self.get_source_document(doc_id)
        assert result is not None
        return result

    def list_source_documents(
        self,
        case_uid: str | None = None,
        *,
        status: str | None = None,
        module: str | None = None,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM source_documents"
        clauses: list[str] = []
        params: list[Any] = []
        if case_uid is not None:
            clauses.append("case_uid = ?")
            params.append(case_uid)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        if module is not None:
            clauses.append("module = ?")
            params.append(module)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY case_uid ASC, title ASC, filename ASC, id ASC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [self._source_row(r) for r in rows]

    def delete_source_document(self, doc_id: str) -> bool:
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM document_fts WHERE doc_id = ?", (doc_id,)
            )
            cur = self._conn.execute(
                "DELETE FROM source_documents WHERE id = ?", (doc_id,)
            )
            return cur.rowcount > 0

    def _check_source_file(self, record: dict[str, Any]) -> tuple[str, str]:
        candidates = _source_path_candidates(record, self.base_dir)
        if not candidates:
            return "missing", "No file path recorded"
        expected_sha = str(record.get("sha256") or "").strip().lower()
        existing_file: Path | None = None
        for candidate in candidates:
            if candidate.exists():
                existing_file = candidate
                break
        if existing_file is None:
            return "missing", "File not found at recorded path"
        try:
            if not existing_file.is_file():
                return "changed", "Recorded path is not a regular file"
            digest = sha256_file(existing_file)
        except OSError:
            return "changed", "Recorded file could not be read"
        if digest is None:
            return "changed", "Recorded file could not be read"
        if expected_sha and digest != expected_sha:
            return "changed", "File checksum differs from recorded sha256"
        return "present", ""

    def mark_document_status(
        self,
        doc_id: str,
        status: str | None = None,
        *,
        note: str | None = None,
    ) -> str | None:
        """Verify and update availability of a source document.

        With no explicit ``status`` the recorded path/sha256 are checked on
        disk: absent path/file -> ``missing``; unreadable, non-file or changed
        checksum -> ``changed``; matching checksum (or no recorded hash) ->
        ``present``.  Returns the new status, or None for an unknown id.
        """
        if status is not None and status not in ("present", "missing", "changed"):
            raise ValueError(f"Invalid document status: {status!r}")
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM source_documents WHERE id = ?", (doc_id,)
            ).fetchone()
            if not row:
                return None
            record = self._source_row(row)
            if status is None:
                resolved, detected_note = self._check_source_file(record)
            else:
                resolved, detected_note = status, ""
            final_note = detected_note if note is None else note
            with self._conn:
                self._conn.execute(
                    "UPDATE source_documents SET status = ?, status_note = ?, "
                    "updated_at = ? WHERE id = ?",
                    (resolved, final_note, _now(), doc_id),
                )
        return resolved

    def refresh_source_document_statuses(
        self, case_uid: str | None = None
    ) -> dict[str, int]:
        counts = {"present": 0, "missing": 0, "changed": 0}
        docs = self.list_source_documents(case_uid)
        for doc in docs:
            status = self.mark_document_status(doc["id"])
            if status in counts:
                counts[status] += 1
        return counts

    def find_duplicates_by_sha256(
        self,
        sha256: str,
        *,
        case_uid: str | None = None,
        exclude_id: str | None = None,
    ) -> list[dict[str, Any]]:
        digest = (sha256 or "").strip().lower()
        if not digest:
            return []
        sql = "SELECT * FROM source_documents WHERE lower(sha256) = ?"
        params: list[Any] = [digest]
        if case_uid is not None:
            sql += " AND case_uid = ?"
            params.append(case_uid)
        if exclude_id is not None:
            sql += " AND id != ?"
            params.append(exclude_id)
        sql += " ORDER BY created_at ASC, id ASC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [self._source_row(r) for r in rows]

    # -- pages, chunks and FTS ---------------------------------------
    def _ensure_source_doc(self, doc_id: str) -> dict[str, Any]:
        row = self._conn.execute(
            "SELECT * FROM source_documents WHERE id = ?", (doc_id,)
        ).fetchone()
        if not row:
            raise ValueError(f"Unknown source document: {doc_id}")
        return self._source_row(row)

    def save_document_page(
        self,
        doc_id: str,
        page_number: int,
        *,
        text: str = "",
        width: float | None = None,
        height: float | None = None,
        text_source: str = "embedded",
        ocr_confidence: float | None = None,
        meta: dict[str, Any] | None = None,
        case_uid: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            doc = self._ensure_source_doc(doc_id)
            uid = case_uid if case_uid is not None else doc.get("case_uid", "")
            now = _now()
            with self._conn:
                self._conn.execute(
                    "INSERT INTO document_pages (doc_id, page_number, case_uid, "
                    "text, width, height, text_source, ocr_confidence, meta_json, "
                    "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(doc_id, page_number) DO UPDATE SET "
                    "case_uid = excluded.case_uid, text = excluded.text, "
                    "width = excluded.width, height = excluded.height, "
                    "text_source = excluded.text_source, "
                    "ocr_confidence = excluded.ocr_confidence, "
                    "meta_json = excluded.meta_json, updated_at = excluded.updated_at",
                    (
                        doc_id,
                        int(page_number),
                        uid or "",
                        "" if text is None else str(text),
                        width,
                        height,
                        text_source or "embedded",
                        ocr_confidence,
                        _dumps(meta or {}, {}),
                        now,
                        now,
                    ),
                )
        pages = self.list_document_pages(doc_id, page_number=int(page_number))
        return pages[0] if pages else {}

    def list_document_pages(
        self, doc_id: str, *, page_number: int | None = None
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM document_pages WHERE doc_id = ?"
        params: list[Any] = [doc_id]
        if page_number is not None:
            sql += " AND page_number = ?"
            params.append(int(page_number))
        sql += " ORDER BY page_number ASC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["meta"] = _loads(item.pop("meta_json", "{}"), {})
            out.append(item)
        return out

    @staticmethod
    def _normalize_chunk(chunk: dict[str, Any], doc_id: str, case_uid: str) -> dict[str, Any]:
        if not isinstance(chunk, dict):
            raise TypeError("document chunk must be a dict")
        chunk_id = chunk.get("chunk_id") or chunk.get("id") or new_id("chk")
        page_number = chunk.get("page_number", chunk.get("page", 0))
        paragraph_index = chunk.get(
            "paragraph_index", chunk.get("paragraph", chunk.get("block_index", 0))
        )
        char_start = chunk.get("char_start")
        char_end = chunk.get("char_end")
        bbox = chunk.get("bbox")
        if bbox is None:
            bbox_json = "[]"
        elif isinstance(bbox, str):
            try:
                json.loads(bbox)
                bbox_json = bbox
            except ValueError:
                bbox_json = _dumps(bbox, [])
        else:
            bbox_json = _dumps(bbox, [])
        meta = chunk.get("meta")
        if meta is None:
            meta = chunk.get("meta_json")
            meta = _json_input(meta, {})
        source = chunk.get("source") or chunk.get("text_source") or "embedded"
        return {
            "chunk_id": str(chunk_id),
            "doc_id": doc_id,
            "case_uid": chunk.get("case_uid") if chunk.get("case_uid") is not None else case_uid,
            "page_number": int(page_number or 0),
            "paragraph_index": int(paragraph_index or 0),
            "char_start": int(char_start) if char_start is not None else None,
            "char_end": int(char_end) if char_end is not None else None,
            "text": "" if chunk.get("text") is None else str(chunk.get("text")),
            "bbox_json": bbox_json,
            "source": str(source),
            "ocr_confidence": chunk.get("ocr_confidence"),
            "meta_json": _dumps(meta if isinstance(meta, dict) else {}, {}),
        }

    def _upsert_chunk_locked(self, values: dict[str, Any], now: str) -> None:
        existing = self._conn.execute(
            "SELECT created_at FROM document_chunks WHERE chunk_id = ?",
            (values["chunk_id"],),
        ).fetchone()
        created_at = existing["created_at"] if existing else now
        cols = (
            "chunk_id",
            "doc_id",
            "case_uid",
            "page_number",
            "paragraph_index",
            "char_start",
            "char_end",
            "text",
            "bbox_json",
            "source",
            "ocr_confidence",
            "meta_json",
            "created_at",
            "updated_at",
        )
        params = [values[c] for c in cols[:-2]] + [created_at, now]
        placeholders = ", ".join("?" for _ in cols)
        updates = ", ".join(f"{c} = excluded.{c}" for c in cols if c != "chunk_id")
        self._conn.execute(
            f"INSERT INTO document_chunks ({', '.join(cols)}) "
            f"VALUES ({placeholders}) ON CONFLICT(chunk_id) DO UPDATE SET {updates}",
            params,
        )
        self._conn.execute(
            "DELETE FROM document_fts WHERE chunk_id = ?", (values["chunk_id"],)
        )
        self._conn.execute(
            "INSERT INTO document_fts (chunk_id, doc_id, case_uid, page_number, "
            "paragraph_index, text) VALUES (?, ?, ?, ?, ?, ?)",
            (
                values["chunk_id"],
                values["doc_id"],
                values["case_uid"] or "",
                values["page_number"],
                values["paragraph_index"],
                values["text"],
            ),
        )

    def save_chunk(self, chunk: dict[str, Any] | None = None, **fields: Any) -> dict[str, Any]:
        """Insert/update one document chunk and its FTS row."""
        payload = dict(chunk or {})
        payload.update(fields)
        doc_id = str(payload.get("doc_id") or "")
        if not doc_id:
            raise ValueError("chunk requires doc_id")
        with self._lock:
            doc = self._ensure_source_doc(doc_id)
            case_uid = str(payload.get("case_uid") or doc.get("case_uid") or "")
            values = self._normalize_chunk(payload, doc_id, case_uid)
            now = _now()
            with self._conn:
                self._upsert_chunk_locked(values, now)
        results = self.list_document_chunks(
            doc_id, chunk_id=values["chunk_id"]
        )
        return results[0] if results else {}

    def index_document_chunks(
        self,
        doc_id: str,
        chunks: Iterable[dict[str, Any]],
        *,
        case_uid: str | None = None,
        replace: bool = True,
    ) -> list[dict[str, Any]]:
        """Index a page/paragraph chunk set for one source document."""
        with self._lock:
            doc = self._ensure_source_doc(doc_id)
            uid = case_uid if case_uid is not None else str(doc.get("case_uid") or "")
            now = _now()
            saved: list[dict[str, Any]] = []
            with self._conn:
                if replace:
                    self._conn.execute(
                        "DELETE FROM document_fts WHERE doc_id = ?", (doc_id,)
                    )
                    self._conn.execute(
                        "DELETE FROM document_chunks WHERE doc_id = ?", (doc_id,)
                    )
                for chunk in chunks or []:
                    values = self._normalize_chunk(chunk, doc_id, uid)
                    self._upsert_chunk_locked(values, now)
                    saved.append(values["chunk_id"])
        chunk_ids = set(saved)
        rows = self.list_document_chunks(doc_id)
        return [r for r in rows if r["chunk_id"] in chunk_ids]

    def list_document_chunks(
        self,
        doc_id: str | None = None,
        *,
        case_uid: str | None = None,
        page_number: int | None = None,
        chunk_id: str | None = None,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM document_chunks"
        clauses: list[str] = []
        params: list[Any] = []
        if doc_id is not None:
            clauses.append("doc_id = ?")
            params.append(doc_id)
        if case_uid is not None:
            clauses.append("case_uid = ?")
            params.append(case_uid)
        if page_number is not None:
            clauses.append("page_number = ?")
            params.append(int(page_number))
        if chunk_id is not None:
            clauses.append("chunk_id = ?")
            params.append(chunk_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY doc_id ASC, page_number ASC, paragraph_index ASC, chunk_id ASC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["bbox"] = _loads(item.pop("bbox_json", "[]"), [])
            item["meta"] = _loads(item.pop("meta_json", "{}"), {})
            out.append(item)
        return out

    def clear_document_chunks(self, doc_id: str) -> int:
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM document_fts WHERE doc_id = ?", (doc_id,)
            )
            cur = self._conn.execute(
                "DELETE FROM document_chunks WHERE doc_id = ?", (doc_id,)
            )
            return cur.rowcount

    def search_documents(
        self,
        query: str,
        *,
        case_uid: str | None = None,
        doc_ids: Iterable[str] | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Matter-scoped FTS5 search over indexed document chunks.

        Returns hits ordered best-first by ``bm25`` rank with keys:
        ``doc_id``, ``chunk_id``, ``case_uid``, ``page``, ``paragraph``,
        ``snippet``, ``bbox``, ``source``, ``ocr_confidence``, ``rank`` and
        ``ranking``.
        """
        match = _fts_match(query)
        if not match:
            return []
        id_list = [str(d) for d in (doc_ids or [])]
        sql = (
            "SELECT document_fts.chunk_id AS chunk_id, "
            "document_fts.doc_id AS doc_id, "
            "document_fts.case_uid AS case_uid, "
            "document_fts.page_number AS page_number, "
            "document_fts.paragraph_index AS paragraph_index, "
            "snippet(document_fts, 5, '[', ']', '...', 12) AS snippet, "
            "bm25(document_fts) AS rank, "
            "c.bbox_json AS bbox_json, c.source AS source, "
            "c.ocr_confidence AS ocr_confidence, c.text AS text "
            "FROM document_fts "
            "LEFT JOIN document_chunks c ON c.chunk_id = document_fts.chunk_id "
            "WHERE document_fts MATCH ?"
        )
        params: list[Any] = [match]
        if case_uid is not None:
            sql += " AND document_fts.case_uid = ?"
            params.append(case_uid)
        if id_list:
            marks = ", ".join("?" for _ in id_list)
            sql += f" AND document_fts.doc_id IN ({marks})"
            params.extend(id_list)
        sql += (
            " ORDER BY rank ASC, document_fts.doc_id ASC, "
            "document_fts.page_number ASC, document_fts.paragraph_index ASC "
            "LIMIT ?"
        )
        params.append(max(1, int(limit)))
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        hits: list[dict[str, Any]] = []
        for row in rows:
            rank = float(row["rank"]) if row["rank"] is not None else 0.0
            hits.append(
                {
                    "doc_id": row["doc_id"],
                    "chunk_id": row["chunk_id"],
                    "case_uid": row["case_uid"],
                    "page": int(row["page_number"] or 0),
                    "paragraph": int(row["paragraph_index"] or 0),
                    "snippet": row["snippet"] or "",
                    "bbox": _loads(row["bbox_json"], []),
                    "source": row["source"] or "",
                    "ocr_confidence": row["ocr_confidence"],
                    "rank": rank,
                    "ranking": rank,
                    "text": row["text"] or "",
                }
            )
        return hits

    def search_drafts(
        self,
        query: str,
        *,
        case_uid: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        match = _fts_match(query)
        if not match:
            return []
        sql = (
            "SELECT draft_fts.draft_id AS draft_id, "
            "draft_fts.case_uid AS case_uid, draft_fts.title AS title, "
            "snippet(draft_fts, 3, '[', ']', '...', 12) AS snippet, "
            "bm25(draft_fts) AS rank, d.module AS module, "
            "d.updated_at AS updated_at "
            "FROM draft_fts JOIN drafts d ON d.id = draft_fts.draft_id "
            "WHERE draft_fts MATCH ?"
        )
        params: list[Any] = [match]
        if case_uid is not None:
            sql += " AND draft_fts.case_uid = ?"
            params.append(case_uid)
        sql += " ORDER BY rank ASC, d.updated_at DESC LIMIT ?"
        params.append(max(1, int(limit)))
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        hits: list[dict[str, Any]] = []
        for row in rows:
            rank = float(row["rank"]) if row["rank"] is not None else 0.0
            hits.append(
                {
                    "draft_id": row["draft_id"],
                    "case_uid": row["case_uid"],
                    "title": row["title"],
                    "snippet": row["snippet"] or "",
                    "rank": rank,
                    "ranking": rank,
                    "module": row["module"],
                    "updated_at": row["updated_at"],
                }
            )
        return hits

    # -- audit and consent -------------------------------------------
    def record_action_audit(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Record a generic action-audit row from a flexible dict."""
        if not isinstance(entry, dict):
            raise TypeError("record_action_audit expects a dict")
        action = entry.get("action")
        if not action:
            raise ValueError("action audit entry requires 'action'")
        audit_id = str(entry.get("id") or new_id("audit"))
        now = str(entry.get("created_at") or _now())
        detail = entry.get("detail", entry.get("details"))
        meta = entry.get("meta")
        if meta is None:
            meta = entry.get("meta_json")
            meta = _json_input(meta, {})
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO action_audit (id, case_uid, draft_id, actor, action, "
                    "target_type, target_id, detail_json, meta_json, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        audit_id,
                        str(entry.get("case_uid") or ""),
                        entry.get("draft_id"),
                        str(entry.get("actor") or "user"),
                        str(action),
                        str(entry.get("target_type") or ""),
                        str(entry.get("target_id") or ""),
                        _dumps(detail, {}),
                        _dumps(meta if isinstance(meta, dict) else {}, {}),
                        now,
                    ),
                )
            row = self._conn.execute(
                "SELECT * FROM action_audit WHERE id = ?", (audit_id,)
            ).fetchone()
        return self._action_row(row) if row else {}

    @staticmethod
    def _action_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["detail"] = _loads(data.pop("detail_json", "{}"), {})
        data["meta"] = _loads(data.pop("meta_json", "{}"), {})
        return data

    def record_action(
        self,
        action: str,
        *,
        case_uid: str | None = None,
        draft_id: str | None = None,
        actor: str = "user",
        target_type: str = "",
        target_id: str = "",
        detail: Any = None,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Convenience wrapper around ``record_action_audit``."""
        return self.record_action_audit(
            {
                "action": action,
                "case_uid": case_uid or "",
                "draft_id": draft_id,
                "actor": actor,
                "target_type": target_type,
                "target_id": target_id,
                "detail": detail,
                "meta": meta or {},
            }
        )

    def list_action_audit(
        self,
        *,
        case_uid: str | None = None,
        draft_id: str | None = None,
        action: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM action_audit"
        clauses: list[str] = []
        params: list[Any] = []
        if case_uid is not None:
            clauses.append("case_uid = ?")
            params.append(case_uid)
        if draft_id is not None:
            clauses.append("draft_id = ?")
            params.append(draft_id)
        if action is not None:
            clauses.append("action = ?")
            params.append(action)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
        params.append(max(1, int(limit)))
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [self._action_row(r) for r in rows]

    def record_ai_audit(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Record an AI call/consent audit row from a flexible dict."""
        if not isinstance(entry, dict):
            raise TypeError("record_ai_audit expects a dict")
        audit_id = str(entry.get("id") or new_id("aiaudit"))
        now = str(entry.get("created_at") or _now())
        request = _json_input(
            entry.get("request", entry.get("request_json")), {}
        )
        response = _json_input(
            entry.get("response", entry.get("response_json")), {}
        )
        citations = _json_input(
            entry.get("citations", entry.get("citations_json")), []
        )
        chunk_ids = _json_input(
            entry.get("chunk_ids", entry.get("chunk_ids_json")), []
        )
        meta = entry.get("meta")
        if meta is None:
            meta = entry.get("meta_json")
            meta = _json_input(meta, {})
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO ai_audit_log (id, case_uid, draft_id, provider, "
                    "model, purpose, status, consent_id, request_json, "
                    "response_json, citations_json, chunk_ids_json, duration_ms, "
                    "meta_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        audit_id,
                        str(entry.get("case_uid") or ""),
                        entry.get("draft_id"),
                        str(entry.get("provider") or ""),
                        str(entry.get("model") or ""),
                        str(entry.get("purpose") or ""),
                        str(entry.get("status") or ""),
                        entry.get("consent_id"),
                        _dumps(request, {}),
                        _dumps(response, {}),
                        _dumps(citations, []),
                        _dumps(chunk_ids, []),
                        entry.get("duration_ms"),
                        _dumps(meta if isinstance(meta, dict) else {}, {}),
                        now,
                    ),
                )
            row = self._conn.execute(
                "SELECT * FROM ai_audit_log WHERE id = ?", (audit_id,)
            ).fetchone()
        return self._ai_audit_row(row) if row else {}

    @staticmethod
    def _ai_audit_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["request"] = _loads(data.pop("request_json", "{}"), {})
        data["response"] = _loads(data.pop("response_json", "{}"), {})
        data["citations"] = _loads(data.pop("citations_json", "[]"), [])
        data["chunk_ids"] = _loads(data.pop("chunk_ids_json", "[]"), [])
        data["meta"] = _loads(data.pop("meta_json", "{}"), {})
        return data

    def list_ai_audit(
        self,
        *,
        case_uid: str | None = None,
        draft_id: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM ai_audit_log"
        clauses: list[str] = []
        params: list[Any] = []
        if case_uid is not None:
            clauses.append("case_uid = ?")
            params.append(case_uid)
        if draft_id is not None:
            clauses.append("draft_id = ?")
            params.append(draft_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
        params.append(max(1, int(limit)))
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [self._ai_audit_row(r) for r in rows]

    @staticmethod
    def _consent_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["granted"] = bool(data.get("granted"))
        data["meta"] = _loads(data.pop("meta_json", "{}"), {})
        return data

    def record_matter_consent(
        self,
        case_uid: str,
        *,
        provider: str = "cloud",
        granted: bool = True,
        scope: str = "drafting_ai",
        note: str = "",
        meta: dict[str, Any] | None = None,
        consent_id: str | None = None,
    ) -> dict[str, Any]:
        """Record per-matter consent (or revocation) for a provider/scope."""
        if not case_uid:
            raise ValueError("case_uid is required for matter consent")
        cid = consent_id or new_id("consent")
        now = _now()
        granted_int = 1 if granted else 0
        granted_at = now if granted else None
        revoked_at = None if granted else now
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO matter_consents (id, case_uid, provider, scope, "
                "granted, note, granted_at, revoked_at, meta_json, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    cid,
                    str(case_uid),
                    provider or "cloud",
                    scope or "drafting_ai",
                    granted_int,
                    note or "",
                    granted_at,
                    revoked_at,
                    _dumps(meta or {}, {}),
                    now,
                    now,
                ),
            )
        return self.get_matter_consent(cid)

    def get_matter_consent(self, consent_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM matter_consents WHERE id = ?", (consent_id,)
            ).fetchone()
        return self._consent_row(row) if row else None

    def get_active_matter_consent(
        self,
        case_uid: str,
        *,
        provider: str | None = None,
        scope: str | None = None,
    ) -> dict[str, Any] | None:
        sql = (
            "SELECT * FROM matter_consents WHERE case_uid = ? "
            "AND granted = 1 AND revoked_at IS NULL"
        )
        params: list[Any] = [case_uid]
        if provider is not None:
            sql += " AND provider = ?"
            params.append(provider)
        if scope is not None:
            sql += " AND scope = ?"
            params.append(scope)
        sql += " ORDER BY created_at DESC, rowid DESC LIMIT 1"
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
        return self._consent_row(row) if row else None

    def revoke_matter_consent(self, consent_id: str) -> bool:
        now = _now()
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE matter_consents SET granted = 0, revoked_at = ?, "
                "updated_at = ? WHERE id = ?",
                (now, now, consent_id),
            )
            return cur.rowcount > 0

    def list_matter_consents(
        self, case_uid: str | None = None
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM matter_consents"
        params: list[Any] = []
        if case_uid is not None:
            sql += " WHERE case_uid = ?"
            params.append(case_uid)
        sql += " ORDER BY created_at DESC, rowid DESC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [self._consent_row(r) for r in rows]

    # -- templates ----------------------------------------------------
    @staticmethod
    def _template_row(row: sqlite3.Row) -> dict[str, Any]:
        template = _json_input(row["doc_json"], {})
        if not isinstance(template, dict):
            template = {}
        meta = _loads(row["meta_json"], {})
        if not isinstance(meta, dict):
            meta = {}
        return {
            "id": row["id"],
            "name": row["name"],
            "description": row["description"],
            "template": template,
            "meta": meta,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def save_template(self, record: dict[str, Any]) -> dict[str, Any]:
        """Insert/update a custom template record in the ``templates`` table."""
        if not isinstance(record, dict):
            raise TypeError("save_template expects a dict")
        template_id = str(record.get("id") or new_id("tpl"))
        name = str(record.get("name") or "")
        description = str(record.get("description") or "")
        template = record.get("template")
        if template is None:
            template = record.get("doc", record.get("doc_json", {}))
        if isinstance(template, str):
            template = _json_input(template, {})
        if not isinstance(template, dict):
            template = {}
        if not name:
            name = str(template.get("name") or "")
        if not description:
            description = str(template.get("description") or "")
        meta = record.get("meta")
        if meta is None:
            meta = record.get("meta_json", {})
        if isinstance(meta, str):
            meta = _json_input(meta, {})
        if not isinstance(meta, dict):
            meta = {}
        doc_json = _dumps(template, {})
        meta_json = _dumps(meta, {})
        now = _now()
        with self._lock:
            existing = self._conn.execute(
                "SELECT created_at FROM templates WHERE id = ?", (template_id,)
            ).fetchone()
            created_at = existing["created_at"] if existing else now
            with self._conn:
                self._conn.execute(
                    "INSERT INTO templates (id, name, description, doc_json, "
                    "meta_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(id) DO UPDATE SET name = excluded.name, "
                    "description = excluded.description, doc_json = excluded.doc_json, "
                    "meta_json = excluded.meta_json, updated_at = excluded.updated_at",
                    (template_id, name, description, doc_json, meta_json,
                     created_at, now),
                )
        result = self.get_template(template_id)
        assert result is not None
        return result

    def get_template(self, template_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM templates WHERE id = ?", (template_id,)
            ).fetchone()
        return self._template_row(row) if row else None

    def list_templates(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM templates ORDER BY name COLLATE NOCASE ASC, id ASC"
            ).fetchall()
        return [self._template_row(r) for r in rows]

    def delete_template(self, template_id: str) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "DELETE FROM templates WHERE id = ?", (template_id,)
            )
            return cur.rowcount > 0

    # -- precedent / grounds library -----------------------------------
    @staticmethod
    def _precedent_row(row: sqlite3.Row) -> dict[str, Any]:
        meta = _loads(row["meta_json"], {})
        if not isinstance(meta, dict):
            meta = {}
        data = dict(meta)
        data.update({
            "id": row["id"],
            "title": row["title"] or meta.get("title") or "",
            "text": row["text"] or meta.get("text") or "",
            "court": row["court"] or meta.get("court") or "",
            "citation": row["citation"] or meta.get("citation") or "",
            "meta": dict(meta),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        })
        data.setdefault("kind", "ground")
        data.setdefault("tags", [])
        data.setdefault("approved", False)
        data.setdefault("rating", 0)
        data.setdefault("usage_count", 0)
        return data

    def save_precedent_item(self, record: dict[str, Any]) -> dict[str, Any]:
        """Insert/update one precedent-library item (metadata kept in meta_json)."""
        if not isinstance(record, dict):
            raise TypeError("save_precedent_item expects a dict")
        item_id = str(record.get("id") or new_id("prec"))
        title = str(record.get("title") or "")
        text = str(record.get("text") or "")
        court = str(record.get("court") or "")
        citation = str(record.get("citation") or "")
        meta = dict(record.get("meta") or {})
        for key, value in record.items():
            if key in ("id", "title", "text", "court", "citation", "meta",
                       "created_at", "updated_at"):
                continue
            meta[key] = value
        meta["title"] = title
        meta["text"] = text
        meta.setdefault("kind", record.get("kind", "ground"))
        meta.setdefault("tags", list(record.get("tags") or []))
        meta.setdefault("approved", bool(record.get("approved", False)))
        meta.setdefault("rating", record.get("rating", 0) or 0)
        meta.setdefault("usage_count", record.get("usage_count", 0) or 0)
        now = _now()
        with self._lock:
            existing = self._conn.execute(
                "SELECT created_at FROM precedent_items WHERE id = ?",
                (item_id,),
            ).fetchone()
            created_at = existing["created_at"] if existing else now
            with self._conn:
                self._conn.execute(
                    "INSERT INTO precedent_items (id, title, court, citation, "
                    "text, meta_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(id) DO UPDATE SET title = excluded.title, "
                    "court = excluded.court, citation = excluded.citation, "
                    "text = excluded.text, meta_json = excluded.meta_json, "
                    "updated_at = excluded.updated_at",
                    (item_id, title, court, citation, text,
                     _dumps(meta, {}), created_at, now),
                )
        result = self.get_precedent_item(item_id)
        assert result is not None
        return result

    def get_precedent_item(self, item_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM precedent_items WHERE id = ?", (item_id,)
            ).fetchone()
        return self._precedent_row(row) if row else None

    def list_precedent_items(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM precedent_items ORDER BY updated_at DESC, id DESC"
            ).fetchall()
        return [self._precedent_row(r) for r in rows]

    def delete_precedent_item(self, item_id: str) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "DELETE FROM precedent_items WHERE id = ?", (item_id,)
            )
            return cur.rowcount > 0
