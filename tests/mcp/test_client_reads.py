# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Real MCP client tests over stdio and Streamable HTTP (F-75).

The tests launch the actual ``python -m server.mcp`` stdio entry point and a
real loopback HTTP server, then call read tools against a synthetic vault and
fixture documents. No real client data is used.
"""

from __future__ import annotations

import json

from tests.mcp.helpers import (
    CLIENT_NAME,
    FY,
    assert_no_secrets,
    call_tool,
    open_http_session,
    open_stdio_session,
    read_resource,
    run_async,
)


async def _stdio_read_flow(seeded):
    async with open_stdio_session(seeded.vault_path) as session:
        listed = await session.list_tools()
        names = {tool.name for tool in listed.tools}
        assert len(names) == 27
        assert {"clients_list", "documents_list", "gst_report", "litigation_matters"} <= names

        result, payload = await call_tool(session, "system_info")
        assert result.isError is False
        assert payload["ok"] is True
        assert payload["result"]["transport"] == "stdio"
        assert payload["result"]["write_actions_enabled"] is False

        result, payload = await call_tool(
            session, "clients_list", {"query": "Sample"})
        assert result.isError is False
        clients = payload["result"]["clients"]
        assert payload["result"]["count"] >= 1
        found = next(c for c in clients if c["id"] == seeded.client_id)
        assert found["name"] == CLIENT_NAME
        assert found["pan_masked"] == "AABXXXXXXX"

        result, payload = await call_tool(
            session, "clients_get", {"client_id": seeded.client_id})
        assert result.isError is False
        assert payload["result"]["client"]["id"] == seeded.client_id

        result, payload = await call_tool(
            session, "documents_folders", {"client_id": seeded.client_id})
        assert result.isError is False
        folders = payload["result"]["folders"]
        assert folders, "seeded vault should have document folders"
        folder_ids = {item["id"] for item in folders}
        assert "AY 2025-26" in folder_ids

        result, payload = await call_tool(
            session,
            "documents_list",
            {"client_id": seeded.client_id, "folder": "AY 2025-26"},
        )
        assert result.isError is False
        files = payload["result"]["files"]
        names = {item["name"] for item in files}
        assert {"sample_26as.txt", "sample_ais.json", "sample_notes.txt"} <= names
        assert all(not str(item["rel_path"]).startswith(("/", "\\"))
                   for item in files)

        result, payload = await call_tool(
            session,
            "documents_list",
            {"client_id": seeded.client_id, "folder": "unknown-folder"},
        )
        assert result.isError is True
        assert payload["error"]["code"] == "invalid_arguments"

        result, payload = await call_tool(
            session, "gst_overview", {"client_id": seeded.client_id, "fy": FY})
        assert result.isError is False
        overview = payload["result"]
        assert overview["counts"]["returns"] > 0
        assert overview["counts"]["ledgers"] >= 1
        report_codes = {item["code"] for item in overview["reports"]}
        assert {"THREE_WAY", "P2A_VS_P2B", "P3B_VS_P2B"} <= report_codes
        assert any(item["ledger_code"] == "CREDIT"
                   for item in overview["ledgers"])

        result, payload = await call_tool(
            session,
            "gst_return_preview",
            {"client_id": seeded.client_id, "report_code": "GSTR1",
             "period": "042025"},
        )
        assert result.isError is False
        preview = payload["result"]
        assert preview["return"]["report_code"] == "GSTR1"
        assert preview["count"] >= 1

        for code in ("THREE_WAY", "P2A_VS_P2B", "P3B_VS_P2B"):
            result, payload = await call_tool(
                session,
                "gst_report",
                {"client_id": seeded.client_id, "fy": FY, "report_code": code},
            )
            assert result.isError is False, payload
            report = payload["result"]["report"]
            assert report["code"] == code
            assert report["fy"] == FY

        result, payload = await call_tool(
            session, "litigation_overview", {})
        assert result.isError is False
        assert payload["result"]["counts"]["matters"] >= 1

        result, payload = await call_tool(
            session, "litigation_matters", {"client_id": seeded.client_id})
        assert result.isError is False
        matters = payload["result"]["matters"]
        assert any(m["title"] == "Sample Appeal Matter" for m in matters)
        assert any(m["client_pan"] == "AABXXXXXXX" for m in matters)
        assert payload["result"]["fees"]

        result, payload = await call_tool(
            session, "drafting_overview", {})
        assert result.isError is False
        assert payload["result"]["templates"]

        result, payload = await call_tool(
            session,
            "computation_get",
            {"client_id": seeded.client_id, "year_type": "AY",
             "value": "2025-26"},
        )
        assert result.isError is False
        assert "available" in payload["result"]

        result, payload = await call_tool(
            session, "income_tax_return_status", {})
        assert result.isError is False
        assert "years" in payload["result"]

        result, payload = await call_tool(
            session, "challans_list", {"kind": "income_tax"})
        assert result.isError is False
        assert payload["result"]["challans"] == []

        result, payload = await call_tool(session, "proceedings_list", {})
        assert result.isError is False
        assert payload["result"]["cases"] == []

        result, payload = await call_tool(session, "jobs_list", {})
        assert result.isError is False
        assert payload["result"]["queue_ready"] is False

        result, payload = await call_tool(session, "server_status", {})
        assert result.isError is False
        assert "jobs_list" in payload["result"]["tools"]

        # Resources expose the same safe, redacted views.
        capabilities = await read_resource(session, "aaydoc://capabilities")
        assert capabilities["server"] == "AayDocCapio"
        assert len(capabilities["tools"]) == 27
        status = await read_resource(session, "aaydoc://status")
        assert status["write_actions_enabled"] is False
        clients_res = await read_resource(session, "aaydoc://clients")
        assert clients_res["count"] >= 1
        jobs_res = await read_resource(session, "aaydoc://jobs")
        assert jobs_res["queue_ready"] is False

        # Failed reads are structured and audited.
        result, payload = await call_tool(
            session, "draft_get", {"draft_id": "missing"})
        assert result.isError is True
        assert payload["error"]["code"] == "not_found"

        audit = await call_tool(session, "audit_list", {"limit": 100})
        entries = audit[1]["result"]["entries"]
        assert any(item.get("tool") == "clients_list" for item in entries)
        assert any(item.get("tool") == "draft_get" and not item.get("ok")
                   for item in entries)

        blob = json.dumps(payload, ensure_ascii=False)
        assert_no_secrets(blob, (str(seeded.root), str(seeded.client_dir)))


def test_stdio_client_reads_synthetic_vault(seeded):
    run_async(lambda: _stdio_read_flow(seeded))
    audit_text = open(seeded.audit_path, encoding="utf-8").read()
    assert "clients_list" in audit_text
    assert_no_secrets(audit_text, (str(seeded.root), str(seeded.client_dir)))


async def _http_read_flow(http_server):
    async with open_http_session(http_server.url, http_server.token) as session:
        result, payload = await call_tool(session, "clients_list", {})
        assert result.isError is False
        assert payload["ok"] is True
        ids = {item["id"] for item in payload["result"]["clients"]}
        assert http_server.client_id in ids

        result, payload = await call_tool(
            session, "documents_list",
            {"client_id": http_server.client_id, "folder": "AY 2025-26"},
        )
        assert result.isError is False
        assert any(item["name"] == "sample_26as.txt"
                   for item in payload["result"]["files"])

        result, payload = await call_tool(
            session, "gst_report",
            {"client_id": http_server.client_id, "fy": FY,
             "report_code": "THREE_WAY"},
        )
        assert result.isError is False, payload
        assert payload["result"]["report"]["complete"] is True

        result, payload = await call_tool(session, "server_status", {})
        assert result.isError is False
        assert payload["result"]["transport"] == "http"

        status = await read_resource(session, "aaydoc://status")
        assert status["transport"] == "http"

        state = http_server.controller.state
        assert state.running is True
        assert state.url == http_server.url
        assert state.connected_clients >= 1
        assert state.write_enabled is False

        blob = json.dumps(payload, ensure_ascii=False)
        assert_no_secrets(blob, (str(http_server.seeded.root),))

    logs = "\n".join(http_server.logs)
    assert f"[MCP] Server running at {http_server.url}" in logs
    assert "127.0.0.1" in logs
    assert "Read-only mode" in logs


def test_http_client_reads_and_counts_connected_clients(http_server):
    run_async(lambda: _http_read_flow(http_server))
