# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dedicated credential tools for the MCP server (F-76).

These tools are the only place MCP may return stored portal passwords. They
are refused unless the separate, default-off ``mcp_allow_credentials`` setting
is enabled. ``credentials_upsert`` additionally needs write mode and
``confirm: true``. Every call is audited by the registry with the touched
client id(s); passwords never enter the audit log or error details.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from core import credential_events
from core.credential_health import client_key, portal_label
from core.credential_import import wrong_list_items

from .registry import (
    INVALID_ARGUMENTS,
    NOT_FOUND,
    ToolError,
    ToolRegistry,
    ToolSpec,
    object_schema,
)
from .tools_clients import (
    _CLIENT_ID,
    _call,
    _client_summary,
    _from_http,
    require_client,
)

# Fields a caller may pass to create/update a client through credentials_upsert.
_CREDENTIAL_FIELDS = (
    "name",
    "pan",
    "dob",
    "password",
    "email",
    "cc",
    "group",
    "gst_username",
    "gst_password",
    "tds_username",
    "tds_password",
    "enable_income_tax",
    "enable_gst",
    "enable_tds",
)

_PORTAL_CREDENTIAL_FIELDS = {
    "income_tax": ("password",),
    "gst": ("gst_username", "gst_password"),
    "tds": ("tds_username", "tds_password"),
}


def _wrong_entries_by_client(vault) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in wrong_list_items(vault):
        grouped.setdefault(str(item.get("client_id") or ""), []).append(item)
    return grouped


def _credential_record(
    record: dict[str, Any],
    failures: list[dict[str, Any]],
) -> dict[str, Any]:
    """Full credential view for one client (passwords included)."""
    return {
        "id": str(record.get("id") or ""),
        "name": str(record.get("name") or ""),
        "pan": str(record.get("pan") or ""),
        "id_type": str(record.get("id_type") or ""),
        "email": str(record.get("email") or ""),
        "cc": str(record.get("cc") or ""),
        "group": str(record.get("group") or ""),
        "dob": str(record.get("dob") or ""),
        "enable_income_tax": bool(record.get("enable_income_tax", True)),
        "enable_gst": bool(record.get("enable_gst", False)),
        "enable_tds": bool(record.get("enable_tds", False)),
        "credential_invalid": bool(record.get("credential_invalid", False)),
        "password": str(record.get("password") or ""),
        "gst_username": str(record.get("gst_username") or ""),
        "gst_password": str(record.get("gst_password") or ""),
        "tds_username": str(record.get("tds_username") or ""),
        "tds_password": str(record.get("tds_password") or ""),
        "portals": {
            "income_tax": {
                "enabled": bool(record.get("enable_income_tax", True)),
                "username": str(record.get("pan") or ""),
                "password": str(record.get("password") or ""),
            },
            "gst": {
                "enabled": bool(record.get("enable_gst", False)),
                "username": str(record.get("gst_username") or ""),
                "password": str(record.get("gst_password") or ""),
            },
            "tds": {
                "enabled": bool(record.get("enable_tds", False)),
                "username": str(record.get("tds_username") or ""),
                "password": str(record.get("tds_password") or ""),
            },
        },
        "wrong_credentials": [
            {
                "portal": item.get("portal", ""),
                "portal_label": item.get("portal_label", ""),
                "username": item.get("username", ""),
                "flagged_at": item.get("flagged_at", ""),
                "last_attempt": item.get("last_attempt", ""),
                "reason": item.get("reason", ""),
                "legacy": bool(item.get("legacy")),
            }
            for item in failures
        ],
    }


def tool_credentials_get(ctx, args: dict[str, Any]) -> dict[str, Any]:
    client_id = str(args.get("client_id") or args.get("id") or "").strip()
    failures = _wrong_entries_by_client(ctx.vault)
    if client_id:
        record = require_client(ctx.vault, client_id)
        rows = [_credential_record(record, failures.get(client_id, []))]
    else:
        rows = [
            _credential_record(record, failures.get(str(record.get("id") or ""), []))
            for record in ctx.vault.get_all_assessees()
            if isinstance(record, dict)
        ]
        rows.sort(key=lambda item: (item["name"].lower(), item["id"]))
    return {"clients": rows, "count": len(rows)}


def tool_credentials_wrong_list(ctx, args: dict[str, Any]) -> dict[str, Any]:
    items = wrong_list_items(ctx.vault)
    items.sort(
        key=lambda item: (
            str(item.get("name") or "").lower(),
            str(item.get("portal") or ""),
            str(item.get("client_id") or ""),
        )
    )
    return {"items": items, "count": len(items)}


def _touched_portals(args: dict[str, Any]) -> list[str]:
    touched: list[str] = []
    for portal, fields in _PORTAL_CREDENTIAL_FIELDS.items():
        if any(field in args for field in fields):
            touched.append(portal)
    return touched


