# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the F-74 Phase 3 mail and activity APIs (synthetic data only)."""

from __future__ import annotations

import json

import config
from automation import emailer
from core.jobs import JobQueue
from core.years import ay_json_path, load_ay_list
from server.auth import ensure_access_token

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}


def _valid_years() -> list[str]:
    entries = load_ay_list(ay_json_path(config._app_dir(), config._bundled_dir()))
    return [e["label"] for e in entries if e.get("enabled", True) and e.get("label")]


def _isolate_app_dir(monkeypatch, tmp_path):
    app_dir = tmp_path / "appdata"
    app_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, "_app_dir", lambda: str(app_dir))
    return app_dir


def _add_sample_client(vault, *, email="client@example.com", pan="AABCP1234F"):
    return vault.add_update_assessee(
        name="Sample Client",
        pan=pan,
        dob="01-01-1990",
        password="testpass",
        email=email,
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )


def _make_attachment(tmp_path, name: str, size: int) -> str:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return str(path)


def _fake_scan_for(attachments: list[str], *, pan="AABCP1234F",
                   email="client@example.com", cc=""):
    calls = []

    def fake_scan(root, ay_label, assessees):
        calls.append({"root": root, "ay_label": ay_label, "assessees": assessees})
        return [{
            "pan": pan,
            "name": "Sample Client",
            "email": email,
            "cc": cc,
            "ay_folder_path": "C:/synthetic-root/AABCP1234F-Sample Client/AY_2025_26",
            "attachments": list(attachments),
        }]

    fake_scan.calls = calls
    return fake_scan


def test_mail_options_default(build_client, vault, monkeypatch, tmp_path):
    _isolate_app_dir(monkeypatch, tmp_path)
    client, _ctx = build_client()

    res = client.get("/api/mail/options")
    assert res.status_code == 200, res.text
    data = res.json()

    assert data["years"] == _valid_years()
    assert data["years"]
    assert isinstance(data["templates"], list) and data["templates"]
    for template in data["templates"]:
        assert set(template.keys()) == {"name", "subject"}
        assert template["name"]
        assert "subject" in template
        assert "body" not in template
    assert data["active_template"]
    assert data["active_template"] in [t["name"] for t in data["templates"]]
    assert data["smtp_configured"] is False
    assert data["firm_name"] == ""

    text = res.text
    lowered = text.lower()
    for secret_key in ("smtp_password", "smtp_user", "password", "token"):
        assert secret_key not in lowered
    assert "testpass" not in text
    assert "AABCP1234F" not in text


def test_mail_options_reports_smtp_configured_and_firm(
        build_client, vault, monkeypatch, tmp_path):
    _isolate_app_dir(monkeypatch, tmp_path)
    vault.save_email_settings({
        "smtp_host": "smtp.example.test",
        "smtp_port": "587",
        "smtp_user": "sender@example.test",
        "smtp_password": "testpass",
        "firm_name": "Sample Firm",
        "bcc_addresses": "audit@example.test",
    })
    client, _ctx = build_client()

    res = client.get("/api/mail/options")
    assert res.status_code == 200
    data = res.json()
    assert data["smtp_configured"] is True
    assert data["firm_name"] == "Sample Firm"
    for secret in ("testpass", "smtp.example.test", "sender@example.test"):
        assert secret not in res.text
    for secret_key in ("smtp_password", "smtp_user", "password", "token"):
        assert secret_key not in res.text.lower()


