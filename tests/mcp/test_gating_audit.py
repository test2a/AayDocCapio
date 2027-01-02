# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tool catalogue, write gating and audit redaction tests for F-75."""

from __future__ import annotations

import json
from pathlib import Path

from server.mcp.redaction import redact, redact_text
from server.mcp.registry import (
    CONFIRMATION_REQUIRED,
    INVALID_ARGUMENTS,
    NOT_FOUND,
    WRITE_MODE_DISABLED,
)
from server.mcp.server import tool_catalogue
from server.mcp.tools_clients import build_registry
from tests.mcp.helpers import (
    CLIENT_NAME,
    DOB,
    EMAIL,
    PAN,
    PASSWORD,
    assert_no_secrets,
)

READ_TOOLS = {
    "system_info", "server_status", "clients_list", "clients_get",
    "documents_folders", "documents_list", "drafting_overview", "draft_get",
    "activity_get", "jobs_list", "jobs_get", "audit_list", "gst_overview",
    "gst_return_preview", "gst_report", "litigation_overview",
    "litigation_matters", "computation_get", "income_tax_return_status",
    "challans_list", "proceedings_list", "credentials_get",
    "credentials_wrong_list",
}
WRITE_TOOLS = {
    "jobs_start", "jobs_stop", "drafts_create", "clients_upsert",
    "credentials_upsert",
}
DESTRUCTIVE_TOOLS = {"clients_delete", "drafts_delete"}


def test_tool_catalogue_tiers_and_annotations(ctx):
    specs = tool_catalogue(ctx)
    by_name = {spec.name: spec for spec in specs}
    assert len(specs) == 30
    assert set(by_name) == READ_TOOLS | WRITE_TOOLS | DESTRUCTIVE_TOOLS
    for name in READ_TOOLS:
        spec = by_name[name]
        assert spec.tier == "read", name
        assert spec.annotations()["readOnlyHint"] is True
        assert spec.annotations()["destructiveHint"] is False
        assert "confirm" not in (spec.input_schema.get("properties") or {})
    for name in WRITE_TOOLS | DESTRUCTIVE_TOOLS:
        spec = by_name[name]
        expected_tier = "destructive" if name in DESTRUCTIVE_TOOLS else "write"
        assert spec.tier == expected_tier, name
        assert spec.annotations()["readOnlyHint"] is False
        props = spec.input_schema["properties"]
        assert props["confirm"]["type"] == "boolean", name
        assert spec.input_schema.get("additionalProperties") is False
        if name in DESTRUCTIVE_TOOLS:
            assert spec.annotations()["destructiveHint"] is True
        else:
            assert spec.annotations()["destructiveHint"] is False


def test_write_mode_disabled_is_checked_before_validation(ctx):
    registry = build_registry(ctx)
    assert ctx.write_enabled is False

    # Empty arguments would fail validation, but the Settings toggle is checked
    # first so the client gets a clear write_mode_disabled error.
    outcome = registry.call("clients_delete", {})
    assert outcome.is_error is True
    assert outcome.payload["ok"] is False
    assert outcome.payload["tool"] == "clients_delete"
    assert outcome.payload["error"]["code"] == WRITE_MODE_DISABLED

    outcome = registry.call("drafts_create", {"title": "Sample", "confirm": True})
    assert outcome.is_error is True
    assert outcome.payload["error"]["code"] == WRITE_MODE_DISABLED

    outcome = registry.call("jobs_stop", {"job_id": "missing", "confirm": True})
    assert outcome.payload["error"]["code"] == WRITE_MODE_DISABLED


def test_confirmation_and_validation_after_write_mode_enabled(ctx, seeded):
    seeded.vault.update_setting("mcp_write_enabled", True)
    assert ctx.write_enabled is True
    registry = build_registry(ctx)

    # Schema validation runs before confirmation.
    invalid = registry.call("drafts_delete", {})
    assert invalid.is_error is True
    assert invalid.payload["error"]["code"] == INVALID_ARGUMENTS

    missing = registry.call("drafts_delete", {"draft_id": "d_123"})
    assert missing.is_error is True
    assert missing.payload["error"]["code"] == CONFIRMATION_REQUIRED

    false_confirm = registry.call(
        "drafts_delete", {"draft_id": "d_123", "confirm": False})
    assert false_confirm.payload["error"]["code"] == CONFIRMATION_REQUIRED

    # Extra unknown arguments are rejected because the schema is strict.
    extra = registry.call(
        "drafts_create",
        {"title": "Sample", "confirm": True, "unexpected": "value"},
    )
    assert extra.payload["error"]["code"] == INVALID_ARGUMENTS
    assert isinstance(extra.payload["error"].get("details"), list)


def test_live_write_toggle_applies_without_restart(ctx, seeded):
    registry = build_registry(ctx)

    created = registry.call(
        "drafts_create",
        {"title": "Sample Draft", "content": "Synthetic draft body.", "confirm": True},
    )
    assert created.payload["error"]["code"] == WRITE_MODE_DISABLED

    seeded.vault.update_setting("mcp_write_enabled", True)
    created = registry.call(
        "drafts_create",
        {"title": "Sample Draft", "content": "Synthetic draft body.", "confirm": True},
    )
    assert created.is_error is False
    draft = created.payload["result"]["draft"]
    assert draft["title"] == "Sample Draft"

    # Turning write mode off in Settings applies immediately: no restart.
    seeded.vault.update_setting("mcp_write_enabled", False)
    refused = registry.call(
        "drafts_delete", {"draft_id": draft["id"], "confirm": True})
    assert refused.is_error is True
    assert refused.payload["error"]["code"] == WRITE_MODE_DISABLED

    listed = registry.call("drafting_overview", {})
    assert listed.payload["ok"] is True
    assert any(item["id"] == draft["id"]
               for item in listed.payload["result"]["drafts"])


