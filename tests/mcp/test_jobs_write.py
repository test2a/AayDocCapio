# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""End-to-end run of write, destructive and job tools through a real client.

Uses the real loopback HTTP transport and a stub job queue so a download job
can be started, moved to running, monitored with logs, and stopped without a
browser or the network.
"""

from __future__ import annotations

import json

from tests.mcp.helpers import (
    DOC_TYPE,
    EMAIL,
    PAN,
    PASSWORD,
    YEAR_LABEL,
    assert_no_secrets,
    call_tool,
    open_http_session,
    run_async,
)


async def _write_flow(http_server):
    seeded = http_server.seeded
    vault = http_server.vault
    jobs = http_server.jobs

    async with open_http_session(http_server.url, http_server.token) as session:
        # Write mode is off initially: every write/destructive tool is blocked.
        result, payload = await call_tool(
            session, "jobs_start",
            {"client_ids": [seeded.client_id], "years": [YEAR_LABEL],
             "doc_types": [DOC_TYPE], "confirm": True},
        )
        assert result.isError is True
        assert payload["error"]["code"] == "write_mode_disabled"

        # Enabling write mode applies live, without restarting the server.
        vault.update_setting("mcp_write_enabled", True)
        result, payload = await call_tool(
            session, "jobs_start",
            {"client_ids": [seeded.client_id], "years": [YEAR_LABEL],
             "doc_types": [DOC_TYPE]},
        )
        assert result.isError is True
        assert payload["error"]["code"] == "confirmation_required"

        result, payload = await call_tool(
            session, "jobs_start",
            {"client_ids": [], "years": [YEAR_LABEL],
             "doc_types": [DOC_TYPE], "confirm": True},
        )
        assert result.isError is True
        assert payload["error"]["code"] == "invalid_arguments"
        assert jobs.submitted == []

        result, payload = await call_tool(
            session, "jobs_start",
            {"client_ids": [seeded.client_id], "years": [YEAR_LABEL],
             "doc_types": [DOC_TYPE], "confirm": True},
        )
        assert result.isError is False, payload
        job = payload["result"]["job"]
        job_id = job["id"]
        assert job["status"] == "queued"
        assert len(jobs.submitted) == 1

        # Move the job to running and add a log line with sensitive text.
        jobs.mark_running(job_id)
        jobs.add_log(
            job_id,
            f"Signed in for {PAN} password={PASSWORD} at {seeded.root}",
        )

        result, payload = await call_tool(
            session, "jobs_get", {"job_id": job_id, "logs": True})
        assert result.isError is False
        detail = payload["result"]["job"]
        assert detail["status"] == "running"
        assert detail["progress"]["total"] == 1
        logs_text = "\n".join(detail.get("logs") or [])
        assert "Signed in for" in logs_text
        assert_no_secrets(json.dumps(payload), (str(seeded.root),))
        assert "output_dir" not in json.dumps(
            payload["result"]["job"].get("params") or {})
        assert payload.get("ok") is True

        result, payload = await call_tool(session, "jobs_list", {})
        assert result.isError is False
        listed = payload["result"]["jobs"]
        assert payload["result"]["queue_ready"] is True
        assert any(item["id"] == job_id for item in listed)

        result, payload = await call_tool(
            session, "jobs_stop", {"job_id": job_id})
        assert result.isError is True
        assert payload["error"]["code"] == "confirmation_required"

        result, payload = await call_tool(
            session, "jobs_stop", {"job_id": job_id, "confirm": True})
        assert result.isError is False, payload
        assert payload["result"]["job"]["status"] == "stopped"
        assert job_id in jobs.stopped

        # Draft create / read / delete gating and execution.
        result, payload = await call_tool(
            session, "drafts_create",
            {"title": "Sample reply", "content": "Synthetic draft body",
             "confirm": True},
        )
        assert result.isError is False, payload
        draft = payload["result"]["draft"]
        draft_id = draft["id"]
        assert draft["title"] == "Sample reply"

        result, payload = await call_tool(
            session, "draft_get", {"draft_id": draft_id})
        assert result.isError is False
        assert payload["result"]["draft"]["content"] == "Synthetic draft body"

        result, payload = await call_tool(
            session, "drafts_delete", {"draft_id": draft_id})
        assert result.isError is True
        assert payload["error"]["code"] == "confirmation_required"

        result, payload = await call_tool(
            session, "drafts_delete", {"draft_id": draft_id, "confirm": True})
        assert result.isError is False
        assert payload["result"]["deleted"] == 1

        result, payload = await call_tool(
            session, "draft_get", {"draft_id": draft_id})
        assert result.isError is True
        assert payload["error"]["code"] == "not_found"

        # Client create / update / delete with synthetic placeholder data.
        result, payload = await call_tool(
            session, "clients_upsert",
            {"name": "Second Sample", "pan": "AACCP1234F",
             "dob": "02-02-1991", "password": PASSWORD,
             "email": "second@example.com", "group": "Sample Group",
             "confirm": True},
        )
        assert result.isError is False, payload
        created = payload["result"]["client"]
        new_id = created["id"]
        assert payload["result"]["action"] == "created"
        assert created["pan_masked"] == "AACXXXXXXX"
        assert_no_secrets(json.dumps(payload), (seeded.root,))
        assert_no_secrets(json.dumps(payload), (EMAIL,))

        result, payload = await call_tool(
            session, "clients_upsert",
            {"id": new_id, "name": "Second Sample Updated", "confirm": True},
        )
        assert result.isError is False, payload
        assert payload["result"]["action"] == "updated"
        assert payload["result"]["client"]["name"] == "Second Sample Updated"

        result, payload = await call_tool(
            session, "clients_get", {"client_id": new_id})
        assert result.isError is False
        assert payload["result"]["client"]["name"] == "Second Sample Updated"

        result, payload = await call_tool(
            session, "clients_delete", {"client_id": new_id})
        assert result.isError is True
        assert payload["error"]["code"] == "confirmation_required"

        result, payload = await call_tool(
            session, "clients_delete", {"client_id": new_id, "confirm": True})
        assert result.isError is False, payload
        assert payload["result"]["ok"] is True
        assert payload["result"]["deleted"] == 1

        result, payload = await call_tool(
            session, "clients_get", {"client_id": new_id})
        assert result.isError is True
        assert payload["error"]["code"] == "not_found"

        # Turning write mode off blocks writes again immediately.
        vault.update_setting("mcp_write_enabled", False)
        result, payload = await call_tool(
            session, "drafts_create",
            {"title": "Blocked", "content": "x", "confirm": True},
        )
        assert result.isError is True
        assert payload["error"]["code"] == "write_mode_disabled"

        # Audit entries record the tool calls without leaking secrets/paths.
        result, payload = await call_tool(
            session, "audit_list", {"limit": 200})
        assert result.isError is False
        entries = payload["result"]["entries"]
        tools = {item.get("tool") for item in entries}
        assert {"jobs_start", "jobs_stop", "drafts_create",
                "clients_upsert", "clients_delete"} <= tools
        audit_text = json.dumps(entries, ensure_ascii=False)
        assert_no_secrets(audit_text, (str(seeded.root), str(seeded.client_dir)))


def test_http_jobs_writes_and_destructive_tools_gated(http_server):
    run_async(lambda: _write_flow(http_server))


def test_audit_file_on_disk_is_redacted_after_writes(http_server):
    run_async(lambda: _write_flow(http_server))
    with open(http_server.audit_path, encoding="utf-8") as handle:
        text = handle.read()
    assert "clients_upsert" in text
    assert_no_secrets(text, (str(http_server.seeded.root),))
