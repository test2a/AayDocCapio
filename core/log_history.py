# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Qt-free per-client/year download history store (F-74 Phase 1).

Same on-disk schema as ``ui.log_history.LogStore`` so web jobs write the
same ``log_history.json`` the desktop app reads and deletes:
``{PAN: {ay_label: [{ts, status}, ...]}}`` with at most 20 entries per key.
"""

from __future__ import annotations

import datetime
import json
import os
import tempfile
import threading


class JsonLogStore:
    MAX_ENTRIES = 20

    def __init__(self, path: str):
        self._path = path
        self._lock = threading.RLock()

    def _load(self) -> dict:
        try:
            with open(self._path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (FileNotFoundError, ValueError, OSError):
            return {}

    def _save(self, data: dict) -> None:
        directory = os.path.dirname(os.path.abspath(self._path)) or "."
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".log_history-", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, self._path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def record(self, pan: str, ay_label: str, status: str) -> None:
        pan = (pan or "").strip().upper()
        if not pan:
            return
        with self._lock:
            data = self._load()
            entries = data.setdefault(pan, {}).setdefault(ay_label, [])
            entries.append({
                "ts": datetime.datetime.now().strftime("%d-%b-%Y %H:%M:%S"),
                "status": status,
            })
            if len(entries) > self.MAX_ENTRIES:
                data[pan][ay_label] = entries[-self.MAX_ENTRIES:]
            self._save(data)

    def get(self, pan: str) -> dict:
        pan = (pan or "").strip().upper()
        if not pan:
            return {}
        with self._lock:
            return dict(self._load().get(pan, {}))

    def delete(self, pan: str) -> bool:
        pan = (pan or "").strip().upper()
        if not pan:
            return False
        with self._lock:
            data = self._load()
            if pan not in data:
                return False
            data.pop(pan, None)
            self._save(data)
            return True


def log_history_path(vault) -> str:
    """log_history.json beside the vault file (app data directory)."""
    vault_file = getattr(vault, "vault_file", "") or ""
    if vault_file:
        return os.path.join(os.path.dirname(os.path.abspath(vault_file)),
                            "log_history.json")
    from config import _app_dir
    return os.path.join(_app_dir(), "log_history.json")


def log_store_for(vault) -> JsonLogStore:
    return JsonLogStore(log_history_path(vault))
