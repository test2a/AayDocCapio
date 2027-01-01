# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Safe server-side access to downloaded documents (F-74 Phase 2).

Files stay on the server in the configured download folder. The web API only
lists paths *inside a client's own folders* and blocks traversal, absolute
paths and symlink escapes out of that folder.
"""

from __future__ import annotations

import datetime
import os
import stat as stat_module
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from core.client_delete import folder_matches, folder_safe, normalise_key


class FileAccessError(PermissionError):
    """Requested path is missing or outside the client's folder."""


def _is_link_like(path: Path) -> bool:
    """True for symlinks and Windows junctions/reparse points."""
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        if callable(is_junction) and is_junction():
            return True
        os_isjunction = getattr(os.path, "isjunction", None)
        if callable(os_isjunction) and os_isjunction(path):
            return True
        st = os.lstat(path)
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            return True
    except OSError:
        return True
    return False


def _client_identities(client: dict) -> list[str]:
    keys: list[str] = []
    for field in ("pan", "gst_username", "tds_username", "tan"):
        value = normalise_key(client.get(field))
        if value and value not in keys:
            keys.append(value)
    return keys


def _name_safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in " _-" else "" for c in str(name or ""))


def _candidate_names(client: dict) -> list[str]:
    names = []
    name_safe = _name_safe(client.get("name", ""))
    for ident in _client_identities(client):
        if name_safe:
            names.append(folder_safe(f"{ident}-{name_safe}"))
    pan = normalise_key(client.get("pan"))
    if not pan and name_safe:
        names.append(folder_safe(f"-{name_safe}"))
    return names


def client_folders(root: str, client: dict) -> list[Path]:
    """Existing top-level folders under ``root`` that belong to this client."""
    if not root or not os.path.isdir(root):
        return []
    root_path = Path(root)
    keys = _client_identities(client)
    candidates = set(_candidate_names(client))
    found: list[Path] = []
    try:
        entries = sorted(os.listdir(root_path))
    except OSError:
        return []
    for entry in entries:
        path = root_path / entry
        try:
            if not path.is_dir() or _is_link_like(path):
                continue
        except OSError:
            continue
        name_folded = folder_safe(entry)
        if name_folded in candidates or any(folder_matches(entry, key) for key in keys):
            found.append(path)
    return found


def _ensure_no_link_components(base: Path, target: Path) -> None:
    try:
        rel = target.relative_to(base)
    except ValueError:
        raise FileAccessError("That path is not allowed.") from None
    current = base
    for part in rel.parts:
        current = current / part
        if _is_link_like(current):
            raise FileAccessError("That path is not allowed.")


def _rel_posix(path: Path, base: Path) -> str:
    return path.relative_to(base).as_posix()


def _folder_label(folder_name: str) -> str:
    text = folder_name.replace("_", "-").strip()
    for prefix in ("AY-", "TY-", "FY-"):
        if text.upper().startswith(prefix):
            return f"{prefix[:-1]} {text[3:]}"
    return folder_name


def _format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def list_folders(root: str, client: dict) -> list[dict[str, Any]]:
    """Year (and extra) folders under each folder belonging to ``client``."""
    root_path = Path(root)
    folders: list[dict[str, Any]] = []
    for client_folder in client_folders(root, client):
        try:
            children = sorted(client_folder.iterdir())
        except OSError:
            continue
        for child in children:
            try:
                if not child.is_dir() or _is_link_like(child):
                    continue
            except OSError:
                continue
            files = _walk_files(child)
            folders.append({
                "id": _rel_posix(child, root_path),
                "label": _folder_label(child.name),
                "folder_name": child.name,
                "client_folder": client_folder.name,
                "file_count": len(files),
                "total_size": sum(f["size"] for f in files),
                "total_size_label": _format_size(sum(f["size"] for f in files)),
            })
        # Files saved directly under the client folder, e.g. flat legacy saves.
        direct = [p for p in client_folder.iterdir()
                  if p.is_file() and not _is_link_like(p)]
        if direct:
            size = sum(p.stat().st_size for p in direct)
            folders.append({
                "id": _rel_posix(client_folder, root_path),
                "label": "Other files",
                "folder_name": client_folder.name,
                "client_folder": client_folder.name,
                "file_count": len(direct),
                "total_size": size,
                "total_size_label": _format_size(size),
            })
    return folders


