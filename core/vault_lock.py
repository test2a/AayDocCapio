# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Per-path re-entrant lock shared by every VaultManager for that file.

The desktop UI and web/job threads can hold separate VaultManager instances
pointing at the same vault file. Sharing one RLock per normalised path makes
each read-modify-write operation atomic across instances.
"""

from __future__ import annotations

import os
import threading

_registry_lock = threading.Lock()
_locks: dict[str, threading.RLock] = {}


def vault_lock(path: str) -> threading.RLock:
    key = os.path.normcase(os.path.abspath(path or ""))
    with _registry_lock:
        lock = _locks.get(key)
        if lock is None:
            lock = threading.RLock()
            _locks[key] = lock
        return lock