def test_unknown_tool_returns_structured_not_found(ctx):
    registry = build_registry(ctx)
    outcome = registry.call("not_a_tool", {})
    assert outcome.is_error is True
    assert outcome.payload["ok"] is False
    assert outcome.payload["tool"] == "not_a_tool"
    assert outcome.payload["error"]["code"] == NOT_FOUND
    assert "not_a_tool" in outcome.payload["error"]["message"]


def test_audit_log_redacts_arguments_and_results(ctx, seeded, audit):
    seeded.vault.update_setting("mcp_write_enabled", True)
    registry = build_registry(ctx)
    outcome = registry.call(
        "clients_upsert",
        {
            "name": "Second Sample Client",
            "pan": "AABCP1234F",
            "dob": DOB,
            "password": PASSWORD,
            "email": EMAIL,
            "cc": "other@example.com",
            "group": "Sample Group",
            "enable_income_tax": True,
            "confirm": True,
        },
    )
    assert outcome.is_error is False, outcome.payload
    added = outcome.payload["result"]["client"]
    assert added["name"] == "Second Sample Client"
    # Returned payload already masks PAN and email; raw values stay in the vault.
    assert added["pan_masked"] == "AABXXXXXXX"
    assert added["email"] != EMAIL

    # Also log a failed call that echoes a secret in its arguments.
    failed = registry.call(
        "clients_get", {"client_id": f"{PAN} password={PASSWORD}"})
    assert failed.is_error is True

    raw = Path(seeded.audit_path).read_text(encoding="utf-8")
    assert_no_secrets(raw, extra=(f"{PAN} {PASSWORD}", "other@example.com", str(seeded.root)))
    for line in raw.splitlines():
        entry = json.loads(line)
        assert entry["action"] == "tool_call"
        if entry["tool"] == "clients_upsert":
            args = entry["arguments"]
            assert args["password"] == "[redacted]"
            assert args["dob"] == "[redacted]"
            assert args["pan"] != "AABCP1234F"
            assert args["email"] != EMAIL
            assert args["confirm"] is True
            assert entry["ok"] is True
            assert entry["tier"] == "write"
        if entry["tool"] == "clients_get":
            assert entry["ok"] is False
            assert entry["error_code"] == NOT_FOUND

    listed = registry.call("audit_list", {"limit": 10})
    assert listed.is_error is False
    entries = listed.payload["result"]["entries"]
    assert entries
    listing_text = json.dumps(listed.payload)
    assert_no_secrets(listing_text, extra=("other@example.com", str(seeded.root)))


def test_redaction_masks_credentials_identifiers_and_paths():
    payload = {
        "name": "Sample Client",
        "pan": "AABCP1234F",
        "gstin": "00AAAAA0000A0Z0",
        "tan": "ABCD12345E",
        "email": "client@example.com",
        "password": "testpass",
        "dob": "01-01-1990",
        "gst_password": "gstsecretpass",
        "mcp_access_token_enc": "encrypted-token",
        "has_it_credential": True,
        "output_dir": "C:/Users/Sample/Downloads",
        "download_url": "/api/files/download?path=x",
        "raw_payload": {"secret": "value"},
        "join_link": "https://example.invalid/join",
        "vc_password": "meetingpass",
        "nested": {
            "password": "testpass",
            "authorization": "Bearer abcdef123456",
            "note": f"Contact client@example.com about AABCP1234F password=testpass",
        },
        "list": [{"token": "abc123", "name": "Safe"}],
    }
    safe = redact(payload)
    text = json.dumps(safe)
    assert "testpass" not in text
    assert "01-01-1990" not in text
    assert "gstsecretpass" not in text
    assert "encrypted-token" not in text
    assert "AABCP1234F" not in text
    assert "00AAAAA0000A0Z0" not in text
    assert "ABCD12345E" not in text
    assert "client@example.com" not in text
    assert "C:/Users/Sample/Downloads" not in text
    assert "abcdef123456" not in text
    assert "meetingpass" not in text
    assert "https://example.invalid/join" not in text
    assert "raw_payload" not in safe
    assert "join_link" not in safe
    assert "vc_password" not in safe
    assert safe["has_it_credential"] is True
    assert safe["output_dir"] == "[local path]"
    assert "download_url" not in safe
    assert safe["nested"]["password"] == "[redacted]"
    assert safe["list"][0]["name"] == "Safe"


def test_redact_text_masks_free_text_secrets():
    text = (
        "login failed for AABCP1234F client@example.com password=testpass "
        "Bearer abcdef123456789 dob:01-01-1990"
    )
    masked = redact_text(text)
    for secret in ("AABCP1234F", "client@example.com", "testpass",
                   "abcdef123456789", "01-01-1990"):
        assert secret not in masked
    assert "[redacted]" in masked
