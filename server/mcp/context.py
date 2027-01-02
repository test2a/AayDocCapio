# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared context for the local MCP server (F-75).

The MCP layer never touches Qt widgets. It reuses the same Qt-free vault,
conversion, job-queue and reporting services as the web interface.
"""

from __future__ import annotations

import os
import threading
from typing import Any, Callable

from server.net import validate_port
from server.runtime import BackendRuntime, _as_bool

from .audit import AuditLog, audit_path_for

DEFAULT_MCP_PORT = 8766
MCP_ENABLED_KEY = "mcp_enabled"
MCP_PORT_KEY = "mcp_port"
MCP_WRITE_KEY = "mcp_write_enabled"
MCP_FULL_DATA_KEY = "mcp_allow_full_data"
MCP_CREDENTIALS_KEY = "mcp_allow_credentials"
MCP_TOKEN_KEY = "mcp_access_token_enc"


def read_mcp_settings(vault, overrides: dict | None = None) -> dict[str, Any]:
    """Read and validate MCP settings from the vault.

    The server is off by default. ``overrides`` lets the standalone CLI apply
    command-line choices without writing them back into the shared vault.
    """
    overrides = overrides or {}
    enabled = _as_bool(
        overrides.get("enabled", vault.get_setting(MCP_ENABLED_KEY, False)),
        False,
    )
    raw_port = overrides.get("port", vault.get_setting(MCP_PORT_KEY, DEFAULT_MCP_PORT))
    port = validate_port(raw_port)
    write_enabled = _as_bool(
        overrides.get(
            "write_enabled", vault.get_setting(MCP_WRITE_KEY, False)
        ),
        False,
    )
    full_data = _as_bool(
        overrides.get(
            "full_data", vault.get_setting(MCP_FULL_DATA_KEY, False)
        ),
        False,
    )
    credentials = _as_bool(
        overrides.get(
            "credentials", vault.get_setting(MCP_CREDENTIALS_KEY, False)
        ),
        False,
    )
    return {
        "enabled": enabled,
        "port": port,
        "write_enabled": write_enabled,
        "full_data": full_data,
        "credentials": credentials,
    }


def read_mcp_write_enabled(vault, override: bool | None = None) -> bool:
    if override is not None:
        return bool(override)
    try:
        return _as_bool(vault.get_setting(MCP_WRITE_KEY, False), False)
    except Exception:
        return False


def read_mcp_full_data_enabled(vault, override: bool | None = None) -> bool:
    """Whether trusted agents may receive raw, unsanitized data.

    Off by default. Full-data access is a separate, explicit vault setting so
    sanitized mode remains the default for every MCP client.
    """
    if override is not None:
        return bool(override)
    try:
        return _as_bool(vault.get_setting(MCP_FULL_DATA_KEY, False), False)
    except Exception:
        return False


def read_mcp_credentials_enabled(vault, override: bool | None = None) -> bool:
    """Whether the dedicated MCP credential tools may read/write passwords.

    Off by default and independent from full-data and write mode (F-76). Only
    the ``credentials_*`` tools use this switch; every other tool stays
    sanitized unless full-data mode is enabled.
    """
    if override is not None:
        return bool(override)
    try:
        return _as_bool(vault.get_setting(MCP_CREDENTIALS_KEY, False), False)
    except Exception:
        return False


class McpContext:
    """Everything a tool handler needs: vault, settings, audit log and jobs."""

    def __init__(
        self,
        *,
        vault,
        version: str,
        log: Callable[[str], None] | None = None,
        transport: str = "stdio",
        audit: AuditLog | None = None,
        jobs=None,
        write_override: bool | None = None,
        full_data_override: bool | None = None,
        credentials_override: bool | None = None,
        client_label: str = "",
    ):
        self.vault = vault
        self.version = str(version or "")
        self.log = log
        self.transport = transport
        self.client_label = client_label
        self.audit = audit or AuditLog(audit_path_for(vault))
        self._shared_jobs = jobs
        self._jobs = jobs
        self._owned_queue = False
        self._owned_runtime: BackendRuntime | None = None
        self._write_override = write_override
        self._full_data_override = full_data_override
        self._credentials_override = credentials_override
        self._lock = threading.RLock()
        self._closed = False

    # -- settings --------------------------------------------------------------

    @property
    def write_enabled(self) -> bool:
        """Live value: the Settings toggle applies without a restart."""
        return read_mcp_write_enabled(self.vault, self._write_override)

    @property
    def full_data_enabled(self) -> bool:
        """Live value: trusted-agent full-data access, off unless selected."""
        return read_mcp_full_data_enabled(self.vault, self._full_data_override)

    @property
    def credentials_enabled(self) -> bool:
        """Live value: dedicated credential tools, off unless selected."""
        return read_mcp_credentials_enabled(
            self.vault, self._credentials_override
        )

    def vault_dir(self) -> str:
        vault_file = getattr(self.vault, "vault_file", "") or ""
        if vault_file:
            return os.path.dirname(os.path.abspath(vault_file))
        return os.getcwd()

    # -- jobs ------------------------------------------------------------------

    def jobs_queue(self):
        """Return the job queue, creating an owned queue on first use."""
        with self._lock:
            if self._jobs is not None:
                return self._jobs
            if self._shared_jobs is not None:
                self._jobs = self._shared_jobs
                return self._jobs

            from core.jobs import JobQueue
            from server.job_runner import create_job_runner

            runtime = BackendRuntime(name="aaydoc-mcp-runtime")
            runtime.start()
            self._owned_runtime = runtime
            try:
                queue = JobQueue(
                    runner=create_job_runner(self.vault, log=self.log),
                    loop=runtime.loop,
                    history_path=os.path.join(self.vault_dir(), "mcp_jobs.json"),
                )
                queue.start()
            except Exception:
                runtime.stop()
                self._owned_runtime = None
                raise
            self._jobs = queue
            self._owned_queue = True
            return queue

    def has_jobs(self) -> bool:
        return self._jobs is not None

    # -- lifecycle -------------------------------------------------------------

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            queue = self._jobs if self._owned_queue else None
            runtime = self._owned_runtime
            self._jobs = None
            self._owned_runtime = None
        if queue is not None:
            try:
                queue.shutdown()
            except Exception:
                pass
        if runtime is not None:
            try:
                runtime.stop()
            except Exception:
                pass
