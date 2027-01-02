# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Append-only audit log for MCP tool calls and resource reads (F-75).

One JSON object per line is appended to ``mcp_audit.jsonl`` beside the vault.
Arguments and error details are redacted before writing; access tokens are
never recorded, only the transport and client label.
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any

from .redaction import redact, redact_text

AUDIT_FILENAME = "mcp_audit.jsonl"
MAX_AUDIT_BYTES = 2 * 1024 * 1024  # rotate once past 2 MiB


def audit_path_for(vault) -> str:
    vault_file = getattr(vault, "vault_file", "") or ""
    base = os.path.dirname(os.path.abspath(vault_file)) if vault_file else os.getcwd()
    return os.path.join(base, AUDIT_FILENAME)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class AuditLog:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()

    def _rotate_if_needed(self) -> None:
        try:
            if os.path.isfile(self.path) and os.path.getsize(self.path) > MAX_AUDIT_BYTES:
                backup = self.path + ".1"
                try:
                    if os.path.exists(backup):
                        os.remove(backup)
                except OSError:
                    pass
                os.replace(self.path, backup)
        except OSError:
            pass

    def write(self, entry: dict[str, Any]) -> None:
        record = {
            "ts": _utc_now(),
            **entry,
        }
        # Redact once more at the boundary so no caller can leak a secret.
        safe = redact(record)
        safe["ts"] = record["ts"]
        line = json.dumps(safe, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            try:
                self._rotate_if_needed()
                directory = os.path.dirname(os.path.abspath(self.path)) or "."
                os.makedirs(directory, exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
            except OSError:
                # Audit failures must not break a tool call.
                pass

    def record(
        self,
        *,
        action: str,
        transport: str,
        client: str = "",
        tool: str = "",
        tier: str = "",
        arguments: Any = None,
        ok: bool = True,
        error_code: str = "",
        error_message: str = "",
        duration_ms: int = 0,
        result_summary: str = "",
        client_ids: list[str] | None = None,
    ) -> None:
        entry: dict[str, Any] = {
            "action": action,
            "transport": transport,
            "client": client,
            "tool": tool,
            "ok": bool(ok),
            "duration_ms": int(duration_ms),
        }
        if tier:
            entry["tier"] = tier
        if client_ids:
            entry["client_ids"] = list(client_ids)
        if arguments is not None:
            entry["arguments"] = arguments
        if error_code:
            entry["error_code"] = error_code
        if error_message:
            entry["error_message"] = redact_text(error_message)[:300]
        if result_summary:
            entry["result"] = result_summary[:300]
        self.write(entry)

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit or 20), 200))
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                lines = fh.readlines()
        except OSError:
            return []
        out: list[dict[str, Any]] = []
        for line in reversed(lines):
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict):
                out.append(item)
            if len(out) >= limit:
                break
        return out


class Timer:
    """Small helper for call duration in milliseconds."""

    def __init__(self) -> None:
        self._start = time.perf_counter()

    def elapsed_ms(self) -> int:
        return int(round((time.perf_counter() - self._start) * 1000))
