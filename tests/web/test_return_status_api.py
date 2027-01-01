# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for live return-status checks from the web workspace (F-74)."""

from __future__ import annotations

import asyncio
import time

import automation.return_status as return_status_module
import server.job_runner as job_runner_module
from config import _app_dir, _bundled_dir
from core.jobs import JobQueue
from core.years import ay_json_path, load_ay_list
from server.job_runner import create_job_runner

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}
TERMINAL = ("completed", "stopped", "failed")


def _ay_value() -> str:
    entries = load_ay_list(ay_json_path(_app_dir(), _bundled_dir()))
    for entry in entries:
        if not entry.get("enabled", True):
            continue
        year = entry.get("year") or {}
        if year.get("AY"):
            return str(year["AY"])
    raise AssertionError("no enabled AY found")


def _add_client(vault, *, name="Sample Client", pan="AABCP1234F"):
    return vault.add_update_assessee(
        name=name,
        pan=pan,
        dob="01-01-1990",
        password="testpass",
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )


def _wait_terminal(client, job_id, timeout=8.0):
    deadline = time.monotonic() + timeout
    seen = {}
    while time.monotonic() < deadline:
        res = client.get(f"/api/jobs/{job_id}")
        assert res.status_code == 200
        seen = res.json()["job"]
        if seen["status"] in TERMINAL:
            return seen
        time.sleep(0.02)
    raise AssertionError(f"job did not finish: {seen}")


def test_return_status_live_check_endpoint_and_runner(
    build_client, vault, monkeypatch
):
    client_id = _add_client(vault)
    year = _ay_value()
    client, ctx = build_client()

    calls = {"login": [], "logout": [], "check": []}

    class FakeContext:
        async def new_page(self):
            return object()

    class FakeBrowserManager:
        async def get_context(self, log_callback=None, interactive=False):
            return FakeContext()

        async def close(self):
            return None

    async def fake_login(pan, password, log_cb, context, is_running=None):
        calls["login"].append({"pan": pan, "password": password})
        return object()

    async def fake_logout(page, log_cb):
        calls["logout"].append(True)

    async def fake_check(page, assessment_year, log_cb, pan="", dob=""):
        calls["check"].append({
            "year": assessment_year, "pan": pan, "dob": dob,
        })
        return {
            "ok": True,
            "reason": "",
            "status": "ITR processed",
            "status_date": "10-Sep-2025",
            "filing_date": "05-Sep-2025",
            "ack_no": "123456789012345",
            "filed": True,
            "section": "139(1)",
            "revised": False,
            "revised_section": "",
            "rectified": False,
            "e_verified": True,
            "processed": True,
            "refund_status": "Refund paid",
            "everify_pending": False,
        }

    monkeypatch.setattr(job_runner_module, "BrowserManager", FakeBrowserManager)
    monkeypatch.setattr(job_runner_module, "login_itd", fake_login)
    monkeypatch.setattr(job_runner_module, "logout_itd", fake_logout)
    monkeypatch.setattr(
        return_status_module, "check_return_status", fake_check
    )

    queue = JobQueue(runner=create_job_runner(vault), persist=False)
    ctx.jobs = queue
    try:
        meta = client.get("/api/income-tax/return-status")
        assert meta.status_code == 200
        assert year in [item["value"] for item in meta.json()["year_options"]]

        bad_year = client.post(
            "/api/income-tax/return-status/check",
            json={"client_ids": [client_id], "year": "AY 1999-00"},
            headers=REQUEST_HEADERS,
        )
        assert bad_year.status_code == 400
        assert "assessment year" in bad_year.json()["detail"].lower()

        missing_csrf = client.post(
            "/api/income-tax/return-status/check",
            json={"client_ids": [client_id], "year": year},
        )
        assert missing_csrf.status_code == 400

        res = client.post(
            "/api/income-tax/return-status/check",
            json={"client_ids": [client_id], "year": year},
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 201, res.text
        submitted = res.json()["job"]
        assert submitted["kind"] == "return_status"
        assert submitted["year_labels"] == [year]
        assert submitted["doc_types"] == [
            {"id": "return_status", "label": "Return Status"}
        ]
        assert submitted["rows"][0]["pan_masked"] == "AABXXXXXXX"
        assert "AABCP1234F" not in res.text
        assert "testpass" not in res.text
        assert "01-01-1990" not in res.text

        done = _wait_terminal(client, submitted["id"])
        assert done["status"] == "completed", done
        assert done["message"] == "Return status check finished."
        assert done["rows"][0]["terminal"] is True
        assert "ITR processed" in done["rows"][0]["status"]
        assert done["rows"][0]["status"].endswith("(10-Sep-2025)")
        assert calls["login"] == [{"pan": "AABCP1234F", "password": "testpass"}]
        assert calls["logout"] == [True]
        assert calls["check"] == [{
            "year": year, "pan": "AABCP1234F", "dob": "01-01-1990",
        }]

        saved = client.get(
            "/api/income-tax/return-status", params={"year": year}
        ).json()
        assert saved["rows"]
        row = saved["rows"][0]
        assert row["pan"] == "AABCP1234F"
        assert row["status"] == "ITR processed"
        assert row["ack_no"] == "123456789012345"
        assert row["filed"] is True
        assert row["e_verified"] is True
        assert row["everify_pending"] is False
        assert "testpass" not in res.text
    finally:
        queue.shutdown()


def test_return_status_check_requires_income_tax_credentials(
    build_client, vault
):
    gst_only = vault.add_update_assessee(
        name="Sample GST Client",
        pan="",
        dob="",
        password="",
        gst_username="GSTLOGIN01",
        gst_password="testpass",
        enable_income_tax=False,
        enable_gst=True,
        enable_tds=False,
    )
    client, ctx = build_client()
    queue = JobQueue(runner=create_job_runner(vault), persist=False)
    ctx.jobs = queue
    year = _ay_value()
    try:
        no_clients = client.post(
            "/api/income-tax/return-status/check",
            json={"client_ids": [], "year": year},
            headers=REQUEST_HEADERS,
        )
        assert no_clients.status_code == 400
        assert "client" in no_clients.json()["detail"].lower()

        bad_client = client.post(
            "/api/income-tax/return-status/check",
            json={"client_ids": [gst_only], "year": year},
            headers=REQUEST_HEADERS,
        )
        assert bad_client.status_code == 400
        assert "income tax credentials" in bad_client.json()["detail"].lower()
    finally:
        queue.shutdown()
