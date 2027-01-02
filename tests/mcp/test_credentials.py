# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Opt-in MCP credential tools tests (F-76).

Credential tools are refused by default, stay independent from full-data mode,
and write updates only in write mode with ``confirm: true``. Passwords never
reach the audit log or error details. Synthetic data only.
"""

from __future__ import annotations

import json
from pathlib import Path

from core.credential_health import report_credential_failure
from server.mcp.registry import (
    CONFIRMATION_REQUIRED,
    CREDENTIALS_DISABLED,
    WRITE_MODE_DISABLED,
)
from server.mcp.tools_clients import build_registry, status_payload, tool_system_info
from tests.mcp.helpers import (
    DOB,
    GST_PASSWORD,
    GSTIN,
    PAN,
    PASSWORD,
    TDS_PASSWORD,
    assert_no_secrets,
    call_tool,
    open_stdio_session,
    run_async,
)


def _report(seeded, portal="income_tax", reason="Portal rejected the saved credentials."):
    client = seeded.vault.get_all_assessees()[0]
    assert report_credential_failure(seeded.vault, client, portal, reason)


def test_credential_tools_are_disabled_by_default(ctx, seeded):
    assert ctx.credentials_enabled is False
    registry = build_registry(ctx)
    for name, args in (
        ("credentials_get", {"client_id": seeded.client_id}),
        ("credentials_wrong_list", {}),
        ("credentials_upsert", {"id": seeded.client_id, "password": "x", "confirm": True}),
    ):
        outcome = registry.call(name, args)
        assert outcome.is_error is True, name
        assert outcome.payload["ok"] is False
        assert outcome.payload["error"]["code"] == CREDENTIALS_DISABLED
    # Normal tools keep their sanitized behaviour.
    listed = registry.call("clients_list", {})
    assert listed.is_error is False
    assert_no_secrets(json.dumps(listed.payload))


def test_credentials_enabled_reads_raw_but_normal_tools_stay_sanitized(ctx, seeded):
    seeded.vault.update_setting("mcp_allow_credentials", True)
    assert ctx.credentials_enabled is True
    _report(seeded, "income_tax")
    _report(seeded, "gst", "GST portal rejected the login.")
    registry = build_registry(ctx)

    status = tool_system_info(ctx, {})
    assert status["credentials_enabled"] is True
    assert status["full_data_enabled"] is False
    assert status_payload(ctx)["credentials_enabled"] is True

    got = registry.call("credentials_get", {"client_id": seeded.client_id})
    assert got.is_error is False
    record = got.payload["result"]["clients"][0]
    assert record["password"] == PASSWORD
    assert record["gst_password"] == GST_PASSWORD
    assert record["tds_password"] == TDS_PASSWORD
    assert record["portals"]["income_tax"]["username"] == PAN
    assert len(record["wrong_credentials"]) == 2
    assert "gst_password" in json.dumps(record)

    all_rows = registry.call("credentials_get", {})
    assert all_rows.is_error is False
    assert all_rows.payload["result"]["count"] == 1

    wrong = registry.call("credentials_wrong_list", {})
    assert wrong.is_error is False
    items = wrong.payload["result"]["items"]
    assert {item["portal"] for item in items} == {"income_tax", "gst"}
    wrong_text = json.dumps(wrong.payload)
    assert PASSWORD not in wrong_text
    assert GST_PASSWORD not in wrong_text
    assert TDS_PASSWORD not in wrong_text
    assert "password" not in wrong_text

    # Other tools remain sanitized even with credentials enabled.
    listed = registry.call("clients_list", {})
    assert listed.is_error is False
    assert_no_secrets(json.dumps(listed.payload))
    detail = registry.call("clients_get", {"client_id": seeded.client_id})
    assert detail.is_error is False
    assert_no_secrets(json.dumps(detail.payload))

    # Audit log records tool and client id but never passwords.
    audit_text = Path(seeded.audit_path).read_text(encoding="utf-8")
    assert_no_secrets(audit_text, extra=(PAN, GSTIN))
    entries = [json.loads(line) for line in audit_text.splitlines()]
    cred_entries = [e for e in entries if e.get("tool") == "credentials_get"]
    assert cred_entries
    assert any(seeded.client_id in (e.get("client_ids") or []) for e in cred_entries)


def test_credentials_independent_from_full_data_and_hot_toggle(ctx, seeded):
    seeded.vault.update_setting("mcp_allow_full_data", True)
    registry = build_registry(ctx)
    refused = registry.call("credentials_get", {"client_id": seeded.client_id})
    assert refused.is_error is True
    assert refused.payload["error"]["code"] == CREDENTIALS_DISABLED

    seeded.vault.update_setting("mcp_allow_full_data", False)
    seeded.vault.update_setting("mcp_allow_credentials", True)
    allowed = registry.call("credentials_get", {"client_id": seeded.client_id})
    assert allowed.is_error is False
    assert allowed.payload["result"]["clients"][0]["password"] == PASSWORD

    seeded.vault.update_setting("mcp_allow_credentials", False)
    refused = registry.call("credentials_get", {"client_id": seeded.client_id})
    assert refused.payload["error"]["code"] == CREDENTIALS_DISABLED


def test_credentials_upsert_requires_write_mode_and_confirmation(ctx, seeded):
    seeded.vault.update_setting("mcp_allow_credentials", True)
    registry = build_registry(ctx)
    assert ctx.write_enabled is False
    disabled = registry.call(
        "credentials_upsert",
        {"id": seeded.client_id, "password": "newitpass", "confirm": True},
    )
    assert disabled.is_error is True
    assert disabled.payload["error"]["code"] == WRITE_MODE_DISABLED

    seeded.vault.update_setting("mcp_write_enabled", True)
    no_confirm = registry.call(
        "credentials_upsert",
        {"id": seeded.client_id, "password": "newitpass"},
    )
    assert no_confirm.is_error is True
    assert no_confirm.payload["error"]["code"] == CONFIRMATION_REQUIRED
    # Nothing changed.
    record = seeded.vault.get_all_assessees()[0]
    assert record["password"] == PASSWORD


def test_credentials_upsert_updates_and_clears_only_touched_portal(ctx, seeded):
    seeded.vault.update_setting("mcp_allow_credentials", True)
    seeded.vault.update_setting("mcp_write_enabled", True)
    _report(seeded, "income_tax", "Income Tax rejected the login.")
    _report(seeded, "gst", "GST rejected the login.")
    registry = build_registry(ctx)

    updated = registry.call("credentials_upsert", {
        "id": seeded.client_id,
        "password": "newitpass",
        "confirm": True,
    })
    assert updated.is_error is False, updated.payload
    result = updated.payload["result"]
    assert result["action"] == "updated"
    assert result["client_id"] == seeded.client_id
    assert result["cleared_portals"] == ["income_tax"]
    assert result["cleared"] == 1
    remaining = [item["portal"] for item in result["client"]["wrong_credentials"]]
    assert remaining == ["gst"]
    # The result never echoes the supplied password.
    assert "newitpass" not in json.dumps(updated.payload)
    assert PASSWORD not in json.dumps(updated.payload)

    record = seeded.vault.get_all_assessees()[0]
    assert record["password"] == "newitpass"
    assert record["gst_password"] == GST_PASSWORD
    assert record["tds_password"] == TDS_PASSWORD
    assert record["credential_invalid"] is True  # GST is still invalid

    audit_text = Path(seeded.audit_path).read_text(encoding="utf-8")
    assert "newitpass" not in audit_text
    assert_no_secrets(audit_text)
    entries = [json.loads(line) for line in audit_text.splitlines()]
    upserts = [e for e in entries if e.get("tool") == "credentials_upsert"]
    assert upserts
    assert seeded.client_id in (upserts[-1].get("client_ids") or [])

    # Updating GST clears the last flag and leaves sync exclusion off.
    cleared = registry.call("credentials_upsert", {
        "id": seeded.client_id,
        "gst_password": "newgstpass",
        "confirm": True,
    })
    assert cleared.is_error is False, cleared.payload
    assert cleared.payload["result"]["cleared_portals"] == ["gst"]
    assert cleared.payload["result"]["client"]["wrong_credentials"] == []
    assert PAN not in seeded.vault.get_credential_invalid()
    assert seeded.vault.get_all_assessees()[0]["gst_password"] == "newgstpass"


def test_credentials_upsert_can_create_new_client(ctx, seeded):
    seeded.vault.update_setting("mcp_allow_credentials", True)
    seeded.vault.update_setting("mcp_write_enabled", True)
    registry = build_registry(ctx)

    created = registry.call("credentials_upsert", {
        "name": "Second Sample",
        "pan": "AABCP1235G",
        "dob": DOB,
        "password": "sampleitpass",
        "enable_income_tax": True,
        "enable_gst": False,
        "enable_tds": False,
        "confirm": True,
    })
    assert created.is_error is False, created.payload
    result = created.payload["result"]
    assert result["action"] == "created"
    new_id = result["client_id"]
    assert new_id
    assert new_id != seeded.client_id
    assert "sampleitpass" not in json.dumps(created.payload)
    record = next(
        row for row in seeded.vault.get_all_assessees()
        if row["id"] == new_id
    )
    assert record["password"] == "sampleitpass"
    assert "sampleitpass" not in Path(seeded.audit_path).read_text(encoding="utf-8")


def test_credentials_upsert_error_details_have_no_password(ctx, seeded):
    seeded.vault.update_setting("mcp_allow_credentials", True)
    seeded.vault.update_setting("mcp_write_enabled", True)
    registry = build_registry(ctx)

    # Validation error details never echo values.
    invalid = registry.call("credentials_upsert", {
        "id": seeded.client_id,
        "password": 123456,
        "confirm": True,
    })
    assert invalid.is_error is True
    assert invalid.payload["error"]["code"] == "invalid_arguments"
    assert "123456" not in json.dumps(invalid.payload)

    missing = registry.call("credentials_upsert", {
        "id": "missing-client",
        "password": "supersecretvalue",
        "confirm": True,
    })
    assert missing.is_error is True
    assert missing.payload["error"]["code"] == "not_found"
    assert "supersecretvalue" not in json.dumps(missing.payload)


def test_stdio_allow_credentials_flag_is_opt_in(seeded):
    _report(seeded, "income_tax")

    async def _run_default() -> None:
        async with open_stdio_session(seeded.vault_path) as session:
            _, payload = await call_tool(
                session, "credentials_get", {"client_id": seeded.client_id})
            assert payload["ok"] is False
            assert payload["error"]["code"] == CREDENTIALS_DISABLED
            _, status = await call_tool(session, "system_info", {})
            assert status["result"]["credentials_enabled"] is False

    async def _run_allowed() -> None:
        async with open_stdio_session(
            seeded.vault_path, credentials=True
        ) as session:
            _, status = await call_tool(session, "system_info", {})
            assert status["result"]["credentials_enabled"] is True
            assert status["result"]["full_data_enabled"] is False
            _, payload = await call_tool(
                session, "credentials_get", {"client_id": seeded.client_id})
            assert payload["ok"] is True
            record = payload["result"]["clients"][0]
            assert record["password"] == PASSWORD
            assert record["gst_password"] == GST_PASSWORD
            assert record["tds_password"] == TDS_PASSWORD

    run_async(_run_default)
    run_async(_run_allowed)
