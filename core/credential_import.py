# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wrong-credentials list export and import-back (F-76).

The export has one row per client/portal and a blank ``New Password`` column.
Current passwords are never written. An offline edited copy can be imported
back through CSV or XLSX; each valid row updates only that portal's password,
clears that portal's failure flag and reports row-level outcomes without ever
echoing a password.

The module is Qt-free so the desktop dialog and the web API share one parser
and applier.
"""

from __future__ import annotations

import csv
import io
from typing import Any

from core.credential_health import (
    normalise_portal,
    portal_label,
    sanitise_reason,
)

EXPORT_COLUMNS = [
    "Client ID",
    "Name",
    "PAN",
    "GST Username",
    "TDS Username",
    "Portal",
    "Username",
    "First Flagged",
    "Last Failed Attempt",
    "Reason",
    "New Password",
]

_HEADER_ALIASES = {
    "client id": "Client ID",
    "clientid": "Client ID",
    "client_id": "Client ID",
    "name": "Name",
    "client name": "Name",
    "pan": "PAN",
    "gst username": "GST Username",
    "gst_username": "GST Username",
    "gstuser": "GST Username",
    "tds username": "TDS Username",
    "tds_username": "TDS Username",
    "tdsuser": "TDS Username",
    "portal": "Portal",
    "username": "Username",
    "login": "Username",
    "first flagged": "First Flagged",
    "first_flagged": "First Flagged",
    "flagged at": "First Flagged",
    "last failed attempt": "Last Failed Attempt",
    "last_failed_attempt": "Last Failed Attempt",
    "last attempt": "Last Failed Attempt",
    "reason": "Reason",
    "failure reason": "Reason",
    "new password": "New Password",
    "new_password": "New Password",
    "newpassword": "New Password",
}

_REQUIRED_HEADERS = ("Portal", "New Password")
_IDENTITY_HEADERS = (
    "Client ID", "PAN", "GST Username", "TDS Username", "Username",
)
_MAX_SAFE_EDGE = 240


class CredentialImportError(ValueError):
    """The uploaded/selected file cannot be parsed as a wrong-list export."""


def build_wrong_rows(vault: Any) -> list[dict[str, str]]:
    """Rows for the consolidated wrong-credentials list/export."""
    rows: list[dict[str, str]] = []
    for item in vault.get_credential_failures():
        rows.append({
            "Client ID": str(item.get("client_id") or ""),
            "Name": str(item.get("name") or ""),
            "PAN": str(item.get("pan") or ""),
            "GST Username": str(item.get("gst_username") or ""),
            "TDS Username": str(item.get("tds_username") or ""),
            "Portal": portal_label(item.get("portal")),
            "Username": str(item.get("username") or ""),
            "First Flagged": str(item.get("flagged_at") or ""),
            "Last Failed Attempt": str(item.get("last_attempt") or ""),
            "Reason": str(item.get("reason") or ""),
            "New Password": "",
        })
    return rows


def wrong_list_items(vault: Any) -> list[dict[str, Any]]:
    """Structured list for the web/desktop tables (no secrets)."""
    items = []
    for row in vault.get_credential_failures():
        items.append({
            "client_id": row.get("client_id", ""),
            "name": row.get("name", ""),
            "pan": row.get("pan", ""),
            "gst_username": row.get("gst_username", ""),
            "tds_username": row.get("tds_username", ""),
            "client_key": row.get("client_key", ""),
            "portal": row.get("portal", ""),
            "portal_label": row.get("portal_label", ""),
            "username": row.get("username", ""),
            "flagged_at": row.get("flagged_at", ""),
            "last_attempt": row.get("last_attempt", ""),
            "reason": row.get("reason", ""),
            "legacy": bool(row.get("legacy")),
        })
    return items


def export_bytes(rows: list[dict[str, Any]], fmt: str = "csv") -> bytes:
    """Serialise rows as CSV or XLSX bytes."""
    kind = str(fmt or "").strip().lower()
    if kind == "csv":
        return _export_csv(rows)
    if kind == "xlsx":
        return _export_xlsx(rows)
    raise ValueError("Unsupported export format. Use csv or xlsx.")


def write_export(path: str, rows: list[dict[str, Any]], fmt: str = None) -> str:
    """Write an export file to ``path``; format inferred from extension."""
    target = str(path or "")
    if not fmt:
        fmt = "xlsx" if target.lower().endswith(".xlsx") else "csv"
    data = export_bytes(rows, fmt)
    with open(target, "wb") as handle:
        handle.write(data)
    return target


def _export_csv(rows: list[dict[str, Any]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(EXPORT_COLUMNS)
    for row in rows:
        writer.writerow([str(row.get(col, "") or "") for col in EXPORT_COLUMNS])
    return buffer.getvalue().encode("utf-8-sig")


def _export_xlsx(rows: list[dict[str, Any]]) -> bytes:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except Exception as exc:  # pragma: no cover - dependency present in app
        raise CredentialImportError(
            "XLSX support is not available in this installation."
        ) from exc
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Wrong Credentials"
    sheet.append(EXPORT_COLUMNS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append([str(row.get(col, "") or "") for col in EXPORT_COLUMNS])
    widths = {
        "A": 38, "B": 28, "C": 14, "D": 18, "E": 18, "F": 14,
        "G": 18, "H": 22, "I": 22, "J": 42, "K": 18,
    }
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if hasattr(value, "isoformat"):
        try:
            return str(value.isoformat())
        except Exception:
            pass
    return str(value)


def _normalise_header(value: Any) -> str:
    text = _cell_text(value).strip().lower()
    text = " ".join(text.replace("_", " ").split())
    return _HEADER_ALIASES.get(text, "")


def _decode_csv(data: bytes) -> list[list[str]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    try:
        reader = csv.reader(io.StringIO(text, newline=""))
        return [list(row) for row in reader]
    except csv.Error as exc:
        raise CredentialImportError("The CSV file could not be read.") from exc


def _decode_xlsx(data: bytes) -> list[list[str]]:
    try:
        from openpyxl import load_workbook
    except Exception as exc:  # pragma: no cover
        raise CredentialImportError(
            "XLSX support is not available in this installation."
        ) from exc
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        sheet = workbook.active
        rows = [
            [_cell_text(cell) for cell in row]
            for row in sheet.iter_rows(values_only=True)
        ]
        workbook.close()
        return rows
    except Exception as exc:
        raise CredentialImportError(
            "The file could not be read as an XLSX workbook."
        ) from exc


def parse_import_file(data: bytes, filename: str = "") -> list[tuple[int, dict[str, str]]]:
    """Parse CSV/XLSX bytes into ``(row_number, record)`` pairs."""
    if not data:
        raise CredentialImportError("The file is empty.")
    name = str(filename or "").lower()
    is_xlsx = name.endswith(".xlsx") or data[:4] == b"PK\x03\x04"
    raw_rows = _decode_xlsx(data) if is_xlsx else _decode_csv(data)
    # Drop trailing empty rows and locate the header row.
    while raw_rows and not any(_cell_text(c).strip() for c in raw_rows[-1]):
        raw_rows.pop()
    if not raw_rows:
        raise CredentialImportError("The file is empty.")
    header_row = raw_rows[0]
    headers: list[str] = []
    for cell in header_row:
        headers.append(_normalise_header(cell))
    present = {h for h in headers if h}
    missing = [h for h in _REQUIRED_HEADERS if h not in present]
    if missing:
        raise CredentialImportError(
            "The file is missing required column(s): " + ", ".join(missing) + "."
        )
    if not any(h in present for h in _IDENTITY_HEADERS):
        raise CredentialImportError(
            "The file needs at least one client identity column "
            "(Client ID, PAN, GST Username, TDS Username or Username)."
        )
    parsed: list[tuple[int, dict[str, str]]] = []
    for index, raw in enumerate(raw_rows[1:], start=2):
        if not any(_cell_text(cell).strip() for cell in raw):
            continue
        record: dict[str, str] = {}
        for col_index, header in enumerate(headers):
            if not header:
                continue
            cell = raw[col_index] if col_index < len(raw) else ""
            text = _cell_text(cell)
            if header == "New Password":
                record[header] = text
            else:
                record[header] = text.strip()
        parsed.append((index, record))
    return parsed


def _safe_reason(text: Any, portal: Any = None) -> str:
    reason = sanitise_reason(text, portal)
    if len(reason) > _MAX_SAFE_EDGE:
        reason = reason[:_MAX_SAFE_EDGE - 1].rstrip() + "…"
    return reason


def _portal_configured(entry: dict[str, Any], portal: str) -> bool:
    if portal == "income_tax":
        pan = str(entry.get("pan") or "").strip()
        if not pan:
            return False
        return entry.get("enable_income_tax") is not False
    if portal == "gst":
        if not str(entry.get("gst_username") or "").strip():
            return False
        return entry.get("enable_gst") is not False
    if portal == "tds":
        if not str(entry.get("tds_username") or "").strip():
            return False
        return entry.get("enable_tds") is not False
    return False


def _match_client(
    clients: list[dict[str, Any]],
    portal: str,
    record: dict[str, str],
) -> dict[str, Any] | None:
    client_id = str(record.get("Client ID") or "").strip()
    if client_id:
        for entry in clients:
            if str(entry.get("id") or "") == client_id:
                return entry
        return None
    if portal == "income_tax":
        lookup = (record.get("PAN") or record.get("Username") or "").strip().upper()
        if not lookup:
            return None
        for entry in clients:
            if str(entry.get("pan") or "").strip().upper() == lookup:
                return entry
        return None
    if portal == "gst":
        lookup = (
            record.get("GST Username") or record.get("Username") or ""
        ).strip().upper()
        if not lookup:
            return None
        for entry in clients:
            if str(entry.get("gst_username") or "").strip().upper() == lookup:
                return entry
        return None
    if portal == "tds":
        lookup = (
            record.get("TDS Username") or record.get("Username") or ""
        ).strip().upper()
        if not lookup:
            return None
        for entry in clients:
            if str(entry.get("tds_username") or "").strip().upper() == lookup:
                return entry
        return None
    return None


def _row_label(record: dict[str, str]) -> str:
    return str(record.get("Name") or record.get("PAN") or "").strip()


def _row_username(record: dict[str, str], portal: str) -> str:
    supplied = str(record.get("Username") or "").strip()
    if portal == "gst" and not supplied:
        supplied = str(record.get("GST Username") or "").strip()
    elif portal == "tds" and not supplied:
        supplied = str(record.get("TDS Username") or "").strip()
    elif portal == "income_tax" and not supplied:
        supplied = str(record.get("PAN") or "").strip()
    return supplied


def _apply_target(
    vault: Any,
    entry_id: str,
    portal: str,
    record: dict[str, str],
    new_password: str,
) -> None:
    """Update one portal's credential through the vault's normal save path.

    Re-reads the client right before saving so that several rows for the same
    client (e.g. Income Tax + GST) never write stale passwords back.
    """
    entry = next(
        (c for c in vault.get_all_assessees()
         if str(c.get("id") or "") == str(entry_id or "")),
        None,
    )
    if entry is None:
        raise ValueError("The client could not be found when applying the update.")
    username = _row_username(record, portal)
    kwargs: dict[str, Any] = {
        "name": str(entry.get("name") or ""),
        "pan": str(entry.get("pan") or ""),
        "dob": str(entry.get("dob") or ""),
        "password": str(entry.get("password") or ""),
        "assessee_id": str(entry.get("id") or ""),
        "email": str(entry.get("email") or ""),
        "cc": str(entry.get("cc") or ""),
        "group": str(entry.get("group") or ""),
        "gst_username": str(entry.get("gst_username") or ""),
        "gst_password": str(entry.get("gst_password") or ""),
        "tds_username": str(entry.get("tds_username") or ""),
        "tds_password": str(entry.get("tds_password") or ""),
    }
    for flag in ("enable_income_tax", "enable_gst", "enable_tds"):
        if flag in entry:
            kwargs[flag] = entry.get(flag)
    if portal == "income_tax":
        kwargs["password"] = new_password
        if username:
            kwargs["pan"] = username.upper()
    elif portal == "gst":
        kwargs["gst_password"] = new_password
        if username:
            kwargs["gst_username"] = username
    elif portal == "tds":
        kwargs["tds_password"] = new_password
        if username:
            kwargs["tds_username"] = username
    vault.add_update_assessee(**kwargs)
    vault.clear_credential_failure(str(entry.get("id") or ""), portal)


def apply_import_rows(
    vault: Any,
    parsed_rows: list[tuple[int, dict[str, str]]],
) -> dict[str, list[dict[str, Any]]]:
    """Validate and apply parsed rows, returning updated/unmatched/invalid."""
    report: dict[str, list[dict[str, Any]]] = {
        "updated": [], "unmatched": [], "invalid": [],
    }
    clients = vault.get_all_assessees()
    pending: list[dict[str, Any]] = []

    for row_number, record in parsed_rows:
        portal_raw = str(record.get("Portal") or "").strip()
        portal = normalise_portal(portal_raw)
        label = _row_label(record)
        base = {
            "row": row_number,
            "client": label,
            "portal": portal_label(portal) if portal else portal_raw,
        }
        if not portal:
            report["invalid"].append({
                **base,
                "reason": "Unknown portal; use Income Tax, GST or TDS.",
            })
            continue
        new_password = str(record.get("New Password") or "")
        if not new_password.strip():
            report["invalid"].append({
                **base,
                "reason": "New password is required.",
            })
            continue
        if len(new_password) < 4:
            report["invalid"].append({
                **base,
                "reason": "Password is too short (minimum 4 characters).",
            })
            continue
        entry = _match_client(clients, portal, record)
        if entry is None:
            report["unmatched"].append({
                **base,
                "reason": "No matching client was found for this portal login.",
            })
            continue
        if not _portal_configured(entry, portal):
            report["unmatched"].append({
                **base,
                "reason": f"Client is not set up for {portal_label(portal)}.",
            })
            continue
        pending.append({
            "row": row_number,
            "record": record,
            "portal": portal,
            "entry_id": str(entry.get("id") or ""),
            "new_password": new_password,
            "base": base,
        })

    # Detect duplicates before writing anything so conflicting rows never
    # leave a partial update behind.
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in pending:
        key = (item["entry_id"], item["portal"])
        groups.setdefault(key, []).append(item)
    blocked: set[int] = set()
    for items in groups.values():
        if len(items) < 2:
            continue
        signatures = {
            (
                item["new_password"],
                _row_username(item["record"], item["portal"]),
            )
            for item in items
        }
        if len(signatures) > 1:
            for item in items:
                blocked.add(item["row"])
                report["invalid"].append({
                    **item["base"],
                    "reason": "Conflicting duplicate rows for the same client and portal.",
                })
        else:
            for item in items[1:]:
                blocked.add(item["row"])
                report["invalid"].append({
                    **item["base"],
                    "reason": "Duplicate row for the same client and portal.",
                })

    for item in pending:
        if item["row"] in blocked:
            continue
        portal = item["portal"]
        entry_id = item["entry_id"]
        base = item["base"]
        try:
            _apply_target(
                vault, entry_id, portal, item["record"], item["new_password"],
            )
        except Exception as exc:
            report["invalid"].append({
                **base,
                "reason": _safe_reason(str(exc), portal),
            })
            continue
        report["updated"].append({
            **base,
            "client_id": entry_id,
            "message": f"{portal_label(portal)} password updated; warning cleared.",
        })
    return report


def import_credentials(
    vault: Any,
    data: bytes,
    filename: str = "",
) -> dict[str, list[dict[str, Any]]]:
    """Parse and apply an uploaded/selected wrong-credentials file."""
    parsed = parse_import_file(data, filename)
    return apply_import_rows(vault, parsed)


def format_import_report(report: dict[str, list[dict[str, Any]]]) -> str:
    """Plain-text import report for the desktop dialog (never passwords)."""
    report = report or {}
    updated = list(report.get("updated") or [])
    unmatched = list(report.get("unmatched") or [])
    invalid = list(report.get("invalid") or [])
    lines = [
        f"Updated: {len(updated)}",
        f"Unmatched: {len(unmatched)}",
        f"Invalid: {len(invalid)}",
    ]
    for key, title in (("updated", "Updated"),
                       ("unmatched", "Unmatched"),
                       ("invalid", "Invalid")):
        for item in report.get(key) or []:
            row = item.get("row")
            prefix = f"Row {row}: " if row not in (None, "") else ""
            client = str(item.get("client") or "").strip()
            portal = str(item.get("portal") or "").strip()
            detail = str(item.get("reason") or item.get("message") or "").strip()
            parts = [part for part in (client, portal, detail) if part]
            lines.append(f"- {title} - {prefix}" + " | ".join(parts))
    return "\n".join(lines)
