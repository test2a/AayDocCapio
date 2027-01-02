# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Redaction helpers for MCP tool results and audit records (F-75).

Everything returned by an MCP tool passes through :func:`redact` before it is
sent to a client or written to the audit log. Credentials, tokens, captcha
answers, portal raw data and personal identifiers are masked or removed.
Never import Qt or UI modules here.
"""

from __future__ import annotations

import re
from typing import Any

REDACTED = "[redacted]"
LOCAL_PATH = "[local path]"

_PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.IGNORECASE)
_GSTIN_RE = re.compile(
    r"\b\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]\b", re.IGNORECASE
)
_TAN_RE = re.compile(r"\b[A-Z]{4}[0-9]{5}[A-Z]\b", re.IGNORECASE)
_EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"
)
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=\-]{6,}")
_KEY_VALUE_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|passcode|dob|date_of_birth|token|secret|"
    r"captcha|otp|cookie|authorization)\s*([:=])\s*([^\s,;]+)"
)

# Keys whose values must never leave the server.
_SENSITIVE_KEY_RE = re.compile(
    r"(?i)(password|passwd|passcode|^pwd$|secret|token|captcha|^otp$|"
    r"cookie|authorization|api[_-]?key|access[_-]?key|private[_-]?key|"
    r"credential|^dob$|birth|session[_-]?id|^auth$)"
)

# Keys that carry raw portal responses; these are dropped entirely.
_RAW_KEYS = frozenset({
    "raw",
    "raw_data",
    "raw_response",
    "raw_payload",
    "raw_portal",
    "portal_payload",
    "portal_response",
    "payload",
    "response_body",
    "html",
    "cookies",
    "storage_state",
})

# Keys that carry local absolute paths or server download links.
_LOCAL_PATH_KEYS = frozenset({
    "output_dir",
    "download_url",
    "abs_path",
    "full_path",
    "local_path",
    "folder_path",
    "file_path",
    "client_dir",
    "temp_dir",
    "workbook_path",
})

# Fields to drop from e-proceedings records (join links / passwords / videos).
PROCEEDING_SECRET_KEYS = frozenset({
    "join_link",
    "vc_link",
    "vc_url",
    "vc_password",
    "meeting_password",
    "recording_url",
    "recording_links",
    "recordings",
    "transcript",
    "raw",
    "download_url",
})


def mask_pan(value: Any) -> str:
    pan = str(value or "").strip()
    if not pan:
        return ""
    return pan[:3] + "XXXXXXX" if len(pan) >= 3 else "UNKNOWN"


def mask_gstin(value: Any) -> str:
    gstin = str(value or "").strip()
    if not gstin:
        return ""
    if len(gstin) <= 5:
        return "X" * len(gstin)
    return gstin[:2] + "X" * max(0, len(gstin) - 4) + gstin[-2:]


def mask_tan(value: Any) -> str:
    tan = str(value or "").strip()
    if not tan:
        return ""
    if len(tan) <= 4:
        return "X" * len(tan)
    return tan[:2] + "X" * (len(tan) - 3) + tan[-1]


def mask_email(value: Any) -> str:
    email = str(value or "").strip()
    if not email or "@" not in email:
        return ""
    local, _, domain = email.partition("@")
    first = local[:1] or "*"
    return f"{first}***@{domain}"


def redact_text(value: Any) -> str:
    """Mask identifiers and secret-like ``key=value`` pairs in free text."""
    text = "" if value is None else str(value)
    if not text:
        return text
    text = _BEARER_RE.sub("Bearer " + REDACTED, text)
    text = _KEY_VALUE_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", text)

    def _mask_pan_match(match: re.Match[str]) -> str:
        return mask_pan(match.group(0))

    def _mask_gstin_match(match: re.Match[str]) -> str:
        return mask_gstin(match.group(0))

    def _mask_tan_match(match: re.Match[str]) -> str:
        return mask_tan(match.group(0))

    def _mask_email_match(match: re.Match[str]) -> str:
        return mask_email(match.group(0))

    # GSTIN before PAN: a GSTIN embeds a PAN-like sequence inside it.
    text = _GSTIN_RE.sub(_mask_gstin_match, text)
    text = _PAN_RE.sub(_mask_pan_match, text)
    text = _TAN_RE.sub(_mask_tan_match, text)
    text = _EMAIL_RE.sub(_mask_email_match, text)
    return text


def is_sensitive_key(key: str) -> bool:
    return bool(_SENSITIVE_KEY_RE.search(str(key or "")))


def redact(value: Any, *, _depth: int = 0) -> Any:
    """Recursively redact a JSON-like value so it is safe to return or log."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if _depth > 20:
        return REDACTED
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, bytes):
        return REDACTED
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for raw_key, item in value.items():
            key = str(raw_key)
            lowered = key.lower()
            if lowered in _RAW_KEYS:
                continue
            if key in PROCEEDING_SECRET_KEYS:
                continue
            if is_sensitive_key(key):
                # Booleans such as ``has_it_credential`` do not leak secrets.
                if isinstance(item, bool):
                    cleaned[key] = item
                else:
                    cleaned[key] = REDACTED
                continue
            if lowered in _LOCAL_PATH_KEYS:
                cleaned[key] = LOCAL_PATH
                continue
            cleaned[key] = redact(item, _depth=_depth + 1)
        return cleaned
    if isinstance(value, (list, tuple, set)):
        return [redact(item, _depth=_depth + 1) for item in value]
    # Dataclasses, Pydantic models and other objects with a dict view.
    for attr in ("model_dump", "dict", "to_dict"):
        method = getattr(value, attr, None)
        if callable(method):
            try:
                return redact(method(), _depth=_depth + 1)
            except Exception:
                pass
    return redact_text(value)


def safe_file_entries(files: Any) -> list[dict[str, Any]]:
    """Return relative file metadata only (name, relative path, format)."""
    entries: list[dict[str, Any]] = []
    for item in files or []:
        if isinstance(item, dict):
            rel = str(item.get("rel_path") or item.get("path") or "")
            name = str(item.get("name") or "")
            fmt = str(item.get("format") or "")
        else:
            rel = str(getattr(item, "rel_path", "") or "")
            name = ""
            fmt = str(getattr(item, "format", "") or "")
        rel = rel.replace("\\", "/").lstrip("/")
        if not name and rel:
            name = rel.rsplit("/", 1)[-1]
        if rel or name:
            entries.append({"name": name, "rel_path": rel, "format": fmt})
    return entries
