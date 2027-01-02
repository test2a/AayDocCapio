# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared wrong-credential helpers for the desktop and web apps (F-76).

Every login rejection goes through :func:`report_credential_failure` so that
the vault metadata, the sync-exclusion boolean and the notification event stay
in one place. Portal identifiers are canonical here:

``income_tax`` / ``gst`` / ``tds``.

Nothing in this module stores or publishes a password.
"""

from __future__ import annotations

import datetime
import re
from typing import Any

from core import credential_events

PORTAL_LABELS: dict[str, str] = {
    "income_tax": "Income Tax",
    "gst": "GST",
    "tds": "TDS",
}
PORTALS = tuple(PORTAL_LABELS)

_PORTAL_ALIASES = {
    "income_tax": "income_tax",
    "income-tax": "income_tax",
    "income tax": "income_tax",
    "incometax": "income_tax",
    "it": "income_tax",
    "itd": "income_tax",
    "gst": "gst",
    "gst_portal": "gst",
    "tds": "tds",
    "traces": "tds",
    "tds_traces": "tds",
}

_DEFAULT_REASON = "Portal rejected the saved credentials."
_MAX_REASON = 200
_TAG_RE = re.compile(r"<[^>]*>")
_SPACE_RE = re.compile(r"\s+")


def normalise_portal(portal: Any) -> str:
    """Return the canonical portal id, or ``""`` for an unknown portal."""
    key = str(portal or "").strip().lower()
    if not key:
        return ""
    if key in _PORTAL_ALIASES:
        return _PORTAL_ALIASES[key]
    underscored = key.replace("-", "_").replace(" ", "_")
    return _PORTAL_ALIASES.get(underscored, "")


def portal_label(portal: Any) -> str:
    canonical = normalise_portal(portal)
    if canonical:
        return PORTAL_LABELS[canonical]
    text = str(portal or "").strip()
    return text or "Portal"


def sanitise_reason(reason: Any, portal: Any = None) -> str:
    """Plain, short failure reason that is safe to store or display."""
    text = str(reason or "")
    text = _TAG_RE.sub(" ", text)
    text = _SPACE_RE.sub(" ", text).strip()
    if not text:
        text = _DEFAULT_REASON
    if len(text) > _MAX_REASON:
        text = text[:_MAX_REASON - 1].rstrip() + "…"
    return text


def client_key(client: dict[str, Any] | None) -> str:
    """Stable identity key matching ``automation.eproc_scheduler.client_key``.

    PAN when present, else ``GST:<username>``, else ``TDS:<username>``, else
    the client id or ``NAME:<name>``.
    """
    if not isinstance(client, dict):
        return ""
    pan = str(client.get("pan") or "").strip().upper()
    if pan:
        return pan
    gst_user = str(client.get("gst_username") or "").strip().upper()
    if gst_user:
        return f"GST:{gst_user}"
    tds_user = str(client.get("tds_username") or "").strip().upper()
    if tds_user:
        return f"TDS:{tds_user}"
    client_id = str(client.get("id") or "").strip()
    if client_id:
        return client_id
    name = str(client.get("name") or "").strip().upper()
    return f"NAME:{name}" if name else ""


def portal_username(client: dict[str, Any], portal: Any) -> str:
    canonical = normalise_portal(portal)
    if canonical == "gst":
        return str(client.get("gst_username") or "").strip()
    if canonical == "tds":
        return str(client.get("tds_username") or "").strip()
    if canonical == "income_tax":
        return str(client.get("pan") or "").strip().upper()
    return ""


def infer_portals(client: dict[str, Any]) -> list[str]:
    """Portals a client belongs to, used for legacy flags without metadata."""
    if not isinstance(client, dict):
        return ["income_tax"]

    def enabled(field: str, has_creds: bool) -> bool:
        value = client.get(field)
        return has_creds if value is None else bool(value) and has_creds

    pan = str(client.get("pan") or "").strip()
    id_type = str(client.get("id_type") or "").strip().upper()
    if not id_type and pan:
        id_type = "PAN"
    has_it = bool(
        id_type == "PAN"
        and pan
        and (client.get("password") or client.get("password_enc"))
    )
    has_gst = bool(
        (client.get("gst_username") or "")
        and (client.get("gst_password") or client.get("gst_password_enc"))
    )
    has_tds = bool(
        (client.get("tds_username") or "")
        and (client.get("tds_password") or client.get("tds_password_enc"))
    )
    found: list[str] = []
    if enabled("enable_income_tax", has_it):
        found.append("income_tax")
    if enabled("enable_gst", has_gst):
        found.append("gst")
    if enabled("enable_tds", has_tds):
        found.append("tds")
    if found:
        return found
    # Last resort for a legacy record with a bare flag and sparse fields.
    if client.get("gst_username") and client.get("enable_income_tax") is False:
        return ["gst"]
    if client.get("tds_username") and client.get("enable_income_tax") is False:
        return ["tds"]
    return ["income_tax"]


def report_credential_failure(
    vault: Any,
    client: dict[str, Any] | str | None,
    portal: Any,
    reason: str = "",
) -> bool:
    """Record a portal rejection and publish a notification event.

    ``client`` may be the client dict or its vault key. Returns ``True`` when a
    matching vault entry was updated. Never raises for a missing vault or key;
    call sites run inside batch workers and must not fail the whole batch.
    """
    if vault is None:
        return False
    canonical = normalise_portal(portal)
    if not canonical:
        raise ValueError(f"Unknown portal: {portal!r}")
    if isinstance(client, dict):
        key = client_key(client)
        client_id = str(client.get("id") or "")
        client_name = str(client.get("name") or "")
    else:
        key = str(client or "").strip()
        client_id = ""
        client_name = ""
    if not key:
        return False
    clean_reason = sanitise_reason(reason, canonical)
    try:
        found = bool(vault.record_credential_failure(key, canonical, clean_reason))
    except Exception:
        return False
    if not found:
        return False
    row: dict[str, Any] | None = None
    try:
        rows = vault.get_credential_failures(key)
        row = next(
            (r for r in rows if r.get("portal") == canonical), None
        )
    except Exception:
        row = None
    if row:
        client_id = row.get("client_id") or client_id
        client_name = row.get("name") or client_name
        flagged_at = row.get("flagged_at") or ""
        last_attempt = row.get("last_attempt") or ""
        stored_reason = row.get("reason") or clean_reason
        key = row.get("client_key") or key
    else:
        now = datetime.datetime.now().isoformat(timespec="seconds")
        flagged_at = now
        last_attempt = now
        stored_reason = clean_reason
    credential_events.publish({
        "type": "credential_failure",
        "client_id": client_id,
        "client_key": key,
        "client_name": client_name,
        "portal": canonical,
        "portal_label": portal_label(canonical),
        "flagged_at": flagged_at,
        "last_attempt": last_attempt,
        "reason": stored_reason,
    })
    return True


def clear_credential_flags(
    vault: Any,
    client: dict[str, Any] | str | None,
    portal: Any = None,
) -> bool:
    """Clear one portal's failure (or all portals) for a client."""
    if vault is None:
        return False
    key = client_key(client) if isinstance(client, dict) else str(client or "").strip()
    if not key:
        return False
    canonical = None
    if portal is not None:
        canonical = normalise_portal(portal)
        if not canonical:
            raise ValueError(f"Unknown portal: {portal!r}")
    return bool(vault.clear_credential_failure(key, canonical))