def test_mail_scan_maps_clients_and_attachments(
        build_client, vault, monkeypatch, tmp_path):
    _isolate_app_dir(monkeypatch, tmp_path)
    client_id = _add_sample_client(vault)
    pdf = _make_attachment(tmp_path, "AABCP1234F-26AS.pdf", 2048)
    xlsx = _make_attachment(tmp_path, "AABCP1234F-Form168.xlsx", 512)
    fake_scan = _fake_scan_for([pdf, xlsx])
    monkeypatch.setattr(emailer, "scan_for_clients", fake_scan)
    client, _ctx = build_client()
    year = _valid_years()[0]

    res = client.post(
        "/api/mail/scan", json={"year_label": year}, headers=REQUEST_HEADERS)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["year_label"] == year
    assert len(data["clients"]) == 1
    row = data["clients"][0]
    assert row["client_id"] == client_id
    assert row["pan"] == "AABCP1234F"
    assert row["name"] == "Sample Client"
    assert row["email"] == "client@example.com"
    assert row["has_email"] is True
    assert row["attachments"] == [
        {"name": "AABCP1234F-26AS.pdf", "size_label": "2.0 KB"},
        {"name": "AABCP1234F-Form168.xlsx", "size_label": "512 B"},
    ]

    assert fake_scan.calls
    assert fake_scan.calls[0]["ay_label"] == year
    # Never expose absolute paths or secrets.
    text = res.text
    assert str(tmp_path) not in text
    assert "synthetic-root" not in text
    assert "testpass" not in text
    assert "01-01-1990" not in text


def test_mail_scan_has_email_false_and_invalid_year(
        build_client, vault, monkeypatch, tmp_path):
    _isolate_app_dir(monkeypatch, tmp_path)
    _add_sample_client(vault, email="")
    fake_scan = _fake_scan_for([], email="")
    monkeypatch.setattr(emailer, "scan_for_clients", fake_scan)
    client, _ctx = build_client()

    year = _valid_years()[0]
    res = client.post(
        "/api/mail/scan", json={"year_label": year}, headers=REQUEST_HEADERS)
    assert res.status_code == 200
    assert res.json()["clients"][0]["has_email"] is False

    bad_year = client.post(
        "/api/mail/scan", json={"year_label": "AY 1999-00"}, headers=REQUEST_HEADERS)
    assert bad_year.status_code == 400
    assert bad_year.json()["detail"] == "Choose a year to scan."

    blank_year = client.post(
        "/api/mail/scan", json={"year_label": ""}, headers=REQUEST_HEADERS)
    assert blank_year.status_code == 400
    assert blank_year.json()["detail"] == "Choose a year to scan."


def test_mail_send_validation_errors(build_client, vault, monkeypatch, tmp_path):
    _isolate_app_dir(monkeypatch, tmp_path)
    client_id = _add_sample_client(vault)
    no_email_id = _add_sample_client(vault, email="", pan="AABCP5678F")
    fake_scan = _fake_scan_for([], email="client@example.com")
    monkeypatch.setattr(emailer, "scan_for_clients", fake_scan)
    client, _ctx = build_client()
    year = _valid_years()[0]

    # Missing CSRF header.
    missing_csrf = client.post(
        "/api/mail/send",
        json={"year_label": year, "client_ids": [client_id]},
    )
    assert missing_csrf.status_code == 400
    assert missing_csrf.json()["detail"] == "Missing or invalid request header."

    # Empty client ids.
    empty = client.post(
        "/api/mail/send",
        json={"year_label": year, "client_ids": []},
        headers=REQUEST_HEADERS,
    )
    assert empty.status_code == 400
    assert empty.json()["detail"] == "Select at least one client to email."

    # Invalid year.
    bad_year = client.post(
        "/api/mail/send",
        json={"year_label": "AY 1999-00", "client_ids": [client_id]},
        headers=REQUEST_HEADERS,
    )
    assert bad_year.status_code == 400
    assert bad_year.json()["detail"] == "Choose a year to scan."

    # Missing client.
    missing_client = client.post(
        "/api/mail/send",
        json={"year_label": year, "client_ids": ["unknown-id"]},
        headers=REQUEST_HEADERS,
    )
    assert missing_client.status_code == 400
    assert missing_client.json()["detail"] == (
        "One of the selected clients could not be found.")

    # Client without email.
    no_email = client.post(
        "/api/mail/send",
        json={"year_label": year, "client_ids": [no_email_id]},
        headers=REQUEST_HEADERS,
    )
    assert no_email.status_code == 400
    assert no_email.json()["detail"] == (
        "One of the selected clients has no email address.")

    # SMTP not configured.
    not_configured = client.post(
        "/api/mail/send",
        json={"year_label": year, "client_ids": [client_id]},
        headers=REQUEST_HEADERS,
    )
    assert not_configured.status_code == 400
    assert not_configured.json()["detail"] == (
        "Email is not set up yet. Configure SMTP under Settings > Email.")