def _resolve_folder(root: str, client: dict, folder: str) -> Path:
    if not root or not os.path.isdir(root):
        raise FileAccessError("The download folder is not available.")
    root_abs = Path(root).resolve()
    client_roots = []
    for path in client_folders(root, client):
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if resolved == root_abs or root_abs not in resolved.parents:
            continue
        client_roots.append(resolved)
    if not client_roots:
        raise FileAccessError("No download folder was found for this client.")
    if not folder or not isinstance(folder, str):
        raise FileAccessError("Choose a folder.")
    if "\x00" in folder:
        raise FileAccessError("That folder is not allowed.")
    candidate_rel = Path(folder.replace("\\", "/"))
    if candidate_rel.is_absolute() or candidate_rel.drive or ".." in candidate_rel.parts:
        raise FileAccessError("That folder is not allowed.")
    try:
        raw_candidate = root_abs / candidate_rel
        candidate = raw_candidate.resolve()
    except OSError:
        raise FileAccessError("That folder could not be opened.") from None
    _ensure_no_link_components(root_abs, raw_candidate)
    if not any(candidate == base or base in candidate.parents for base in client_roots):
        raise FileAccessError("That folder does not belong to this client.")
    if not candidate.is_dir():
        raise FileAccessError("That folder was not found.")
    return candidate


def _resolve_file(root: str, client: dict, folder: str, rel_path: str) -> tuple[Path, Path]:
    folder_abs = _resolve_folder(root, client, folder)
    if not rel_path or not isinstance(rel_path, str) or "\x00" in rel_path:
        raise FileAccessError("Choose a file.")
    rel = Path(rel_path.replace("\\", "/"))
    if rel.is_absolute() or rel.drive or ".." in rel.parts:
        raise FileAccessError("That file is not allowed.")
    try:
        raw_target = folder_abs / rel
        target = raw_target.resolve()
    except OSError:
        raise FileAccessError("That file could not be opened.") from None
    _ensure_no_link_components(folder_abs, raw_target)
    if target != folder_abs and folder_abs not in target.parents:
        raise FileAccessError("That file is not allowed.")
    if not target.is_file():
        raise FileAccessError("That file was not found.")
    return folder_abs, target


def _walk_files(folder: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        for dirpath, dirnames, filenames in os.walk(folder, followlinks=False):
            base = Path(dirpath)
            dirnames[:] = sorted(
                d for d in dirnames if not _is_link_like(base / d)
            )
            for filename in sorted(filenames):
                path = base / filename
                try:
                    if _is_link_like(path) or not path.is_file():
                        continue
                    stat = path.stat()
                except OSError:
                    continue
                ext = path.suffix.lower().lstrip(".")
                out.append({
                    "name": path.name,
                    "relative_path": _rel_posix(path, folder),
                    "size": stat.st_size,
                    "size_label": _format_size(stat.st_size),
                    "modified": datetime.datetime.fromtimestamp(
                        stat.st_mtime).isoformat(timespec="seconds"),
                    "ext": ext,
                    "can_convert": ext in ("txt", "json"),
                })
    except OSError:
        pass
    return out


def list_files(root: str, client: dict, folder: str) -> dict[str, Any]:
    folder_abs = _resolve_folder(root, client, folder)
    files = _walk_files(folder_abs)
    return {"folder": folder, "files": files}


def download_file(root: str, client: dict, folder: str, rel_path: str) -> Path:
    _folder_abs, target = _resolve_file(root, client, folder, rel_path)
    return target


def create_zip(root: str, client: dict, folder: str) -> tuple[str, str]:
    """Create a temporary zip of the folder; returns (temp_path, suggested_name)."""
    folder_abs = _resolve_folder(root, client, folder)
    files = _walk_files(folder_abs)
    if not files:
        raise FileAccessError("There are no files to download in this folder.")
    fd, tmp_path = tempfile.mkstemp(prefix="aaydoc-files-", suffix=".zip")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for meta in files:
                path = folder_abs / meta["relative_path"]
                zf.write(path, arcname=meta["relative_path"])
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    safe_client = _name_safe(client.get("name", "")) or normalise_key(client.get("pan")) or "client"
    safe_folder = folder_abs.name or "files"
    return tmp_path, f"{safe_client}-{safe_folder}.zip"


def convert_file(root: str, client: dict, folder: str, rel_path: str,
                 log: Any = None) -> list[str]:
    """Convert a 26AS TXT or AIS JSON file in place; returns new file names."""
    folder_abs, target = _resolve_file(root, client, folder, rel_path)
    ext = target.suffix.lower()
    if ext == ".txt":
        from automation.as26_converter import convert_26as_txt
        xlsx, html = convert_26as_txt(str(target), log_callback=log)
        return [Path(xlsx).name, Path(html).name]
    if ext == ".json":
        from automation.ais_converter import convert_ais_json
        pan = normalise_key(client.get("pan"))
        dob = str(client.get("dob") or "").strip()
        if not pan or not dob:
            raise ValueError(
                "This client needs a PAN and date of birth saved before an AIS file can be converted.")
        xlsx = convert_ais_json(str(target), log_callback=log, pan=pan, dob=dob)
        return [Path(xlsx).name]
    raise ValueError("Only 26AS TXT and AIS JSON files can be converted.")


def file_list_after(root: str, client: dict, folder: str) -> list[dict[str, Any]]:
    try:
        return list_files(root, client, folder)["files"]
    except FileAccessError:
        return []
