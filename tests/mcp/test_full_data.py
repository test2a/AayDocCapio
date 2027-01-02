# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opt-in trusted-agent full data access tests for F-75.

Full data access is a separate, default-off setting. Sanitized mode remains the
default; the audit log stays redacted even when full data access is enabled.
"""

from __future__ import annotations

import json
from pathlib import Path

from server.mcp.redaction import redact
from server.mcp.registry import ToolError, WRITE_MODE_DISABLED
from server.mcp.tools_clients import (
    _client_summary,
    _public_client,
    build_registry,
    clients_resource,
    jobs_resource,
    status_payload,
    tool_system_info,
)
from tests.mcp.helpers import (
    CLIENT_NAME,
    DOB,
    EMAIL,
    GST_PASSWORD,
    GST_USERNAME,
    GSTIN,
    PAN,
    PASSWORD,
    TDS_PASSWORD,
    TRACES_PASSWORD,
    TRACES_USERNAME,
    assert_no_secrets,
    call_tool,
    open_stdio_session,
    read_resource,
    run_async,
)


def test_sanitized_is_default_and_full_data_is_off(ctx, seeded):
    assert ctx.full_data_enabled is False
    registry = build_registry(ctx)

    listed = registry.call("clients_list", {})
    assert listed.is_error is False
    text = json.dumps(listed.payload)
    assert_no_secrets(text)
    client = listed.payload["result"]["clients"][0]
    assert client["pan_masked"] == "AABXXXXXXX"
    assert "password" not in client
    assert "dob" not in client

    detail = registry.call("clients_get", {"client_id": seeded.client_id})
    assert detail.is_error is False
    assert_no_secrets(json.dumps(detail.payload))

    folders = registry.call(
        "documents_folders", {"client_id": seeded.client_id})
    assert folders.is_error is False
    folder_text = json.dumps(folders.payload)
    assert PAN not in folder_text
    for row in folders.payload["result"]["folders"]:
        assert "client_folder" not in row
        assert not str(row["id"]).startswith("AY 2025-26-")

    status = tool_system_info(ctx, {})
    assert status["full_data_enabled"] is False
    assert status_payload(ctx)["full_data_enabled"] is False
    # The server resource boundary redacts unless full data access is on.
    resource = redact(clients_resource(ctx))
    assert_no_secrets(json.dumps(resource))
    assert_no_secrets(json.dumps(redact(jobs_resource(ctx))))


def test_full_data_setting_is_live_and_returns_raw_fields(ctx, seeded):
    seeded.vault.update_setting("mcp_allow_full_data", True)
    assert ctx.full_data_enabled is True
    registry = build_registry(ctx)

    listed = registry.call("clients_list", {})
    assert listed.is_error is False
    client = listed.payload["result"]["clients"][0]
    assert client["name"] == CLIENT_NAME
    assert client["pan"] == PAN
    assert client["pan_masked"] == "AABXXXXXXX"
    assert client["email"] == EMAIL
    assert client["dob"] == DOB
    assert client["password"] == PASSWORD
    assert client["gst_username"] == GST_USERNAME
    assert client["gst_password"] == GST_PASSWORD
    assert client["tds_password"] == TDS_PASSWORD
    assert client["traces_username"] == TRACES_USERNAME
    assert client["traces_password"] == TRACES_PASSWORD

    detail = registry.call("clients_get", {"client_id": seeded.client_id})
    assert detail.is_error is False
    record = detail.payload["result"]["client"]
    assert record["pan"] == PAN
    assert record["cc"] == ""
    assert record["password"] == PASSWORD
    assert record["dob"] == DOB
    # Raw values are present as strings; boolean credential flags stay booleans.
    assert isinstance(record["has_it_credential"], bool)

    folders = registry.call(
        "documents_folders", {"client_id": seeded.client_id})
    assert folders.is_error is False
    rows = folders.payload["result"]["folders"]
    assert rows
    assert any(PAN in row["id"] for row in rows)
    assert any(row.get("client_folder") == seeded.client_dir.name for row in rows)

    files = registry.call(
        "documents_list", {"client_id": seeded.client_id})
    assert files.is_error is False
    assert files.payload["result"]["files"]
    assert PAN in files.payload["result"]["folder"]

    status = tool_system_info(ctx, {})
    assert status["full_data_enabled"] is True
    assert status_payload(ctx)["full_data_enabled"] is True
    resource = clients_resource(ctx)
    assert resource["clients"][0]["password"] == PASSWORD
    assert resource["clients"][0]["pan"] == PAN

    # Turning the setting back off restores sanitized output without restart.
    seeded.vault.update_setting("mcp_allow_full_data", False)
    assert ctx.full_data_enabled is False
    again = registry.call("clients_list", {})
    assert_no_secrets(json.dumps(again.payload))


def test_full_data_override_selects_full_mode_without_changing_setting(seeded):
    from server.mcp.audit import AuditLog
    from server.mcp.context import McpContext

    override_ctx = McpContext(
        vault=seeded.vault,
        version="0.0.0-test",
        transport="stdio",
        audit=AuditLog(seeded.audit_path),
        jobs=None,
        full_data_override=True,
    )
    assert override_ctx.full_data_enabled is True
    assert seeded.vault.get_setting("mcp_allow_full_data", False) is False

    payload = _public_client(
        seeded.vault.get_all_assessees()[0], full=True)
    assert payload["pan"] == PAN
    assert payload["password"] == PASSWORD
    summary = _client_summary(
        seeded.vault.get_all_assessees()[0], full=True)
    assert summary["dob"] == DOB
    assert summary["gst_password"] == GST_PASSWORD
    assert summary["traces_password"] == TRACES_PASSWORD


def test_full_data_exposes_gst_and_challan_workspace_fields(ctx, seeded):
    seeded.vault.update_setting("mcp_allow_full_data", True)
    registry = build_registry(ctx)

    gst = registry.call("gst_overview", {"client_id": seeded.client_id})
    assert gst.is_error is False
    result = gst.payload["result"]
    assert GSTIN in json.dumps(result)
    assert "client_dir" in result
    assert str(seeded.root) in result["client_dir"]
    assert any(row.get("gstin") == GSTIN for row in result.get("returns") or [])

    challans = registry.call(
        "challans_list",
        {"kind": "income_tax", "client_id": seeded.client_id},
    )
    assert challans.is_error is False
    for row in challans.payload["result"].get("challans") or []:
        if row.get("rel_path"):
            assert "path" in row

    proceedings = registry.call("proceedings_list", {})
    assert proceedings.is_error is False
    assert isinstance(proceedings.payload["result"]["cases"], list)


def test_full_data_keeps_write_gating_and_audit_redaction(ctx, seeded):
    seeded.vault.update_setting("mcp_allow_full_data", True)
    registry = build_registry(ctx)
    assert ctx.full_data_enabled is True
    assert ctx.write_enabled is False

    refused = registry.call(
        "clients_delete", {"client_id": seeded.client_id, "confirm": True})
    assert refused.is_error is True
    assert refused.payload["error"]["code"] == WRITE_MODE_DISABLED

    listed = registry.call("clients_list", {})
    assert listed.is_error is False
    assert listed.payload["result"]["clients"][0]["password"] == PASSWORD

    failed = registry.call(
        "clients_get", {"client_id": f"{PAN} password={PASSWORD}"})
    assert failed.is_error is True

    audit_text = Path(seeded.audit_path).read_text(encoding="utf-8")
    assert_no_secrets(audit_text, extra=(
        f"{PAN} {PASSWORD}", seeded.client_dir.name, str(seeded.root)))
    for line in audit_text.splitlines():
        entry = json.loads(line)
        if entry.get("tool") == "clients_get":
            assert entry["ok"] is False
            assert entry["error_message"] == "Client not found."

    audit_list = registry.call("audit_list", {"limit": 20})
    assert audit_list.is_error is False
    assert_no_secrets(json.dumps(audit_list.payload))


def test_stdio_full_data_flag_returns_raw_tools_and_resources(seeded):
    async def _run() -> None:
        async with open_stdio_session(
            seeded.vault_path, full_data=True
        ) as session:
            _, payload = await call_tool(
                session, "clients_get", {"client_id": seeded.client_id})
            assert payload["ok"] is True
            client = payload["result"]["client"]
            assert client["pan"] == PAN
            assert client["email"] == EMAIL
            assert client["password"] == PASSWORD
            assert client["dob"] == DOB

            _, status = await call_tool(session, "server_status", {})
            assert status["result"]["full_data_enabled"] is True

            clients = await read_resource(session, "aaydoc://clients")
            assert clients["clients"][0]["password"] == PASSWORD
            assert clients["clients"][0]["pan"] == PAN

            capabilities = await read_resource(
                session, "aaydoc://capabilities")
            assert capabilities["full_data_enabled"] is True

    run_async(_run)


def test_tool_error_details_redaction_can_be_bypassed_for_full_mode():
    error = ToolError("invalid_arguments", "Bad value.", details={
        "pan": PAN, "email": EMAIL, "note": f"{PAN} {EMAIL}",
    })
    sanitized = error.to_dict()
    assert_no_secrets(json.dumps(sanitized))
    full = error.to_dict(redact_details=False)
    assert full["details"]["pan"] == PAN
    assert full["details"]["email"] == EMAIL
