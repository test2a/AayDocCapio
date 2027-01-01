# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Process-wide gate allowing one browser automation batch at a time.

The desktop app and the web job worker share the same browser/output folders.
Acquiring this gate before starting work keeps two portal sessions from
running at once; the holder string tells the user where the other run is.
"""

from __future__ import annotations

import threading
import uuid


class AutomationGate:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._holder = ""
        self._token = ""
        self._label = ""

    @property
    def busy(self) -> bool:
        with self._lock:
            return bool(self._holder)

    @property
    def holder(self) -> str:
        with self._lock:
            return self._holder

    def try_acquire(self, owner: str, label: str = "") -> str | None:
        """Acquire the gate; returns a token to pass to release(), or None."""
        with self._lock:
            if self._holder:
                return None
            token = uuid.uuid4().hex
            self._holder = owner
            self._label = label or owner
            self._token = token
            return token

    def release(self, token: str | None) -> bool:
        """Release the gate only when the token matches the current holder."""
        if not token:
            return False
        with self._lock:
            if self._token != token:
                return False
            self._holder = ""
            self._label = ""
            self._token = ""
            return True

    def busy_message(self, requester: str = "") -> str:
        with self._lock:
            if not self._holder:
                return ""
            holder = self._label or self._holder
        if requester == "desktop":
            return (
                f"A download is already running ({holder}). "
                "Wait for it to finish before starting another."
            )
        return (
            f"A download is already running ({holder}). "
            "This job will wait until it finishes."
        )


AUTOMATION_GATE = AutomationGate()