def tool_credentials_upsert(ctx, args: dict[str, Any]) -> dict[str, Any]:
    from server.routers.clients import ClientInput
    from server.routers import clients as clients_router

    client_id = str(args.get("id") or args.get("client_id") or "").strip()
    existing = (
        _call(clients_router._find_client, ctx.vault, client_id)
        if client_id
        else None
    )
    if client_id and existing is None:
        raise ToolError(NOT_FOUND, "Client not found.")
    if args.get("id") and args.get("client_id"):
        if str(args["id"]).strip() != str(args["client_id"]).strip():
            raise ToolError(
                INVALID_ARGUMENTS,
                "Pass only one client id (id or client_id), not two different values.",
            )

    values: dict[str, Any] = {}
    for name in _CREDENTIAL_FIELDS:
        if name in args:
            values[name] = args[name]
        elif existing is not None:
            values[name] = existing.get(name)
    if existing is None:
        values.setdefault("enable_income_tax", True)
        values.setdefault("enable_gst", False)
        values.setdefault("enable_tds", False)
    body = ClientInput(**values)
    payload = _call(clients_router._build_save_payload, body, existing)
    touched = _touched_portals(args)
    had_failures = (
        {
            str(item.get("portal") or "")
            for item in ctx.vault.get_credential_failures(client_id)
        }
        if existing is not None
        else set()
    )
    try:
        if existing is not None:
            saved_id = ctx.vault.add_update_assessee(
                assessee_id=client_id, **payload
            )
        else:
            saved_id = ctx.vault.add_update_assessee(**payload)
    except ValueError as exc:
        raise ToolError(
            INVALID_ARGUMENTS, str(exc) or "Could not save the client."
        ) from None
    except HTTPException as exc:
        raise _from_http(exc) from None

    saved_id = str(saved_id or "")
    saved = _call(clients_router._find_client, ctx.vault, saved_id)
    if saved is None:
        raise ToolError(NOT_FOUND, "Client was saved but could not be loaded.")

    # Supplying a portal's credential fields clears that portal's wrong-password
    # flag even if the stored value happened to be identical. Saving may have
    # already cleared the touched portal's flag, so compare with the failures
    # present before the save.
    cleared: list[str] = []
    if touched:
        for portal in touched:
            try:
                ctx.vault.clear_credential_failure(saved_id, portal)
            except ValueError:
                continue
            if portal in had_failures:
                cleared.append(portal)
                credential_events.publish({
                    "type": "credential_cleared",
                    "client_id": saved_id,
                    "client_key": client_key(saved),
                    "client_name": str(saved.get("name") or ""),
                    "portal": portal,
                    "portal_label": portal_label(portal),
                })
        saved = _call(clients_router._find_client, ctx.vault, saved_id) or saved

    summary = _client_summary(saved, full=False)
    summary["wrong_credentials"] = [
        {
            "portal": item.get("portal", ""),
            "portal_label": item.get("portal_label", ""),
            "username": item.get("username", ""),
            "flagged_at": item.get("flagged_at", ""),
            "last_attempt": item.get("last_attempt", ""),
            "reason": item.get("reason", ""),
        }
        for item in ctx.vault.get_credential_failures(saved_id)
    ]
    return {
        "client": summary,
        "client_id": saved_id,
        "action": "updated" if existing is not None else "created",
        "cleared_portals": cleared,
        "cleared": len(cleared),
    }


def register_credential_tools(registry: ToolRegistry) -> None:
    registry.register(ToolSpec(
        name="credentials_get",
        title="Read credentials",
        description=(
            "Return stored credential records (identity, portal usernames and "
            "passwords, portal enable flags, credential_invalid and wrong-password "
            "details) for one client or all clients. Requires 'Allow credential "
            "tools' in Settings > MCP Server (or --allow-credentials). Results "
            "contain passwords; the audit log never does."
        ),
        tier="read",
        expose_credentials=True,
        input_schema=object_schema({
            "client_id": {
                **_CLIENT_ID,
                "description": "Optional client id. Omit to return all clients.",
            },
        }),
        handler=tool_credentials_get,
    ))
    registry.register(ToolSpec(
        name="credentials_wrong_list",
        title="List wrong credentials",
        description=(
            "List only clients/portals whose saved login was rejected, with "
            "portal, username, first-flagged time, last failed attempt and "
            "reason. Never includes passwords. Requires 'Allow credential "
            "tools' in Settings > MCP Server (or --allow-credentials)."
        ),
        tier="read",
        expose_credentials=True,
        input_schema=object_schema({}),
        handler=tool_credentials_wrong_list,
    ))
    registry.register(ToolSpec(
        name="credentials_upsert",
        title="Add or update credentials",
        description=(
            "Create a client when id is omitted, or update an existing client's "
            "credentials. Omitted fields keep their stored values. Credentials "
            "supplied for a portal clear that portal's wrong-password warning so "
            "automatic sync can resume. Requires 'Allow credential tools', write "
            "mode and confirm: true. Passwords are never logged."
        ),
        tier="write",
        expose_credentials=True,
        input_schema=object_schema({
            "id": {
                "type": "string",
                "maxLength": 120,
                "description": "Existing client id to update. Omit to create.",
            },
            "client_id": {
                "type": "string",
                "maxLength": 120,
                "description": "Alias for id.",
            },
            "name": {"type": "string", "maxLength": 200},
            "pan": {"type": "string", "maxLength": 20},
            "dob": {
                "type": "string",
                "maxLength": 20,
                "description": "Date of birth DD-MM-YYYY (needed for PAN/IT login).",
            },
            "password": {
                "type": "string",
                "maxLength": 200,
                "description": "Income Tax portal password.",
            },
            "email": {"type": "string", "maxLength": 200},
            "cc": {"type": "string", "maxLength": 500},
            "group": {"type": "string", "maxLength": 100},
            "gst_username": {"type": "string", "maxLength": 100},
            "gst_password": {"type": "string", "maxLength": 200},
            "tds_username": {"type": "string", "maxLength": 100},
            "tds_password": {"type": "string", "maxLength": 200},
            "enable_income_tax": {"type": "boolean"},
            "enable_gst": {"type": "boolean"},
            "enable_tds": {"type": "boolean"},
        }, confirm=True),
        handler=tool_credentials_upsert,
    ))


# Keep portal labels referenced for docs/introspection and linting.
__all__ = [
    "register_credential_tools",
    "tool_credentials_get",
    "tool_credentials_upsert",
    "tool_credentials_wrong_list",
]
