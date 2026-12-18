"""Deterministic export manifests for drafting exports.

A manifest records the files in one export (draft PDF, annexures, merged
bundle), their SHA-256 checksums, sizes and page ranges. It is deliberately
small, JSON-serialisable and free of absolute user paths so it can travel with
a bundle or be inspected later without leaking local folder names.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone


MANIFEST_SCHEMA = 1


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_export_manifest(entries, *, name: str = "", created_at: str | None = None):
    """Build a manifest dict from ``entries``.

    Each entry is a dict with at least ``path``. Optional keys: ``label``,
    ``pages``, ``page_start``, ``page_end``, ``kind``. The filename is stored,
    never a directory path. Missing files are recorded with ``exists: False``
    and empty checksum instead of raising, so an interrupted export can be
    audited rather than silently failing.
    """
    files = []
    for entry in entries or []:
        if isinstance(entry, str):
            entry = {"path": entry}
        path = entry.get("path", "")
        exists = bool(path) and os.path.isfile(path)
        filename = os.path.basename(path) if path else ""
        record = {
            "label": entry.get("label") or filename,
            "filename": filename,
            "kind": entry.get("kind", ""),
            "exists": exists,
            "size": os.path.getsize(path) if exists else 0,
            "sha256": sha256_file(path) if exists else "",
        }
        for key in ("pages", "page_start", "page_end"):
            if entry.get(key) is not None:
                record[key] = entry[key]
        files.append(record)
    return {
        "schema": MANIFEST_SCHEMA,
        "name": name,
        "created_at": created_at or datetime.now(timezone.utc).isoformat(),
        "files": files,
    }


def write_manifest(path: str, manifest: dict) -> str:
    """Write ``manifest`` atomically as pretty JSON and return the path."""
    directory = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".manifest-", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def verify_manifest(manifest_path: str) -> dict:
    """Check every listed file next to ``manifest_path`` against its checksum.

    Returns ``{"ok": bool, "mismatches": [...], "missing": [...]}``. Paths are
    resolved next to the manifest; a manifest moved to another machine can
    still verify a bundle placed beside it.
    """
    base = os.path.dirname(os.path.abspath(manifest_path))
    with open(manifest_path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    missing = []
    mismatches = []
    for record in manifest.get("files", []):
        filename = record.get("filename") or ""
        target = os.path.join(base, filename)
        if not filename or not os.path.isfile(target):
            missing.append(filename or record.get("label", ""))
            continue
        if record.get("sha256") and sha256_file(target) != record["sha256"]:
            mismatches.append(filename)
    return {"ok": not missing and not mismatches,
            "missing": missing, "mismatches": mismatches}
