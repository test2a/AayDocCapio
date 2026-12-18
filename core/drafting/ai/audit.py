"""AI audit log and per-matter cloud consent helpers (F-131 Phase 0).

The audit entry has a fixed allowlist of fields. Unknown keys (including any
``api_key`` passed by accident) are dropped, nested containers are filtered,
and string values are redacted with :func:`providers.redact_secret_text` plus
any supplied profile secret. Nothing here imports Qt or the vault.

SQLite helpers accept either a ``sqlite3.Connection`` or a path and create the
``ai_audit_log`` / ``matter_consents`` tables with ``CREATE TABLE IF NOT
EXISTS`` so they compose with the later drafting store.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from .providers import redact_secret_text

AUDIT_ENTRY_FIELDS = (
    "timestamp",
    "provider",
    "model",
    "profile_id",
    "profile_name",
    "matter_id",
    "document_ids",
    "document_hashes",
    "chunk_ids",
    "selection",
    "citations",
    "consent",
    "user_action",
    "approval",
    "latency_ms",
    "tokens",
    "offline",
    "error",
)

_ALLOWED_CITATION_FIELDS = (
    "chunk_id",
    "doc_id",
    "page",
    "paragraph",
    "quote",
    "bbox",
)
_ALLOWED_SELECTION_FIELDS = {
    "query",
    "selected_doc_ids",
    "max_chars",
    "strategy",
    "ranker",
    "filters",
    "top_k",
    "chunk_ids",
    "doc_ids",
    "scores",
    "candidate_count",
    "returned_count",
}
_DENY_KEY_PARTS = (
    "api_key",
    "apikey",
    "secret",
    "password",
    "authorization",
    "x-api-key",
    "credential",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_denied_key(key: Any) -> bool:
    lowered = str(key).strip().lower()
    if lowered in ("key", "auth", "token"):
        return True
    return any(part in lowered for part in _DENY_KEY_PARTS)


def _clean_str(value: Any, secret: Optional[str]) -> str:
    return redact_secret_text("" if value is None else str(value), [secret] if secret else ())


def _json_safe(value: Any, secret: Optional[str] = None) -> Any:
    if isinstance(value, Mapping):
        out = {}
        for k, v in value.items():
            if _is_denied_key(k):
                continue
            out[str(k)] = _json_safe(v, secret)
        return out
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v, secret) for v in value]
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return value
    return _clean_str(value, secret)


def _sanitize_selection(selection: Any, secret: Optional[str]) -> dict:
    if not isinstance(selection, Mapping):
        return {}
    out: dict = {}
    for key in _ALLOWED_SELECTION_FIELDS:
        if key in selection:
            out[key] = _json_safe(selection[key], secret)
    return out


def _citation_dict(citation: Any, secret: Optional[str]) -> dict:
    if hasattr(citation, "to_dict") and callable(citation.to_dict):
        raw = citation.to_dict()
    elif isinstance(citation, Mapping):
        raw = dict(citation)
    else:
        raw = {"chunk_id": str(citation)}
    out: dict = {}
    for key in _ALLOWED_CITATION_FIELDS:
        if key in raw:
            out[key] = _json_safe(raw[key], secret)
    return out


def _normalise_tokens(*sources: Any) -> dict:
    usage: Mapping[str, Any] = {}
    for source in sources:
        if source is None:
            continue
        if isinstance(source, Mapping):
            usage = source
            break
        candidate = getattr(source, "usage", None)
        if isinstance(candidate, Mapping):
            usage = candidate
            break
    out = {"prompt_tokens": None, "completion_tokens": None, "total_tokens": None}
    for key in out:
        val = usage.get(key)
        if val is not None and not isinstance(val, bool):
            try:
                out[key] = int(val)
            except (TypeError, ValueError):
                out[key] = None
    if (
        out["total_tokens"] is None
        and out["prompt_tokens"] is not None
        and out["completion_tokens"] is not None
    ):
        out["total_tokens"] = out["prompt_tokens"] + out["completion_tokens"]
    return out


def make_audit_entry(
    *,
    provider: str = "",
    model: str = "",
    profile_id: str = "",
    profile_name: str = "",
    matter_id: str = "",
    document_ids: Iterable[Any] = (),
    document_hashes: Optional[Mapping[str, str]] = None,
    chunk_ids: Iterable[Any] = (),
    chunks: Iterable[Any] = (),
    selection: Optional[Mapping[str, Any]] = None,
    citations: Iterable[Any] = (),
    consent: bool = False,
    user_action: str = "",
    approval: Optional[str] = None,
    timestamp: Optional[str] = None,
    latency_ms: Optional[float] = None,
    tokens: Optional[Mapping[str, Any]] = None,
    usage: Optional[Mapping[str, Any]] = None,
    offline: bool = False,
    error: Optional[str] = None,
    profile: Any = None,
    response: Any = None,
) -> dict:
    """Create a timestamped audit entry containing only allowlisted fields.

    ``profile`` / ``response`` are optional conveniences; if passed, their
    non-secret identifiers fill in blanks and any ``profile.api_key`` is
    scrubbed from every string value. An API key can never become a field.
    """
    secret = getattr(profile, "api_key", None) if profile is not None else None

    if profile is not None:
        provider = provider or str(getattr(profile, "kind", "") or "")
        profile_id = profile_id or str(getattr(profile, "id", "") or "")
        profile_name = profile_name or str(getattr(profile, "name", "") or "")
        model = model or str(getattr(profile, "model", "") or "")
        if not offline:
            offline = bool(getattr(profile, "offline", False))
    if response is not None:
        model = model or str(getattr(response, "model", "") or "")
        if latency_ms is None:
            latency_ms = getattr(response, "latency_ms", None)
        if getattr(response, "streamed", False) and not user_action:
            user_action = "chat_stream"

    ids: list[str] = []
    hashes: dict[str, str] = {}
    for item in document_ids or ():
        if isinstance(item, Mapping):
            doc_id = item.get("doc_id") or item.get("id") or ""
            if doc_id not in (None, ""):
                ids.append(str(doc_id))
            digest = item.get("sha256") or item.get("hash")
            if doc_id not in (None, "") and digest:
                hashes[str(doc_id)] = _clean_str(digest, secret)
        elif item is not None:
            ids.append(str(item))
    if document_hashes:
        for doc_id, digest in document_hashes.items():
            if doc_id is not None and digest is not None:
                hashes[str(doc_id)] = _clean_str(digest, secret)
    ids = list(dict.fromkeys(ids))

    retrieved_chunk_ids: list[str] = []
    for item in chunk_ids or ():
        if item is not None:
            retrieved_chunk_ids.append(str(item))
    for chunk in chunks or ():
        if isinstance(chunk, Mapping):
            cid = chunk.get("chunk_id") or chunk.get("id")
        else:
            cid = getattr(chunk, "chunk_id", None)
        if cid not in (None, ""):
            retrieved_chunk_ids.append(str(cid))
    retrieved_chunk_ids = list(dict.fromkeys(retrieved_chunk_ids))

    citation_list = [_citation_dict(c, secret) for c in (citations or ())]
    token_info = _normalise_tokens(tokens, usage, response)

    try:
        latency_value = float(latency_ms) if latency_ms is not None else None
    except (TypeError, ValueError):
        latency_value = None

    entry = {
        "timestamp": _clean_str(timestamp or _now_iso(), secret),
        "provider": _clean_str(provider, secret),
        "model": _clean_str(model, secret),
        "profile_id": _clean_str(profile_id, secret),
        "profile_name": _clean_str(profile_name, secret),
        "matter_id": _clean_str(matter_id, secret),
        "document_ids": [_clean_str(d, secret) for d in ids],
        "document_hashes": {str(k): _clean_str(v, secret) for k, v in hashes.items()},
        "chunk_ids": [_clean_str(c, secret) for c in retrieved_chunk_ids],
        "selection": _sanitize_selection(selection, secret),
        "citations": citation_list,
        "consent": bool(consent),
        "user_action": _clean_str(user_action, secret),
        "approval": _clean_str(approval, secret) if approval is not None else None,
        "latency_ms": latency_value,
        "tokens": token_info,
        "offline": bool(offline),
        "error": _clean_str(error, secret) if error is not None else None,
    }
    # Belt-and-braces: rebuild strictly in allowlist order after final scrub.
    final = {key: _json_safe(entry[key], secret) for key in AUDIT_ENTRY_FIELDS}
    return final


def _coerce_entry(entry: Mapping[str, Any]) -> dict:
    if not isinstance(entry, Mapping):
        raise TypeError("audit entry must be a mapping")
    tokens = entry.get("tokens") if isinstance(entry.get("tokens"), Mapping) else {}
    return make_audit_entry(
        provider=entry.get("provider", ""),
        model=entry.get("model", ""),
        profile_id=entry.get("profile_id", ""),
        profile_name=entry.get("profile_name", ""),
        matter_id=entry.get("matter_id", ""),
        document_ids=entry.get("document_ids") or (),
        document_hashes=entry.get("document_hashes") or {},
        chunk_ids=entry.get("chunk_ids") or (),
        selection=entry.get("selection") or {},
        citations=entry.get("citations") or (),
        consent=bool(entry.get("consent", False)),
        user_action=entry.get("user_action", ""),
        approval=entry.get("approval"),
        timestamp=entry.get("timestamp") or None,
        latency_ms=entry.get("latency_ms"),
        tokens=tokens,
        offline=bool(entry.get("offline", False)),
        error=entry.get("error"),
    )


_AI_AUDIT_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS ai_audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    profile_id TEXT NOT NULL DEFAULT '',
    profile_name TEXT NOT NULL DEFAULT '',
    matter_id TEXT NOT NULL DEFAULT '',
    document_ids TEXT NOT NULL DEFAULT '[]',
    document_hashes TEXT NOT NULL DEFAULT '{}',
    chunk_ids TEXT NOT NULL DEFAULT '[]',
    selection TEXT NOT NULL DEFAULT '{}',
    citations TEXT NOT NULL DEFAULT '[]',
    consent INTEGER NOT NULL DEFAULT 0,
    user_action TEXT NOT NULL DEFAULT '',
    approval TEXT,
    latency_ms REAL,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    total_tokens INTEGER,
    offline INTEGER NOT NULL DEFAULT 0,
    error TEXT
)
"""

