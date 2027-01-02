# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared synthetic fixtures and real MCP client helpers for F-75 tests.

Every identifier is a placeholder (Sample Client, AABCP1234F,
client@example.com, testpass). No real client data is used.
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PAN = "AABCP1234F"
GSTIN = "00AAAAA0000A0Z0"
GST_USERNAME = "gstuser01"
CLIENT_NAME = "Sample Client"
DOB = "01-01-1990"
PASSWORD = "testpass"
EMAIL = "client@example.com"
GST_PASSWORD = "gstsecretpass"
TDS_PASSWORD = "tdssecretpass"
FY = "2025-26"
YEAR_LABEL = "AY 2025-26 (FY 2024-25)"
DOC_TYPE = "challans"


def free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


# ---------------------------------------------------------------------------
# Stub job queue shared by in-process and HTTP MCP tests
# ---------------------------------------------------------------------------

class StubJobQueue:
    """A tiny in-memory stand-in for ``core.jobs.JobQueue``.

    It records the calls MCP tools make so tests can start a job, move it to
    running, monitor it with logs, and stop it without touching a browser.
    """

    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self.order: list[str] = []
        self.submitted: list[dict[str, Any]] = []
        self.stopped: list[str] = []
        self.logs: list[str] = []
        self.counter = 0

    def submit(
        self,
        *,
        kind: str,
        params: dict,
        rows: list[dict],
        year_labels: list[str],
        doc_types: list[dict],
        output_dir: str = "",
        message: str = "Waiting to start.",
    ) -> dict:
        self.counter += 1
        job_id = f"job{self.counter:04d}"
        record = {
            "id": job_id,
            "kind": kind,
            "status": "queued",
            "message": message,
            "params": dict(params),
            "rows": [dict(row) for row in rows],
            "year_labels": list(year_labels),
            "doc_types": [dict(item) for item in doc_types],
            "output_dir": output_dir,
            "progress": {"done": 0, "total": len(rows)},
            "logs": ["Job queued."],
            "created_at": "2026-01-01T10:00:00",
            "finished_at": None,
            "terminal": False,
        }
        self.jobs[job_id] = record
        self.order.insert(0, job_id)
        self.submitted.append(record)
        return self._public(record)

    def _public(self, record: dict[str, Any]) -> dict[str, Any]:
        copy = dict(record)
        copy["rows"] = [dict(row) for row in record.get("rows") or []]
        copy["logs"] = list(record.get("logs") or [])
        return copy

    def get(self, job_id: str, *, include_logs: bool = False) -> dict | None:
        record = self.jobs.get(job_id)
        if record is None:
            return None
        data = self._public(record)
        if not include_logs:
            data.pop("logs", None)
        return data

    def list_jobs(self, *, limit: int = 20) -> list[dict]:
        out = []
        for job_id in self.order[: max(0, int(limit))]:
            record = self.jobs.get(job_id)
            if record is not None:
                data = self._public(record)
                data.pop("logs", None)
                out.append(data)
        return out

    def stop(self, job_id: str) -> dict | None:
        record = self.jobs.get(job_id)
        if record is None:
            return None
        self.stopped.append(job_id)
        if not record.get("terminal"):
            record["status"] = "stopped"
            record["message"] = "Stopped by the user."
            record["finished_at"] = "2026-01-01T10:05:00"
            record["terminal"] = True
        return self._public(record)

    def counts(self) -> tuple[int, int]:
        active = sum(
            1 for item in self.jobs.values()
            if item.get("status") in ("running", "stopping")
        )
        queued = sum(
            1 for item in self.jobs.values() if item.get("status") == "queued"
        )
        return active, queued

    def mark_running(self, job_id: str, *, log: str = "") -> None:
        record = self.jobs[job_id]
        record["status"] = "running"
        record["terminal"] = False
        record["message"] = "Downloading documents."
        if log:
            record["logs"].append(log)

    # Spying helpers used in tests.
    def add_log(self, job_id: str, message: str) -> None:  # pragma: no cover
        self.jobs[job_id]["logs"].append(message)

    def is_cancelled(self, job_id: str) -> bool:  # pragma: no cover
        record = self.jobs.get(job_id) or {}
        return bool(record.get("terminal"))

    def shutdown(self) -> None:  # pragma: no cover
        return None


# ---------------------------------------------------------------------------
# Real MCP clients (stdio and Streamable HTTP)
# ---------------------------------------------------------------------------

def stdio_params(
    vault_path: str | Path,
    *,
    write: bool = False,
    full_data: bool = False,
    credentials: bool = False,
):
    from mcp.client.stdio import StdioServerParameters

    args = [
        "-m", "server.mcp",
        "--transport", "stdio",
        "--vault", str(vault_path),
    ]
    if write:
        args.append("--write")
    if full_data:
        args.append("--full-data")
    if credentials:
        args.append("--allow-credentials")
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(ROOT) + (os.pathsep + existing if existing else "")
    return StdioServerParameters(
        command=sys.executable,
        args=args,
        env=env,
        cwd=str(ROOT),
    )


@asynccontextmanager
async def open_stdio_session(
    vault_path: str | Path,
    *,
    write: bool = False,
    full_data: bool = False,
    credentials: bool = False,
) -> AsyncIterator[Any]:
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client

    params = stdio_params(
        vault_path, write=write, full_data=full_data, credentials=credentials
    )
    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            yield session


@asynccontextmanager
async def open_http_session(url: str, token: str | None) -> AsyncIterator[Any]:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    headers: dict[str, str] = {}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    async with streamablehttp_client(url, headers=headers) as (
        read_stream, write_stream, _get_session_id
    ):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            yield session


async def call_tool(session, name: str, arguments: dict[str, Any] | None = None):
    """Call one MCP tool and return ``(result, decoded_payload)``."""
    result = await session.call_tool(name, arguments or {})
    payload = json.loads(result.content[0].text)
    return result, payload


async def read_resource(session, uri: str) -> dict[str, Any]:
    result = await session.read_resource(uri)
    contents = getattr(result, "contents", None) or []
    if not contents:
        return {}
    text = getattr(contents[0], "text", "")
    return json.loads(text) if text else {}


def run_async(coro_fn):
    """Run an async test coroutine with a fresh event loop."""
    import asyncio

    return asyncio.run(coro_fn())


def assert_no_secrets(
    text: str, extra: tuple[str | Path, ...] = ()
) -> None:
    """Fail if any synthetic secret or raw identifier appears in ``text``."""
    for secret in (
        PASSWORD,
        DOB,
        GST_PASSWORD,
        TDS_PASSWORD,
        EMAIL,
        PAN,
        GSTIN,
    ) + tuple(str(item) for item in extra):
        assert secret not in text, f"secret leaked: {secret}"
