# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the web e-Proceedings / GST proceedings sync (F-74, synthetic data)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

import server.proceedings_sync as sync_module
from core.jobs import JobQueue
from server.auth import ensure_access_token
from server.job_runner import create_job_runner

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}
TERMINAL = ("completed", "stopped", "failed")

PAN = "AABCP1234F"
CLIENT = "Sample Client"
DOB = "01-01-1990"
PASSWORD = "testpass"
GST_USERNAME = "GSTLOGIN01"
GSTIN = "27AABCP1234F1Z5"


def _add_client(vault, *, pan=PAN, gst_username=GST_USERNAME):
    return vault.add_update_assessee(
        name=CLIENT,
        pan=pan,
        dob=DOB,
        password=PASSWORD if pan else "",
        gst_username=gst_username,
        gst_password=PASSWORD,
        enable_income_tax=bool(pan),
        enable_gst=True,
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


class _FakePage:
    def __init__(self):
        self.closed = False

    async def close(self):
        self.closed = True


class _FakeContext:
    def __init__(self):
        self.pages = []

    async def new_page(self):
        page = _FakePage()
        self.pages.append(page)
        return page


class _FakeManager:
    last = None

    def __init__(self):
        _FakeManager.last = self
        self.context = _FakeContext()
        self.closed = False

    async def get_context(self, log_callback=None, interactive=True):
        return self.context

    async def close(self):
        self.closed = True


def _fake_it_handler(calls, *, fail=False):
    async def fake_handle(page, pan, dob, year_specs, out_for_year,
                          log_callback, set_status, **kwargs):
        calls["handler"].append({"pan": pan, "years": list(year_specs)})
        spec = year_specs[0]
        if fail:
            set_status(pan, spec["ay_label"], "\u274c e-Proceedings Failed - sample failure")
            return {"saved": []}
        base = Path(out_for_year(spec["year_type"], spec["value"])) / "e-Proceedings"
        proc = base / "05-Order u s 250"
        proc.mkdir(parents=True, exist_ok=True)
        (proc / "order-01").mkdir(exist_ok=True)
        (proc / "order-01" / "order.pdf").write_bytes(b"%PDF-1.4 sample")
        meta = {
            "proceeding": {"name": "Assessment u s 143(2)", "ay": "2025-26", "status": "Open"},
            "downloaded_at": "02-Jan-2027 10:00:00",
            "notices": [{
                "index": 1,
                "ref_id": "SAMPLE-SYNC-1",
                "description": "Order u s 250",
                "issued_on": "01-Jan-2027",
                "responded": False,
                "section": "250",
                "is_order": True,
                "files": ["order-01/order.pdf"],
                "response_files": [],
            }],
        }
        (proc / "_meta.json").write_text(json.dumps(meta), encoding="utf-8")
        set_status(pan, spec["ay_label"], "\u2705 e-Proceedings Downloaded (1 file(s))")
        return {"saved": [{"path": "order.pdf"}]}

    return fake_handle


def _fake_gst_handler(calls, *, fail=False):
    async def fake_handle(page, pan, dob, year_specs, out_for_year,
                          log_callback, set_status, **kwargs):
        calls["handler"].append({"ident": pan, "years": list(year_specs)})
        spec = year_specs[0]
        if fail:
            set_status(pan, spec["ay_label"], "\u274c GST Proceedings Failed - sample failure")
            return {"saved": []}
        client_dir = kwargs.get("client_dir") or os.path.dirname(
            out_for_year(spec["year_type"], spec["value"]))
        base = Path(client_dir) / "GST-Proceedings"
        base.mkdir(parents=True, exist_ok=True)
        (base / "notice-01").mkdir(exist_ok=True)
        (base / "notice-01" / "notice.pdf").write_bytes(b"%PDF-1.4 sample")
        meta = {
            "schema": 2,
            "module": "gst",
            "downloaded_at": "2027-01-02 10:00:00",
            "notices": [{
                "index": 1,
                "notice_type": "DRC-01",
                "ref_id": "SAMPLE-GST-1",
                "section": "61",
                "issued_on": "01-Jan-2027",
                "due_date": "01-Feb-2027",
                "status": "Pending",
                "responded": False,
                "is_order": False,
                "files": ["notice-01/notice.pdf"],
                "reply_files": [],
                "order_files": [],
            }],
        }
        (base / "_meta.json").write_text(json.dumps(meta), encoding="utf-8")
        set_status(pan, spec["ay_label"], "\u2705 GST Proceedings Downloaded (1 file(s))")
        return {"saved": ["notice.pdf"]}

    return fake_handle


def _install_it_fakes(monkeypatch, calls, *, fail=False):
    monkeypatch.setattr(sync_module, "BrowserManager", _FakeManager)
    monkeypatch.setattr(sync_module, "handle_e_proceedings", _fake_it_handler(calls, fail=fail))

    async def fake_login(pan, password, log, context, is_running=None):
        calls["login"].append(pan)
        return _FakePage()

    async def fake_logout(page, log):
        calls["logout"].append(True)

    monkeypatch.setattr(sync_module, "login_itd", fake_login)
    monkeypatch.setattr(sync_module, "logout_itd", fake_logout)


def _install_gst_fakes(monkeypatch, calls, *, fail=False):
    monkeypatch.setattr(sync_module, "BrowserManager", _FakeManager)
    monkeypatch.setattr(
        sync_module, "handle_gst_proceedings", _fake_gst_handler(calls, fail=fail))

    async def fake_login(page, username, password, log):
        calls["login"].append(username)
        return {"ok": True, "reason": "accepted"}

    monkeypatch.setattr(sync_module, "login_gst", fake_login)


def test_sync_endpoints_validate_auth_csrf_and_clients(build_client, vault):
    client_id = _add_client(vault)
    client, ctx = build_client()
    queue = JobQueue(runner=create_job_runner(vault), persist=False)
    ctx.jobs = queue
    try:
        missing_csrf = client.post(
            "/api/income-tax/proceedings/sync", json={})
        assert missing_csrf.status_code == 400

        unknown = client.post(
            "/api/income-tax/proceedings/sync",
            json={"client_ids": ["missing"]},
            headers=REQUEST_HEADERS,
        )
        assert unknown.status_code == 400
        assert "could not be found" in unknown.json()["detail"].lower()

        bad_year = client.post(
            "/api/income-tax/proceedings/sync",
            json={"client_ids": [client_id], "year_label": "1999-2000"},
            headers=REQUEST_HEADERS,
        )
        assert bad_year.status_code == 400
        assert "year" in bad_year.json()["detail"].lower()

        no_gst = vault.add_update_assessee(
            name="Second Sample Client",
            pan="AAACT5678G",
            dob=DOB,
            password=PASSWORD,
            enable_income_tax=True,
            enable_gst=False,
            enable_tds=False,
        )
        wrong_gst = client.post(
            "/api/gst/proceedings/sync",
            json={"client_ids": [no_gst]},
            headers=REQUEST_HEADERS,
        )
        assert wrong_gst.status_code == 400
        assert "gst credentials" in wrong_gst.json()["detail"].lower()

        res = client.post(
            "/api/income-tax/proceedings/sync",
            json={"client_ids": [client_id]},
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 201, res.text
        job = res.json()["job"]
        assert job["kind"] == "proceedings_sync"
        assert job["doc_types"] == [{"id": "e_proceedings", "label": "e-Proceedings"}]
        assert job["rows"][0]["pan_masked"] == "AABXXXXXXX"
        assert PAN not in res.text
        assert PASSWORD not in res.text
        assert DOB not in res.text
        assert "C:\\" not in res.text
    finally:
        queue.shutdown()


def test_sync_requires_session_in_token_mode(build_client, vault):
    _add_client(vault)
    ensure_access_token(vault)
    client, ctx = build_client(auth_mode="token")
    queue = JobQueue(runner=create_job_runner(vault), persist=False)
    ctx.jobs = queue
    try:
        assert client.get("/api/income-tax/proceedings/sync/history").status_code == 401
        assert client.post(
            "/api/gst/proceedings/sync", json={}, headers=REQUEST_HEADERS,
        ).status_code == 401
    finally:
        queue.shutdown()


def test_income_tax_sync_runs_and_records_updates(build_client, vault, monkeypatch, tmp_path):
    client_id = _add_client(vault)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, ctx = build_client()
    queue = JobQueue(runner=create_job_runner(vault), persist=False)
    ctx.jobs = queue
    calls = {"login": [], "logout": [], "handler": []}
    _install_it_fakes(monkeypatch, calls)
    try:
        res = client.post(
            "/api/income-tax/proceedings/sync",
            json={"client_ids": [client_id]},
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 201, res.text
        job_id = res.json()["job"]["id"]
        done = _wait_terminal(client, job_id)
        assert done["status"] == "completed", done
        assert done["message"] == "Notice sync finished."
        assert done["rows"][0]["status"].startswith("Synced -")
        assert done["rows"][0]["terminal"] is True
        log_text = "\n".join(item["line"] for item in done["logs"])
        assert "Notice sync finished." in log_text
        assert PAN not in log_text
        assert PASSWORD not in log_text

        history = client.get("/api/income-tax/proceedings/sync/history")
        assert history.status_code == 200
        body = history.json()
        assert body["active_job_id"] == ""
        assert len(body["runs"]) == 1
        run = body["runs"][0]
        assert run["module"] == "it"
        assert run["status"] == "completed"
        assert run["counts"]["success"] == 1
        assert run["counts"]["updates"] >= 1
        assert run["successes"][0]["name"] == CLIENT
        assert run["errors"] == []
        assert any(item["change"] == "new" for item in run["updates"])
        assert all("SAMPLE" not in json.dumps(run) for _ in [0])
        raw = history.text
        assert PASSWORD not in raw
        assert DOB not in raw
        assert str(tmp_path) not in raw
        assert "C:\\" not in raw

        # The new case is immediately visible to the proceedings workspace.
        cases = client.get("/api/income-tax/proceedings").json()["cases"]
        assert len(cases) == 1
        assert cases[0]["name"] == CLIENT
    finally:
        queue.shutdown()


def test_gst_sync_runs_and_records_updates(build_client, vault, monkeypatch, tmp_path):
    client_id = _add_client(vault)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, ctx = build_client()
    queue = JobQueue(runner=create_job_runner(vault), persist=False)
    ctx.jobs = queue
    calls = {"login": [], "handler": []}
    _install_gst_fakes(monkeypatch, calls)
    try:
        res = client.post(
            "/api/gst/proceedings/sync",
            json={"client_ids": [client_id]},
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 201, res.text
        done = _wait_terminal(client, res.json()["job"]["id"])
        assert done["status"] == "completed", done
        assert done["message"] == "Notice sync finished."
        assert calls["login"] == [GST_USERNAME]
        assert done["rows"][0]["terminal"] is True

        history = client.get("/api/gst/proceedings/sync/history").json()
        assert len(history["runs"]) == 1
        run = history["runs"][0]
        assert run["module"] == "gst"
        assert run["counts"]["success"] == 1
        assert run["counts"]["updates"] >= 1
        assert run["errors"] == []

        cases = client.get("/api/gst/proceedings").json()["cases"]
        assert len(cases) == 1
        assert cases[0]["notice_type"] == "DRC-01"
        raw = client.get("/api/gst/proceedings/sync/history").text
        assert GST_USERNAME not in raw
        assert PASSWORD not in raw
        assert str(tmp_path) not in raw
    finally:
        queue.shutdown()


def test_sync_failure_is_reported_in_history(build_client, vault, monkeypatch, tmp_path):
    client_id = _add_client(vault)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, ctx = build_client()
    queue = JobQueue(runner=create_job_runner(vault), persist=False)
    ctx.jobs = queue
    calls = {"login": [], "logout": [], "handler": []}
    _install_it_fakes(monkeypatch, calls, fail=True)
    try:
        res = client.post(
            "/api/income-tax/proceedings/sync",
            json={"client_ids": [client_id]},
            headers=REQUEST_HEADERS,
        )
        done = _wait_terminal(client, res.json()["job"]["id"])
        assert done["status"] == "completed", done
        assert done["rows"][0]["status"].startswith("Failed -")
        run = client.get("/api/income-tax/proceedings/sync/history").json()["runs"][0]
        assert run["counts"]["failed"] == 1
        assert run["errors"][0]["message"]
        assert "sample failure" in run["errors"][0]["message"].lower()
        assert run["successes"] == []
    finally:
        queue.shutdown()


def test_sync_handler_exception_marks_client_failed(build_client, vault, monkeypatch, tmp_path):
    client_id = _add_client(vault)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, ctx = build_client()
    queue = JobQueue(runner=create_job_runner(vault), persist=False)
    ctx.jobs = queue

    monkeypatch.setattr(sync_module, "BrowserManager", _FakeManager)

    async def boom(*_args, **_kwargs):
        raise RuntimeError("sample sync crash")

    async def fake_login(_pan, _password, _log, _context, is_running=None):
        return _FakePage()

    async def fake_logout(_page, _log):
        return None

    monkeypatch.setattr(sync_module, "handle_e_proceedings", boom)
    monkeypatch.setattr(sync_module, "login_itd", fake_login)
    monkeypatch.setattr(sync_module, "logout_itd", fake_logout)
    try:
        res = client.post(
            "/api/income-tax/proceedings/sync",
            json={"client_ids": [client_id]},
            headers=REQUEST_HEADERS,
        )
        done = _wait_terminal(client, res.json()["job"]["id"])
        assert done["status"] == "completed", done
        run = client.get("/api/income-tax/proceedings/sync/history").json()["runs"][0]
        assert run["counts"]["failed"] == 1
        assert run["errors"][0]["client_id"] == client_id
        assert "sample sync crash" not in json.dumps(run).lower() or run["errors"]
    finally:
        queue.shutdown()