_MATTER_CONSENTS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS matter_consents (
    matter_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    cloud_allowed INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (matter_id, scope)
)
"""


def _connect(db_path_or_conn: Any) -> tuple[sqlite3.Connection, bool]:
    if isinstance(db_path_or_conn, sqlite3.Connection):
        return db_path_or_conn, False
    raw = str(db_path_or_conn)
    if raw != ":memory:":
        path = Path(db_path_or_conn)
        if path.parent and str(path.parent) not in ("", "."):
            path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path))
    else:
        conn = sqlite3.connect(":memory:")
    return conn, True


def _ensure_audit_table(conn: sqlite3.Connection) -> None:
    conn.execute(_AI_AUDIT_TABLE_SQL)


def _ensure_consent_table(conn: sqlite3.Connection) -> None:
    conn.execute(_MATTER_CONSENTS_TABLE_SQL)


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _rows_to_dicts(cursor: sqlite3.Cursor) -> list[dict]:
    columns = [desc[0] for desc in (cursor.description or [])]
    rows: list[dict] = []
    for row in cursor.fetchall():
        if isinstance(row, sqlite3.Row):
            rows.append({key: row[key] for key in row.keys()})
        else:
            rows.append(dict(zip(columns, row)))
    return rows


def record_ai_audit(db_path_or_conn: Any, entry: Mapping[str, Any]) -> int:
    """Insert an audit entry and return its row id.

    Accepts a sqlite3 connection or a file path. The entry is re-filtered
    through the allowlist before writing, so secret fields cannot be stored.
    """
    safe = _coerce_entry(entry)
    tokens = safe.get("tokens") or {}
    conn, owned = _connect(db_path_or_conn)
    try:
        _ensure_audit_table(conn)
        cursor = conn.execute(
            """
            INSERT INTO ai_audit_log (
                timestamp, provider, model, profile_id, profile_name, matter_id,
                document_ids, document_hashes, chunk_ids, selection, citations,
                consent, user_action, approval, latency_ms,
                prompt_tokens, completion_tokens, total_tokens, offline, error
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                safe["timestamp"],
                safe["provider"],
                safe["model"],
                safe["profile_id"],
                safe["profile_name"],
                safe["matter_id"],
                _json_dump(safe["document_ids"]),
                _json_dump(safe["document_hashes"]),
                _json_dump(safe["chunk_ids"]),
                _json_dump(safe["selection"]),
                _json_dump(safe["citations"]),
                1 if safe["consent"] else 0,
                safe["user_action"],
                safe["approval"],
                safe["latency_ms"],
                tokens.get("prompt_tokens"),
                tokens.get("completion_tokens"),
                tokens.get("total_tokens"),
                1 if safe["offline"] else 0,
                safe["error"],
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)
    finally:
        if owned:
            conn.close()