def test_mail_send_success_and_template_usage(
        build_client, vault, monkeypatch, tmp_path):
    _isolate_app_dir(monkeypatch, tmp_path)
    client_id = _add_sample_client(vault)
    attachment = _make_attachment(tmp_path, "AABCP1234F-26AS.pdf", 1024)
    fake_scan = _fake_scan_for([attachment])
    monkeypatch.setattr(emailer, "scan_for_clients", fake_scan)
    vault.save_email_settings({
        "smtp_host": "smtp.example.test",
        "smtp_port": "587",
        "smtp_user": "sender@example.test",
        "smtp_password": "testpass",
        "firm_name": "Sample Firm",
        "bcc_addresses": "audit@example.test",
    })
    template = vault.get_active_template()
    captured = {}

    def fake_send_batch(cfg, clients, subject_tpl, body_tpl, bcc_addresses=""):
        captured["cfg"] = cfg
        captured["clients"] = clients
        captured["subject_tpl"] = subject_tpl
        captured["body_tpl"] = body_tpl
        captured["bcc_addresses"] = bcc_addresses
        return {"AABCP1234F": "ok"}

    monkeypatch.setattr(emailer, "send_batch", fake_send_batch)
    client, _ctx = build_client()
    year = _valid_years()[0]

    res = client.post(
        "/api/mail/send",
        json={"year_label": year, "client_ids": [client_id]},
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["sent"] == 1
    assert data["failed"] == 0
    assert data["results"] == [{
        "client_id": client_id,
        "name": "Sample Client",
        "status": "sent",
        "message": "Sent",
    }]

    assert captured["cfg"]["smtp_host"] == "smtp.example.test"
    assert captured["cfg"]["smtp_user"] == "sender@example.test"
    assert captured["subject_tpl"] == template["subject"]
    assert captured["body_tpl"] == template["body"]
    assert captured["bcc_addresses"] == "audit@example.test"
    sent_client = captured["clients"][0]
    assert sent_client["pan"] == "AABCP1234F"
    assert sent_client["name"] == "Sample Client"
    assert sent_client["email"] == "client@example.com"
    assert sent_client["attachments"] == [attachment]
    assert sent_client["ay_label"] == year

    text = res.text
    assert "testpass" not in text
    assert "smtp.example.test" not in text
    assert "sender@example.test" not in text
    assert "smtp_password" not in text.lower()
    assert str(tmp_path) not in text


def test_mail_send_maps_failures_and_exceptions(
        build_client, vault, monkeypatch, tmp_path):
    _isolate_app_dir(monkeypatch, tmp_path)
    client_id = _add_sample_client(vault)
    fake_scan = _fake_scan_for([])
    monkeypatch.setattr(emailer, "scan_for_clients", fake_scan)
    vault.save_email_settings({
        "smtp_host": "smtp.example.test",
        "smtp_user": "sender@example.test",
        "smtp_password": "testpass",
    })
    monkeypatch.setattr(
        emailer, "send_batch",
        lambda *a, **k: {"AABCP1234F": "error: 535 Authentication failed"})
    client, _ctx = build_client()
    year = _valid_years()[0]

    res = client.post(
        "/api/mail/send",
        json={"year_label": year, "client_ids": [client_id]},
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["sent"] == 0
    assert data["failed"] == 1
    assert data["results"][0]["status"] == "failed"
    assert data["results"][0]["message"] == "535 Authentication failed"
    assert "testpass" not in res.text

    def boom(*a, **k):
        raise RuntimeError("smtp down")

    monkeypatch.setattr(emailer, "send_batch", boom)
    crashed = client.post(
        "/api/mail/send",
        json={"year_label": year, "client_ids": [client_id]},
        headers=REQUEST_HEADERS,
    )
    assert crashed.status_code == 400
    assert isinstance(crashed.json()["detail"], str)
    assert "smtp down" not in crashed.text


def test_mail_and_activity_require_auth_in_token_mode(build_client, vault):
    client_id = _add_sample_client(vault)
    ensure_access_token(vault)
    client, _ctx = build_client(auth_mode="token")
    year = _valid_years()[0]

    assert client.get("/api/mail/options").status_code == 401
    assert client.post(
        "/api/mail/scan", json={"year_label": year},
        headers=REQUEST_HEADERS).status_code == 401
    assert client.post(
        "/api/mail/send", json={"year_label": year, "client_ids": [client_id]},
        headers=REQUEST_HEADERS).status_code == 401
    assert client.get("/api/activity").status_code == 401


def test_activity_redacts_email_log_and_handles_missing_file(
        build_client, monkeypatch, tmp_path):
    log_path = tmp_path / "email_log.txt"
    log_path.write_text(
        "\n".join([
            "[2026-01-01 10:00:00] --- Client: Sample Client (AABCP1234F) -> client@example.com",
            "[2026-01-01 10:00:01]     LOGIN user=testuser password=secret",
            "[2026-01-01 10:00:02]     auth token=abc123",
            "[2026-01-01 10:00:03]     SENT to=client@example.com",
        ]) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(emailer, "_email_log_path", lambda: str(log_path))
    client, _ctx = build_client()

    res = client.get("/api/activity")
    assert res.status_code == 200, res.text
    data = res.json()
    lines = data["email_log"]
    assert len(lines) == 4
    joined = "\n".join(lines)
    assert "AABCP1234F" not in joined
    assert "AABXXXXXXX" in joined
    assert "password=secret" not in joined
    assert "password=[hidden]" in joined
    assert "token=abc123" not in joined
    assert "token=[hidden]" in joined
    assert "secret" not in joined
    assert data["jobs"] == []

    # Missing file -> empty log, not an error.
    monkeypatch.setattr(
        emailer, "_email_log_path", lambda: str(tmp_path / "missing.txt"))
    missing = client.get("/api/activity")
    assert missing.status_code == 200
    assert missing.json()["email_log"] == []


def test_activity_lists_jobs_from_queue(
        build_client, monkeypatch, tmp_path):
    monkeypatch.setattr(
        emailer, "_email_log_path", lambda: str(tmp_path / "missing.txt"))
    client, ctx = build_client()

    def runner(queue, job_id):
        job = queue.get(job_id)
        for row in (job or {}).get("rows", []):
            queue.set_row_status(
                job_id, row["client_id"], row["year_label"], "Finished",
                terminal=True)
        queue.add_log(job_id, "Runner done.")

    queue = JobQueue(runner=runner, persist=False)
    ctx.jobs = queue
    years = _valid_years()
    try:
        job = queue.submit(
            kind="download",
            params={"client_ids": ["sample-id"]},
            rows=[{
                "id": f"sample-id::{years[0]}",
                "client_id": "sample-id",
                "name": "Sample Client",
                "pan_masked": "AABXXXXXXX",
                "year_label": years[0],
                "status": "Waiting",
                "terminal": False,
            }],
            year_labels=[years[0]],
            doc_types=[{"id": "26as", "label": "26AS"}],
            output_dir="",
        )
        res = client.get("/api/activity")
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["email_log"] == []
        assert [j["id"] for j in data["jobs"]] == [job["id"]]
        assert "AABCP1234F" not in json.dumps(data)
        assert "testpass" not in json.dumps(data)
    finally:
        queue.shutdown()


def test_activity_limit_clamping(build_client, monkeypatch, tmp_path):
    log_path = tmp_path / "email_log.txt"
    log_path.write_text(
        "\n".join(f"line {i}" for i in range(1, 6)) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(emailer, "_email_log_path", lambda: str(log_path))
    client, ctx = build_client()

    seen_limits = []

    class RecordingJobs:
        def list_jobs(self, limit=20):
            seen_limits.append(limit)
            return []

    ctx.jobs = RecordingJobs()

    two = client.get("/api/activity?limit=2").json()
    assert two["email_log"] == ["line 4", "line 5"]
    zero = client.get("/api/activity?limit=0").json()
    assert zero["email_log"] == ["line 5"]
    huge = client.get("/api/activity?limit=5000").json()
    assert huge["email_log"] == [f"line {i}" for i in range(1, 6)]
    assert seen_limits == [2, 1, 50]


def test_mail_options_include_active_template_preview(
        build_client, vault, monkeypatch, tmp_path):
    _isolate_app_dir(monkeypatch, tmp_path)
    client, _ctx = build_client()

    res = client.get("/api/mail/options")
    assert res.status_code == 200, res.text
    data = res.json()
    template = vault.get_active_template() or {}
    assert data["active_template_subject"] == template["subject"]
    assert data["active_template_body"] == template["body"]
    assert "testpass" not in res.text
    assert "smtp_password" not in res.text.lower()


def test_mail_scan_and_send_use_active_template_docs_filter(
        build_client, vault, monkeypatch, tmp_path):
    _isolate_app_dir(monkeypatch, tmp_path)
    client_id = _add_sample_client(vault)
    excluded = _make_attachment(tmp_path, "AABCP1234F-26AS-Sample.pdf", 256)
    kept = _make_attachment(tmp_path, "AABCP1234F-AIS-Sample.pdf", 256)
    templates = vault.get_email_templates()
    docs = dict(templates[0].get("docs") or {})
    docs["26as_pdf"] = False
    docs["ais_pdf"] = True
    templates[0]["docs"] = docs
    vault.save_email_templates(templates)
    vault.set_active_template(templates[0]["name"])
    fake_scan = _fake_scan_for([excluded, kept])
    monkeypatch.setattr(emailer, "scan_for_clients", fake_scan)
    client, _ctx = build_client()
    year = _valid_years()[0]

    scan = client.post(
        "/api/mail/scan", json={"year_label": year}, headers=REQUEST_HEADERS)
    assert scan.status_code == 200, scan.text
    names = [item["name"] for item in scan.json()["clients"][0]["attachments"]]
    assert names == ["AABCP1234F-AIS-Sample.pdf"]
    assert "26AS-Sample" not in scan.text

    vault.save_email_settings({
        "smtp_host": "smtp.example.test",
        "smtp_user": "sender@example.test",
        "smtp_password": "testpass",
    })
    captured = {}

    def fake_send_batch(cfg, clients, **kwargs):
        captured["clients"] = clients
        return {"AABCP1234F": "ok"}

    monkeypatch.setattr(emailer, "send_batch", fake_send_batch)
    sent = client.post(
        "/api/mail/send",
        json={"year_label": year, "client_ids": [client_id]},
        headers=REQUEST_HEADERS,
    )
    assert sent.status_code == 200, sent.text
    assert captured["clients"][0]["attachments"] == [kept]


def test_mail_send_uses_validated_client_overrides_and_saves(
        build_client, vault, monkeypatch, tmp_path):
    _isolate_app_dir(monkeypatch, tmp_path)
    client_id = _add_sample_client(vault)
    attachment = _make_attachment(tmp_path, "AABCP1234F-26AS-Sample.pdf", 512)
    monkeypatch.setattr(emailer, "scan_for_clients", _fake_scan_for([attachment]))
    vault.save_email_settings({
        "smtp_host": "smtp.example.test",
        "smtp_user": "sender@example.test",
        "smtp_password": "testpass",
    })
    captured = {}

    def fake_send_batch(cfg, clients, **kwargs):
        captured["clients"] = clients
        return {"AABCP1234F": "ok"}

    monkeypatch.setattr(emailer, "send_batch", fake_send_batch)
    client, _ctx = build_client()
    year = _valid_years()[0]

    res = client.post(
        "/api/mail/send",
        json={
            "year_label": year,
            "client_ids": [client_id],
            "overrides": [{
                "client_id": client_id,
                "email": "override@example.com",
                "cc": "copy@example.com; review@example.com",
            }],
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200, res.text
    sent_client = captured["clients"][0]
    assert sent_client["email"] == "override@example.com"
    assert sent_client["cc"] == "copy@example.com; review@example.com"
    stored = next(c for c in vault.get_all_assessees() if c["id"] == client_id)
    assert stored["email"] == "override@example.com"
    assert stored["cc"] == "copy@example.com; review@example.com"
    assert "testpass" not in res.text
    assert "override@example.com" not in res.text

    sent_calls = []
    monkeypatch.setattr(
        emailer, "send_batch", lambda *a, **k: sent_calls.append(1) or {})
    bad_email = client.post(
        "/api/mail/send",
        json={
            "year_label": year,
            "client_ids": [client_id],
            "overrides": [{"client_id": client_id, "email": "not-an-email"}],
        },
        headers=REQUEST_HEADERS,
    )
    assert bad_email.status_code == 400
    assert bad_email.json()["detail"] == (
        "Enter a valid email address for Sample Client.")

    bad_cc = client.post(
        "/api/mail/send",
        json={
            "year_label": year,
            "client_ids": [client_id],
            "overrides": [{"client_id": client_id, "cc": "bad-cc"}],
        },
        headers=REQUEST_HEADERS,
    )
    assert bad_cc.status_code == 400
    assert bad_cc.json()["detail"] == (
        "Enter a valid CC email address for Sample Client.")

    unknown = client.post(
        "/api/mail/send",
        json={
            "year_label": year,
            "client_ids": [client_id],
            "overrides": [{
                "client_id": "unknown-id",
                "email": "override@example.com",
            }],
        },
        headers=REQUEST_HEADERS,
    )
    assert unknown.status_code == 400
    assert unknown.json()["detail"] == (
        "One of the selected clients could not be found.")
    assert sent_calls == []


def test_activity_includes_redacted_app_log_tail(
        build_client, monkeypatch, tmp_path):
    app_dir = _isolate_app_dir(monkeypatch, tmp_path)
    (app_dir / "app.log").write_text(
        "\n".join([
            "[01-01-2026 10:00:00] [Vault] Client AABCP1234F started.",
            "[01-01-2026 10:00:01] [Auth] LOGIN user=testuser password=secret dob=01-01-1990 token: abc123",
            "[01-01-2026 10:00:02] [Vault] Template generated: C:\\Users\\Sample User\\AppData\\template.xlsx",
            "[01-01-2026 10:00:03] [Web] Opened \\\\server\\share\\clients\\AABCP1234F",
            "[01-01-2026 10:00:04] [Download] saved /opt/sample/app.log",
        ]) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        emailer, "_email_log_path", lambda: str(tmp_path / "missing.txt"))
    client, _ctx = build_client()

    res = client.get("/api/activity")
    assert res.status_code == 200, res.text
    data = res.json()
    lines = data["app_log"]
    assert len(lines) == 5
    joined = "\n".join(lines)
    assert "AABCP1234F" not in joined
    assert "AABXXXXXXX" in joined
    assert "password=secret" not in joined
    assert "password=[hidden]" in joined
    assert "dob=01-01-1990" not in joined
    assert "dob=[hidden]" in joined
    assert "token: abc123" not in joined
    assert "token=[hidden]" in joined
    assert "secret" not in joined.lower()
    assert "C:\\Users" not in joined
    assert "\\\\server" not in joined
    assert "/opt/sample" not in joined
    assert "[path]" in joined
    assert data["email_log"] == []
    assert data["jobs"] == []

    (app_dir / "app.log").unlink()
    missing = client.get("/api/activity")
    assert missing.status_code == 200
    assert missing.json()["app_log"] == []
