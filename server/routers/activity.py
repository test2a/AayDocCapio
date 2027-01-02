# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Activity log API (email log + download jobs) for the web interface (F-74 Phase 3)."""

from __future__ import annotations

import os
import re

from fastapi import APIRouter, Depends, Request, Response

import config
from automation import emailer
from server.auth import Session
from server.routers._deps import get_ctx, require_auth_dep

router = APIRouter(prefix="/api/activity", tags=["activity"])

_PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.IGNORECASE)
_SECRET_PAIR_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|dob|token|secret|access[_-]?token|api[_-]?key)"
    r"\s*[:=]\s*(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)",
)
_WIN_PATH_RE = re.compile(r"(?i)(?<![A-Za-z0-9_])(?:[A-Z]:\\|\\\\)[^\r\n]*")
_POSIX_PATH_RE = re.compile(
    r"(?<![:/\w])/(?:Users|home|var|tmp|opt|srv|etc|root|mnt|Volumes)/[^\r\n]*",
)


def _redact_line(line: str) -> str:
    line = _WIN_PATH_RE.sub("[path]", line)
    line = _POSIX_PATH_RE.sub("[path]", line)
    line = _SECRET_PAIR_RE.sub(lambda m: f"{m.group(1)}=[hidden]", line)
    line = _PAN_RE.sub(lambda m: m.group(0)[:3] + "XXXXXXX", line)
    return line


def _read_tail_lines(path: str, limit: int, max_bytes: int = 262144) -> list[str]:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            start = max(0, size - max_bytes)
            fh.seek(start)
            data = fh.read()
    except OSError:
        return []
    lines = data.decode("utf-8", errors="ignore").splitlines()
    if start > 0 and lines:
        lines = lines[1:]
    return lines[-limit:] if limit > 0 else []


def _read_app_log(limit: int) -> list[str]:
    path = os.path.join(config._app_dir(), "app.log")
    return [_redact_line(line) for line in _read_tail_lines(path, limit)]


def _read_email_log(limit: int) -> list[str]:
    try:
        path = emailer._email_log_path()
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            lines = fh.read().splitlines()
    except OSError:
        lines = []
    return [_redact_line(line) for line in lines[-limit:]]


@router.get("")
def get_activity(request: Request, response: Response, limit: int = 200,
                 _session: Session = Depends(require_auth_dep)):
    ctx = get_ctx(request)
    try:
        clamped = int(limit)
    except (TypeError, ValueError):
        clamped = 200
    clamped = max(1, min(clamped, 1000))

    email_log = _read_email_log(clamped)
    app_log = _read_app_log(clamped)
    jobs = getattr(ctx, "jobs", None)
    if jobs is not None:
        job_list = jobs.list_jobs(limit=min(clamped, 50))
    else:
        job_list = []
    return {"email_log": email_log, "app_log": app_log, "jobs": job_list}
