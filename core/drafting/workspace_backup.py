"""Portable backup/restore for the local drafting workspace (Phase 11).

A workspace archive (``.adcws.zip``) contains a consistent SQLite snapshot of
``drafting/drafting.db`` (made with SQLite's online backup API so WAL writes
are included) plus a small JSON manifest with checksums and row counts. The
rebuildable extraction cache is intentionally excluded; drafts, snapshots,
source-document metadata, templates, precedents, citations, audit rows and
settings all travel in the database file.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone

WORKSPACE_BACKUP_SCHEMA = 1
DB_MEMBER = "drafting.db"
MANIFEST_MEMBER = "manifest.json"
_COUNT_TABLES = (
    "drafts",
    "draft_snapshots",
    "source_documents",
    "templates",
    "precedent_items",
    "ai_audit_log",
)


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    return conn


def workspace_info(db_path: str) -> dict:
    """Return counts and file info for a drafting database."""
    path = os.path.abspath(os.fspath(db_path))
    if not os.path.isfile(path):
        return {"path": path, "exists": False, "bytes": 0, "counts": {}}
    counts = {}
    conn = None
    try:
        conn = _connect(path)
        tables = {
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")
        }
        for table in _COUNT_TABLES:
            if table in tables:
                counts[table] = int(
                    conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            else:
                counts[table] = 0
    except Exception:
        counts = {}
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return {
        "path": path,
        "exists": True,
        "bytes": os.path.getsize(path),
        "counts": counts,
    }


def backup_workspace(db_path: str, output_path: str, *,
                     created_at: str | None = None,
                     name: str = "") -> dict:
    """Write a consistent ``.adcws.zip`` backup of ``db_path``."""
    source = os.path.abspath(os.fspath(db_path))
    if not os.path.isfile(source):
        raise FileNotFoundError("Drafting workspace database not found")
    target = os.fspath(output_path)
    target_dir = os.path.dirname(os.path.abspath(target)) or "."
    os.makedirs(target_dir, exist_ok=True)
    workdir = tempfile.mkdtemp(prefix="adc-workspace-")
    temp_db = os.path.join(workdir, DB_MEMBER)
    try:
        # Online backup API produces a standalone, consistent DB even while
        # the app has the source open in WAL mode.
        src_conn = _connect(source)
        dst_conn = sqlite3.connect(temp_db)
        try:
            src_conn.backup(dst_conn)
            dst_conn.commit()
        finally:
            dst_conn.close()
            src_conn.close()
        info = workspace_info(temp_db)
        manifest = {
            "schema": WORKSPACE_BACKUP_SCHEMA,
            "kind": "aaydoccapio_drafting_workspace",
            "name": name or os.path.basename(target),
            "created_at": created_at or datetime.now(timezone.utc).isoformat(),
            "db_member": DB_MEMBER,
            "db_bytes": os.path.getsize(temp_db),
            "db_sha256": _sha256_file(temp_db),
            "counts": info.get("counts") or {},
        }
        manifest_bytes = json.dumps(
            manifest, indent=2, ensure_ascii=False).encode("utf-8")
        temp_zip = target + ".tmp"
        try:
            with zipfile.ZipFile(temp_zip, "w",
                                 compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(MANIFEST_MEMBER, manifest_bytes)
                zf.write(temp_db, DB_MEMBER)
            os.replace(temp_zip, target)
        except Exception:
            try:
                if os.path.exists(temp_zip):
                    os.unlink(temp_zip)
            except OSError:
                pass
            raise
        return {
            "ok": True,
            "path": target,
            "bytes": os.path.getsize(target),
            "sha256": _sha256_file(target),
            "manifest": manifest,
        }
    finally:
        import shutil
        shutil.rmtree(workdir, ignore_errors=True)


def inspect_workspace_backup(zip_path: str) -> dict:
    """Validate a workspace archive and return its manifest + metadata."""
    path = os.path.abspath(os.fspath(zip_path))
    if not os.path.isfile(path):
        raise FileNotFoundError("Workspace backup not found")
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            if MANIFEST_MEMBER not in names or DB_MEMBER not in names:
                raise ValueError(
                    "Not a valid drafting workspace backup (missing files)")
            manifest = json.loads(zf.read(MANIFEST_MEMBER).decode("utf-8"))
            if not isinstance(manifest, dict):
                raise ValueError("Invalid workspace manifest")
            if int(manifest.get("schema") or 0) != WORKSPACE_BACKUP_SCHEMA:
                raise ValueError(
                    "Unsupported workspace backup version: "
                    f"{manifest.get('schema')}")
            db_bytes = zf.read(DB_MEMBER)
    except zipfile.BadZipFile as exc:
        raise ValueError("The workspace backup is not a readable zip archive") from exc
    expected = str(manifest.get("db_sha256") or "")
    actual = hashlib.sha256(db_bytes).hexdigest()
    if expected and actual != expected:
        raise ValueError("Workspace backup checksum mismatch")
    return {
        "ok": True,
        "path": path,
        "bytes": os.path.getsize(path),
        "sha256": _sha256_file(path),
        "manifest": manifest,
        "db_bytes": len(db_bytes),
    }


def restore_workspace_backup(zip_path: str, db_path: str, *,
                             make_safety_backup: bool = True) -> dict:
    """Validate and restore a workspace backup into ``db_path``.

    The live database is closed by the caller before this runs. A safety
    backup of the existing database is written beside it first unless
    disabled. Extraction happens to a temporary file in the target directory
    and is atomically moved into place only after checksum/integrity checks.
    """
    inspected = inspect_workspace_backup(zip_path)
    target_path = os.path.abspath(os.fspath(db_path))
    target_dir = os.path.dirname(target_path) or "."
    os.makedirs(target_dir, exist_ok=True)
    with zipfile.ZipFile(os.path.abspath(os.fspath(zip_path)), "r") as zf:
        db_bytes = zf.read(DB_MEMBER)
    fd, temp_db = tempfile.mkstemp(
        prefix=".restore-", suffix=".db", dir=target_dir)
    os.close(fd)
    try:
        with open(temp_db, "wb") as handle:
            handle.write(db_bytes)
        conn = sqlite3.connect(temp_db)
        try:
            check = conn.execute("PRAGMA integrity_check").fetchone()
            if not check or str(check[0]).lower() != "ok":
                raise ValueError("Restored database failed integrity check")
            tables = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")
            }
            if "drafts" not in tables:
                raise ValueError("Restored database is not a drafting workspace")
        finally:
            conn.close()
        safety_path = ""
        if make_safety_backup and os.path.isfile(target_path):
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            safety_path = f"{target_path}.before-restore-{stamp}.adcws.zip"
            backup_workspace(target_path, safety_path,
                             name=os.path.basename(safety_path))
        # Remove WAL/SHM sidecars so SQLite opens the restored file cleanly.
        for sidecar in (target_path + "-wal", target_path + "-shm"):
            try:
                if os.path.exists(sidecar):
                    os.unlink(sidecar)
            except OSError:
                pass
        os.replace(temp_db, target_path)
        temp_db = ""
        return {
            "ok": True,
            "restored_to": target_path,
            "safety_backup": safety_path,
            "manifest": inspected["manifest"],
            "counts": inspected["manifest"].get("counts") or {},
        }
    finally:
        if temp_db and os.path.exists(temp_db):
            try:
                os.unlink(temp_db)
            except OSError:
                pass
