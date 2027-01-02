# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for GST portal fetch from the web GST workspace (F-74, synthetic data)."""

from __future__ import annotations

import asyncio
import time
from datetime import date
from types import SimpleNamespace

import server.gst_fetch as gst_fetch_module
import server.job_runner as job_runner_module
from core.gst_returns.model import Period, iter_periods
from core.gst_returns.registry import get_report
from core.jobs import JobQueue
from server.gst_fetch import download_plan, run_gst_fetch
from server.job_runner import create_job_runner

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}
TERMINAL = ("completed", "stopped", "failed")

PAN = "AABCP1234F"
GST_USERNAME = "GSTLOGIN01"
PASSWORD = "testpass"
DOB = "01-01-1990"
CLIENT_NAME = "Sample Client"
GSTIN = "00AAAAA0000A0Z0"
FY = "2025-26"


def _add_gst_client(vault, *, pan=PAN, gst_username=GST_USERNAME):
    return vault.add_update_assessee(
        name=CLIENT_NAME,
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


def test_download_plan_full_year_ledger_once_and_returns_monthly():
    period_keys = [p.key for p in iter_periods([FY], kind="month")]
    plan = download_plan(
        ["GSTR1", "CASH"], period_keys,
        full_year=True, fy=FY, today=date(2027, 1, 2),
    )
    ledgers = [task for task in plan if task["definition"].is_ledger]
    returns = [task for task in plan if not task["definition"].is_ledger]
    assert len(ledgers) == 1
    assert ledgers[0]["code"] == "CASH"
    assert ledgers[0]["label"] == f"FY {FY}"
    assert len(returns) == 12
    assert returns[0]["code"] == "GSTR1"

    monthly = download_plan(
        ["GSTR1", "CASH"], ["042025"],
        full_year=False, fy=FY, today=date(2027, 1, 2),
    )
    assert [task["code"] for task in monthly] == ["GSTR1", "CASH"]
    assert all(task["period"] is not None for task in monthly)


def test_gst_fetch_options_and_submit_validation(build_client, vault):
    client_id = _add_gst_client(vault)
    no_gst_id = vault.add_update_assessee(
        name="Second Sample Client",
        pan="AAACT5678G",
        dob=DOB,
        password=PASSWORD,
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )
    client, ctx = build_client()
    queue = JobQueue(runner=lambda _queue, _job_id: None, persist=False)
    ctx.jobs = queue
    try:
        options = client.get(
            "/api/gst/fetch-options",
            params={"client_id": client_id, "fy": FY},
        )
        assert options.status_code == 200, options.text
        data = options.json()
        assert data["client_id"] == client_id
        assert data["gst_ready"] is True
        assert data["fy"] == FY
        assert len(data["fy_choices"]) > 0
        assert any(item["code"] == "GSTR1" and item["display"] == "GSTR-1"
                   for item in data["returns"])
        assert any(item["code"] == "CASH" and item["group"] == "ledger"
                   for item in data["ledgers"])
        assert len(data["periods"]) == 12
        assert data["periods"][0]["key"] == "042025"
        assert data["periods"][0]["label"] == "Apr-2025"
        assert data["full_year"]["key"] == "full"
        text = options.text
        assert PASSWORD not in text
        assert DOB not in text
        assert GST_USERNAME not in text
        assert "C:\\" not in text and "/tmp/" not in text

        bad_fy = client.get(
            "/api/gst/fetch-options",
            params={"client_id": client_id, "fy": "2024-2026"},
        )
        assert bad_fy.status_code == 400
        assert "financial year" in bad_fy.json()["detail"].lower()

        missing = client.get(
            "/api/gst/fetch-options",
            params={"client_id": "missing"},
        )
        assert missing.status_code == 404

        missing_csrf = client.post(
            "/api/gst/fetch",
            json={
                "client_id": client_id,
                "fy": FY,
                "report_codes": ["GSTR1"],
                "period_keys": ["042025"],
            },
        )
        assert missing_csrf.status_code == 400

        def post(body):
            return client.post(
                "/api/gst/fetch", json=body, headers=REQUEST_HEADERS)

        assert post({
            "client_id": client_id, "fy": FY,
            "report_codes": [], "period_keys": ["042025"],
        }).status_code == 400
        assert post({
            "client_id": client_id, "fy": "bad-year",
            "report_codes": ["GSTR1"], "period_keys": ["042025"],
        }).status_code == 400
        assert post({
            "client_id": client_id, "fy": FY,
            "report_codes": ["UNKNOWN"], "period_keys": ["042025"],
        }).status_code == 400
        assert post({
            "client_id": client_id, "fy": FY,
            "report_codes": ["GSTR1"], "period_keys": [],
        }).status_code == 400
        assert post({
            "client_id": client_id, "fy": FY,
            "report_codes": ["GSTR1"], "period_keys": ["042024"],
        }).status_code == 400
        other = post({
            "client_id": no_gst_id, "fy": FY,
            "report_codes": ["GSTR1"], "period_keys": ["042025"],
        })
        assert other.status_code == 400
        assert "gst credentials" in other.json()["detail"].lower()

        res = post({
            "client_id": client_id, "fy": FY,
            "report_codes": ["GSTR1"], "period_keys": ["042025"],
        })
        assert res.status_code == 201, res.text
        job = res.json()["job"]
        assert job["kind"] == "gst_fetch"
        assert job["year_labels"] == [FY]
        assert job["doc_types"] == [{"id": "GSTR1", "label": "GSTR-1"}]
        assert job["rows"][0]["pan_masked"] == "AABXXXXXXX"
        assert job["rows"][0]["year_label"] == "GSTR-1 - Apr-2025"
        assert job["output_dir"] == ""
        body_text = res.text
        assert PAN not in body_text
        assert PASSWORD not in body_text
        assert DOB not in body_text
        assert GST_USERNAME not in body_text
        assert "C:\\" not in body_text

        full = post({
            "client_id": client_id, "fy": FY,
            "report_codes": ["GSTR1", "CASH"], "full_year": True,
        })
        assert full.status_code == 201, full.text
        full_job = full.json()["job"]
        assert len(full_job["rows"]) == 13
        assert any(
            row["year_label"] == f"Electronic Cash Ledger - FY {FY}"
            for row in full_job["rows"]
        )
        assert len({row["id"] for row in full_job["rows"]}) == 13
    finally:
        queue.shutdown()


class _FakeManager:
    last = None

    def __init__(self):
        _FakeManager.last = self
        self.closed = False
        self.page = None

    async def get_context(self, log_callback=None, interactive=True):
        self.page = _FakePage()
        return _FakeContext(self.page)

    async def close(self):
        self.closed = True


class _FakePage:
    def __init__(self):
        self.closed = False
        self.url = "https://services.gst.gov.in/services/auth/fowelcome"

    async def close(self):
        self.closed = True


class _FakeContext:
    def __init__(self, page):
        self.page = page

    async def new_page(self):
        return self.page


def _fake_login_factory(calls, *, result=None):
    async def fake_login(page, username, password, log_callback):
        calls["login"].append({"username": username, "password": password})
        if result is not None:
            return dict(result)
        if log_callback:
            log_callback("[GST] Opening GST portal for GST***...")
        return {
            "ok": True,
            "reason": "accepted",
            "url": "https://services.gst.gov.in/services/auth/fowelcome",
        }

    return fake_login


def _fake_session_factory(calls):
    class FakeSession:
        def __init__(self, page, log=None, stop=None):
            self.page = page
            self.log = log or (lambda _message: None)
            self.stop = stop or (lambda: False)
            calls["sessions"].append(self)

        async def get_json(self, url, timeout_ms=60000):
            calls["snapshots"].append(url)
            return {"body": {"data": {"gstin": GSTIN}}}

        async def open_returns(self):
            calls["open_returns"] += 1
            return True

    return FakeSession


def _install_fake_runner(monkeypatch, calls, *, login_result=None,
                         plan_factory=None):
    monkeypatch.setattr(job_runner_module, "BrowserManager", _FakeManager)
    monkeypatch.setattr(
        gst_fetch_module, "login_gst",
        _fake_login_factory(calls, result=login_result),
    )
    monkeypatch.setattr(
        gst_fetch_module, "GstSession", _fake_session_factory(calls))

    async def fake_download_return(session, client_dir, client, code, period,
                                   **kwargs):
        calls["returns"].append({
            "code": code, "period": period.key, "gstin": client.get("gstin"),
        })
        session.log(f"Fetched {PAN} password={PASSWORD}")
        return SimpleNamespace(
            status="ok", error_message="", files=["sample.json"])

    async def fake_download_ledger(session, client_dir, client, code,
                                   start, until, **kwargs):
        calls["ledgers"].append({
            "code": code, "start": start.isoformat(),
            "until": until.isoformat(), "gstin": client.get("gstin"),
        })
        return [{"status": "ok", "message": "", "rows": 1}]

    monkeypatch.setattr(
        gst_fetch_module, "download_return", fake_download_return)
    monkeypatch.setattr(
        gst_fetch_module, "download_ledger", fake_download_ledger)

    if plan_factory is not None:
        monkeypatch.setattr(gst_fetch_module, "download_plan", plan_factory)


def _sample_plan_factory():
    def factory(codes, period_keys, *, full_year=False, fy=""):
        period = Period.parse("042025", kind="month")
        return [
            {
                "code": "GSTR1", "definition": get_report("GSTR1"),
                "start": period.start, "until": period.end,
                "label": period.label, "period": period,
            },
            {
                "code": "CASH", "definition": get_report("CASH"),
                "start": period.start, "until": period.end,
                "label": period.label, "period": None,
            },
        ]

    return factory


def test_gst_fetch_job_runs_with_fake_portal(build_client, vault, monkeypatch):
    client_id = _add_gst_client(vault)
    client, ctx = build_client()
    queue = JobQueue(runner=create_job_runner(vault), persist=False)
    ctx.jobs = queue
    calls = {
        "login": [], "sessions": [], "snapshots": [],
        "open_returns": 0, "returns": [], "ledgers": [],
    }
    _install_fake_runner(
        monkeypatch, calls, plan_factory=_sample_plan_factory())
    try:
        res = client.post(
            "/api/gst/fetch",
            json={
                "client_id": client_id,
                "fy": FY,
                "report_codes": ["GSTR1", "CASH"],
                "period_keys": ["042025"],
            },
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 201, res.text
        job_id = res.json()["job"]["id"]
        done = _wait_terminal(client, job_id)
        assert done["status"] == "completed", (
            done.get("error"), done.get("logs"), done.get("rows")
        )
        assert done["message"] == "GST fetch finished."
        assert all(row["terminal"] for row in done["rows"])
        statuses = [row["status"] for row in done["rows"]]
        assert any("Saved" in status for status in statuses)
        log_text = "\n".join(line["line"] for line in done["logs"])
        assert "Fetching GSTR-1 for Apr-2025 (1/2)..." in log_text
        assert "GST fetch finished." in log_text
        assert "AABXXXXXXX" in log_text
        assert "[hidden]" in log_text
        assert PAN not in log_text
        assert PASSWORD not in log_text
        assert DOB not in log_text

        assert len(calls["login"]) == 1
        assert calls["login"][0]["username"] == GST_USERNAME
        assert calls["open_returns"] == 1
        assert calls["returns"][0]["gstin"] == GSTIN
        assert calls["ledgers"][0]["gstin"] == GSTIN
        assert _FakeManager.last is not None
        assert _FakeManager.last.closed is True
        assert _FakeManager.last.page.closed is True

        public_text = client.get(f"/api/jobs/{job_id}").text
        assert PAN not in public_text
        assert PASSWORD not in public_text
        assert DOB not in public_text
        assert GST_USERNAME not in public_text
        assert "C:\\" not in public_text
    finally:
        queue.shutdown()


def test_gst_fetch_login_failure_flags_gst_only_client(
    build_client, vault, monkeypatch
):
    gst_only_id = _add_gst_client(vault, pan="")
    client, ctx = build_client()
    queue = JobQueue(runner=create_job_runner(vault), persist=False)
    ctx.jobs = queue
    calls = {
        "login": [], "sessions": [], "snapshots": [],
        "open_returns": 0, "returns": [], "ledgers": [],
    }
    _install_fake_runner(
        monkeypatch, calls,
        login_result={"ok": True, "reason": "credentials", "url": ""},
        plan_factory=_sample_plan_factory(),
    )
    try:
        res = client.post(
            "/api/gst/fetch",
            json={
                "client_id": gst_only_id,
                "fy": FY,
                "report_codes": ["GSTR1"],
                "period_keys": ["042025"],
            },
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 201, res.text
        done = _wait_terminal(client, res.json()["job"]["id"])
        assert done["status"] == "failed", done
        assert done["error"] == (
            "GST login failed. Check the GST username and password."
        )
        assert done["message"] == "The GST fetch job failed."
        assert all(row["terminal"] for row in done["rows"])
        assert all(
            row["status"].startswith("Could not sign in")
            for row in done["rows"]
        )
        log_text = "\n".join(line["line"] for line in done["logs"])
        assert PASSWORD not in log_text
        assert "GST:GSTLOGIN01" in vault.get_credential_invalid()
        assert calls["returns"] == []
        assert _FakeManager.last.closed is True
        assert _FakeManager.last.page.closed is True
    finally:
        queue.shutdown()


def test_run_gst_fetch_respects_cancellation(monkeypatch):
    calls = {
        "login": [], "sessions": [], "snapshots": [],
        "open_returns": 0, "returns": [], "ledgers": [],
    }
    _install_fake_runner(
        monkeypatch, calls, plan_factory=_sample_plan_factory())
    state = {"stopped": False}

    async def cancel_after_first(session, client_dir, client, code, period,
                                 **kwargs):
        state["stopped"] = True
        return SimpleNamespace(status="ok", error_message="", files=[])

    monkeypatch.setattr(
        gst_fetch_module, "download_return", cancel_after_first)
    page = _FakePage()
    client = {
        "id": "c1", "name": CLIENT_NAME, "pan": PAN,
        "gst_username": GST_USERNAME, "gst_password": PASSWORD,
    }
    result = asyncio.run(run_gst_fetch(
        client=client,
        client_dir="unused-client-folder",
        codes=["GSTR1", "CASH"],
        period_keys=["042025"],
        fy=FY,
        page=page,
        log=lambda _message: None,
        stop=lambda: state["stopped"],
    ))
    assert result["ok"] is True
    assert result["cancelled"] is True
    assert len(result["results"]) == 1
    assert result["results"][0]["code"] == "GSTR1"
    assert calls["ledgers"] == []
    assert page.closed is True