def _row_to_entry(row: Mapping[str, Any]) -> dict:
    def parse(field_name: str, default: Any) -> Any:
        raw = row.get(field_name)
        if raw is None:
            return default
        if isinstance(raw, (dict, list)):
            return raw
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return default

    return {
        "id": row.get("id"),
        "timestamp": row.get("timestamp") or "",
        "provider": row.get("provider") or "",
        "model": row.get("model") or "",
        "profile_id": row.get("profile_id") or "",
        "profile_name": row.get("profile_name") or "",
        "matter_id": row.get("matter_id") or "",
        "document_ids": parse("document_ids", []),
        "document_hashes": parse("document_hashes", {}),
        "chunk_ids": parse("chunk_ids", []),
        "selection": parse("selection", {}),
        "citations": parse("citations", []),
        "consent": bool(row.get("consent")),
        "user_action": row.get("user_action") or "",
        "approval": row.get("approval"),
        "latency_ms": row.get("latency_ms"),
        "tokens": {
            "prompt_tokens": row.get("prompt_tokens"),
            "completion_tokens": row.get("completion_tokens"),
            "total_tokens": row.get("total_tokens"),
        },
        "offline": bool(row.get("offline")),
        "error": row.get("error"),
    }


def list_ai_audit(
    db_path_or_conn: Any,
    *,
    limit: int = 100,
    offset: int = 0,
    matter_id: Optional[str] = None,
    provider: Optional[str] = None,
) -> list[dict]:
    """Read audit entries oldest-first with optional filters."""
    conn, owned = _connect(db_path_or_conn)
    try:
        _ensure_audit_table(conn)
        clauses: list[str] = []
        params: list[Any] = []
        if matter_id is not None:
            clauses.append("matter_id = ?")
            params.append(str(matter_id))
        if provider is not None:
            clauses.append("provider = ?")
            params.append(str(provider))
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        safe_limit = max(0, int(limit))
        safe_offset = max(0, int(offset))
        cursor = conn.execute(
            f"SELECT * FROM ai_audit_log{where} ORDER BY id ASC LIMIT ? OFFSET ?",
            [*params, safe_limit, safe_offset],
        )
        rows = _rows_to_dicts(cursor)
        return [_row_to_entry(row) for row in rows]
    finally:
        if owned:
            conn.close()