def latest_failure_row(
    rows: Any,
    event: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Pick the failure row to surface in a banner/list notice.

    When ``event`` is supplied (a freshly published hub event), prefer the
    matching stored row so the banner reflects timestamps and reasons from the
    vault; fall back to the event itself if the row is not visible yet. Without
    an event, return the row with the most recent attempt timestamp.
    """
    clean_rows = [dict(r) for r in (rows or []) if isinstance(r, dict)]
    if event:
        portal = normalise_portal(event.get("portal"))
        client_id = str(event.get("client_id") or "")
        client_key = str(event.get("client_key") or "")
        for row in clean_rows:
            if portal and normalise_portal(row.get("portal")) != portal:
                continue
            if client_id and str(row.get("client_id") or "") == client_id:
                return row
            if not client_id and client_key and str(
                    row.get("client_key") or "") == client_key:
                return row
        return {
            "client_id": client_id,
            "client_key": client_key,
            "name": str(event.get("client_name") or client_key or ""),
            "portal": portal,
            "portal_label": str(
                event.get("portal_label") or portal_label(portal)),
            "reason": str(event.get("reason") or ""),
            "flagged_at": str(event.get("flagged_at") or ""),
            "last_attempt": str(event.get("last_attempt") or ""),
        }
    if not clean_rows:
        return None
    return max(
        clean_rows,
        key=lambda r: str(r.get("last_attempt") or r.get("flagged_at") or ""),
    )


def format_failure_notice(event: dict[str, Any]) -> str:
    """Plain-English one-line notice for a failure event (no secrets)."""
    name = str(event.get("client_name") or event.get("name")
               or event.get("client_key") or "A client")
    label = str(event.get("portal_label") or portal_label(event.get("portal")))
    return (
        f"{name}: the {label} portal rejected the saved credentials. "
        "Update the password to resume automatic sync."
    )