@dataclass
class MatterConsent:
    """Per-matter cloud-processing consent, optionally scoped to a provider."""

    matter_id: str
    cloud_allowed: bool
    scope: str = "*"
    timestamp: str = ""
    note: str = ""

    def __post_init__(self) -> None:
        self.matter_id = str(self.matter_id)
        self.cloud_allowed = bool(self.cloud_allowed)
        self.scope = str(self.scope or "*")
        if not self.timestamp:
            self.timestamp = _now_iso()
        self.note = str(self.note or "")

    def to_dict(self) -> dict:
        return {
            "matter_id": self.matter_id,
            "cloud_allowed": self.cloud_allowed,
            "scope": self.scope,
            "timestamp": self.timestamp,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "MatterConsent":
        if not isinstance(data, Mapping):
            raise TypeError("MatterConsent.from_dict expects a mapping")
        allowed = data.get("cloud_allowed", data.get("allowed", data.get("consent", False)))
        return cls(
            matter_id=str(data.get("matter_id", "")),
            cloud_allowed=bool(allowed),
            scope=str(data.get("scope") or "*"),
            timestamp=str(data.get("timestamp") or ""),
            note=str(data.get("note") or ""),
        )


def make_consent_record(
    matter_id: str,
    *,
    cloud_allowed: bool = True,
    scope: Optional[str] = None,
    provider: Optional[str] = None,
    timestamp: Optional[str] = None,
    note: str = "",
) -> MatterConsent:
    chosen_scope = scope if scope not in (None, "") else (provider or "*")
    return MatterConsent(
        matter_id=str(matter_id),
        cloud_allowed=bool(cloud_allowed),
        scope=str(chosen_scope),
        timestamp=timestamp or _now_iso(),
        note=str(note or ""),
    )


def _scope_matches(scope: str, provider: Optional[str]) -> bool:
    if provider is None:
        return scope in ("*", "")
    return scope in (str(provider), "*", "")


def has_cloud_consent(
    consents: Any,
    matter_id: str,
    provider: Optional[str] = None,
) -> bool:
    """Check consent records; accepts an iterable or a sqlite path/connection.

    For a given matter, matching records (scope equal to *provider* or wildcard
    ``*``; when *provider* is None only wildcard/general scope matches) are
    ordered by timestamp and the latest record wins. No record means False.
    """
    if isinstance(consents, (str, Path, sqlite3.Connection)):
        return check_consent(consents, matter_id, provider=provider)
    if isinstance(consents, (MatterConsent, Mapping)):
        items: Iterable[Any] = [consents]
    else:
        items = consents or ()
    matching: list[tuple[str, int, bool]] = []
    for index, item in enumerate(items):
        if isinstance(item, MatterConsent):
            record = item
        elif isinstance(item, Mapping):
            record = MatterConsent.from_dict(item)
        else:
            continue
        if record.matter_id != str(matter_id):
            continue
        if not _scope_matches(record.scope, provider):
            continue
        if provider is None and record.scope not in ("*", ""):
            continue
        matching.append((record.timestamp, index, record.cloud_allowed))
    if not matching:
        return False
    matching.sort(key=lambda row: (row[0], row[1]))
    return bool(matching[-1][2])


def record_consent(
    db_path_or_conn: Any,
    matter_id: str,
    *,
    cloud_allowed: bool = True,
    scope: Optional[str] = None,
    provider: Optional[str] = None,
    timestamp: Optional[str] = None,
    note: str = "",
) -> MatterConsent:
    """Upsert a per-matter consent row and return the record."""
    record = make_consent_record(
        matter_id,
        cloud_allowed=cloud_allowed,
        scope=scope,
        provider=provider,
        timestamp=timestamp,
        note=note,
    )
    conn, owned = _connect(db_path_or_conn)
    try:
        _ensure_consent_table(conn)
        conn.execute(
            """
            INSERT INTO matter_consents (matter_id, scope, cloud_allowed, timestamp, note)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(matter_id, scope) DO UPDATE SET
                cloud_allowed = excluded.cloud_allowed,
                timestamp = excluded.timestamp,
                note = excluded.note
            """,
            (
                record.matter_id,
                record.scope,
                1 if record.cloud_allowed else 0,
                record.timestamp,
                record.note,
            ),
        )
        conn.commit()
        return record
    finally:
        if owned:
            conn.close()


def check_consent(
    db_path_or_conn: Any,
    matter_id: str,
    provider: Optional[str] = None,
) -> bool:
    """Read consent rows for *matter_id* and apply :func:`has_cloud_consent`."""
    conn, owned = _connect(db_path_or_conn)
    try:
        _ensure_consent_table(conn)
        cursor = conn.execute(
            "SELECT matter_id, scope, cloud_allowed, timestamp, note FROM matter_consents WHERE matter_id = ?",
            (str(matter_id),),
        )
        rows = _rows_to_dicts(cursor)
        records = [
            MatterConsent(
                matter_id=row["matter_id"],
                cloud_allowed=bool(row["cloud_allowed"]),
                scope=row["scope"],
                timestamp=row["timestamp"] or "",
                note=row.get("note") or "",
            )
            for row in rows
        ]
        return has_cloud_consent(records, matter_id, provider=provider)
    finally:
        if owned:
            conn.close()


def list_consents(
    db_path_or_conn: Any,
    matter_id: Optional[str] = None,
) -> list[MatterConsent]:
    """List stored consent records, optionally filtered by matter."""
    conn, owned = _connect(db_path_or_conn)
    try:
        _ensure_consent_table(conn)
        if matter_id is None:
            cursor = conn.execute(
                "SELECT matter_id, scope, cloud_allowed, timestamp, note FROM matter_consents ORDER BY matter_id, scope"
            )
        else:
            cursor = conn.execute(
                "SELECT matter_id, scope, cloud_allowed, timestamp, note FROM matter_consents WHERE matter_id = ? ORDER BY scope",
                (str(matter_id),),
            )
        rows = _rows_to_dicts(cursor)
        return [
            MatterConsent(
                matter_id=row["matter_id"],
                cloud_allowed=bool(row["cloud_allowed"]),
                scope=row["scope"],
                timestamp=row["timestamp"] or "",
                note=row.get("note") or "",
            )
            for row in rows
        ]
    finally:
        if owned:
            conn.close()
