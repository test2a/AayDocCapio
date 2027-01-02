# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for side-effect Settings actions on the web interface (F-74)."""

from __future__ import annotations

import json
from pathlib import Path

from automation import emailer
from core.litigation import caldav_service, gcal_auth, gcal_service, ntfy

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}


def _add_client(vault):
    return vault.add_update_assessee(
        name="Sample Client",
        pan="AABCP1234F",
        dob="01-01-1990",
        password="testpass",
        email="client@example.com",
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )


def test_email_test_and_export_import_round_trip(build_client, vault, monkeypatch):
    vault.save_email_settings({
        "smtp_host": "smtp.example.com",
        "smtp_port": "587",
        "smtp_user": "firm@example.com",
        "smtp_from": "firm@example.com",
        "smtp_encryption": "STARTTLS",
        "smtp_password": "smtp-secret-value",
        "firm_name": "Sample Firm",
    })
    vault.save_email_templates([
        {
            "name": "Default",
            "subject": "Your documents - {ay}",
            "body": "Hello {client_name}",
            "docs": {"26as_pdf": True},
        }
    ])
    vault.set_active_template("Default")
    client, _ = build_client()
    sent = []
    monkeypatch.setattr(
        emailer,
        "send_email",
        lambda cfg, to, subject, body, attachments=None: sent.append(
            {
                "host": cfg.get("smtp_host"),
                "user": cfg.get("smtp_user"),
                "password": cfg.get("smtp_password"),
                "to": to,
                "subject": subject,
            }
        ),
    )
    res = client.post(
        "/api/settings/email/test",
        json={"smtp_host": "smtp.example.com", "smtp_user": "firm@example.com"},
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200, res.text
    assert res.json()["ok"] is True
    assert sent == [{
        "host": "smtp.example.com",
        "user": "firm@example.com",
        "password": "smtp-secret-value",
        "to": "firm@example.com",
        "subject": "AayDocCapio - Test Email",
    }]

    def fail_send(*_args, **_kwargs):
        raise OSError("535 authentication failed")

    monkeypatch.setattr(emailer, "send_email", fail_send)
    failed = client.post(
        "/api/settings/email/test",
        json={"smtp_host": "smtp.example.com", "smtp_user": "firm@example.com"},
        headers=REQUEST_HEADERS,
    )
    assert failed.status_code == 400
    assert "Test email failed" in failed.json()["detail"]

    exported = client.get("/api/settings/email/export")
    assert exported.status_code == 200
    assert "AayDocCapio_EmailSettings.json" in exported.headers["content-disposition"]
    assert "smtp-secret-value" not in exported.text
    exported_data = exported.json()
    assert exported_data["smtp"]["smtp_host"] == "smtp.example.com"
    assert exported_data["smtp"]["smtp_password_exported"]
    assert exported_data["templates"][0]["name"] == "Default"
    assert exported_data["active_template"] == "Default"

    only_templates = client.get(
        "/api/settings/email/export",
        params={"include_smtp": "false", "include_templates": "true"},
    )
    assert only_templates.status_code == 200
    assert "smtp" not in only_templates.json()

    vault.save_email_settings({
        "smtp_host": "",
        "smtp_port": "587",
        "smtp_user": "",
        "smtp_from": "",
        "smtp_encryption": "STARTTLS",
    })
    vault.save_email_templates([
        {
            "name": "Default",
            "subject": "Old subject",
            "body": "Old body",
            "docs": {},
        }
    ])
    imported = client.post(
        "/api/settings/email/import",
        json={"data": exported_data, "import_smtp": True, "import_templates": True},
        headers=REQUEST_HEADERS,
    )
    assert imported.status_code == 200, imported.text
    body = imported.json()
    assert body["email_import"] == {
        "smtp_imported": True,
        "templates_added": 0,
        "templates_updated": 1,
    }
    assert body["email"]["smtp_host"] == "smtp.example.com"
    assert body["email"]["has_password"] is True
    assert body["email"]["templates"][0]["subject"] == "Your documents - {ay}"
    assert "smtp-secret-value" not in imported.text
    assert vault.get_email_settings()["smtp_password"] == "smtp-secret-value"

    bad = client.post(
        "/api/settings/email/import",
        json={"data": exported_data, "import_templates": True, "templates": ["Default"]},
        headers=REQUEST_HEADERS,
    )
    assert bad.status_code == 200
    missing_csrf = client.post(
        "/api/settings/email/import",
        json={"data": exported_data},
    )
    assert missing_csrf.status_code == 400


def test_calendar_actions_test_sync_and_google_connect(
    build_client, vault, monkeypatch
):
    vault.save_calendar_settings({
        "calendar_provider": "custom",
        "calendar_server_url": "https://caldav.example.com",
        "calendar_username": "firm@example.com",
        "calendar_password": "calendar-secret-value",
        "calendar_url": "https://caldav.example.com/cal/",
        "calendar_name": "Litigation",
    })
    vault.save_ntfy_settings({
        "ntfy_enabled": True,
        "ntfy_url": "https://ntfy.sh",
        "ntfy_topic": "sample-topic",
        "ntfy_priority": "default",
    })
    vault.save_google_calendar_settings({
        "google_client_id": "sample-client-id",
        "google_client_secret": "client-secret-value",
        "google_refresh_token": "refresh-secret-value",
        "google_access_token": "access-secret-value",
        "google_calendar_id": "primary",
        "google_email": "firm@example.com",
    })
    client, ctx = build_client()
    calls = {}

    def fake_test(cfg):
        calls["caldav_test"] = dict(cfg)
        return [{"name": "Litigation", "url": "https://caldav.example.com/cal/"}]

    def fake_create(cfg):
        calls["caldav_create"] = dict(cfg)
        return {"name": "AayDocCapio Litigation", "url": "https://caldav.example.com/new/"}

    def fake_caldav_sync(cfg, cases, events, matters):
        calls["caldav_sync"] = (cfg["calendar_url"], list(cases), list(events), dict(matters))
        return {
            "map": {"case|hearing|1": {"href": "/cal/1.ics", "hash": "h", "sequence": 1}},
            "created": 1,
            "updated": 0,
            "removed": 0,
            "errors": [],
            "status": "1 created, 0 updated, 0 removed",
            "timestamp": "02-Jan-2027 10:00",
        }

    def fake_google_sync(cfg, cases, events, matters):
        calls["google_sync"] = cfg.get("google_calendar_id")
        return {
            "map": {"case|hearing|2": {"event_id": "evt-2", "hash": "h", "sequence": 1}},
            "created": 1,
            "updated": 0,
            "removed": 0,
            "errors": [],
            "status": "1 created, 0 updated, 0 removed",
            "timestamp": "02-Jan-2027 10:00",
            "calendar_id": "primary",
        }

    def fake_ntfy_reminders(cfg, cases, events, matters):
        calls["ntfy_reminders"] = cfg.get("ntfy_topic")
        return {"sent": True, "status": "Sent 1 reminder(s).", "count": 1, "state": {"reminders": {}}}

    def fake_ntfy_test(cfg):
        calls["ntfy_test"] = cfg.get("ntfy_topic")
        return {"status": "Test notification sent."}

    monkeypatch.setattr(caldav_service, "test_connection", fake_test)
    monkeypatch.setattr(caldav_service, "create_app_calendar", fake_create)
    monkeypatch.setattr(caldav_service, "sync_calendar", fake_caldav_sync)
    monkeypatch.setattr(gcal_service, "sync_calendar", fake_google_sync)
    monkeypatch.setattr(ntfy, "send_reminders", fake_ntfy_reminders)
    monkeypatch.setattr(ntfy, "test_settings", fake_ntfy_test)

    tested = client.post(
        "/api/settings/calendar/caldav/test",
        json={"caldav": {"calendar_username": "new@example.com"}},
        headers=REQUEST_HEADERS,
    )
    assert tested.status_code == 200, tested.text
    assert tested.json()["calendars"] == [
        {"name": "Litigation", "url": "https://caldav.example.com/cal/"}
    ]
    assert calls["caldav_test"]["calendar_username"] == "new@example.com"
    assert calls["caldav_test"]["calendar_password"] == "calendar-secret-value"
    assert "calendar-secret-value" not in tested.text

    created = client.post(
        "/api/settings/calendar/caldav/create",
        json={"caldav": {}},
        headers=REQUEST_HEADERS,
    )
    assert created.status_code == 201
    assert created.json()["calendar"]["name"] == "AayDocCapio Litigation"

    ntfy_res = client.post(
        "/api/settings/calendar/ntfy/test",
        json={"ntfy": {"ntfy_topic": "sample-topic"}},
        headers=REQUEST_HEADERS,
    )
    assert ntfy_res.status_code == 200
    assert ntfy_res.json()["status"] == "Test notification sent."
    assert calls["ntfy_test"] == "sample-topic"

    sync = client.post(
        "/api/settings/calendar/sync",
        json={},
        headers=REQUEST_HEADERS,
    )
    assert sync.status_code == 200, sync.text
    body = sync.json()
    assert calls["caldav_sync"][0] == "https://caldav.example.com/cal/"
    assert calls["google_sync"] == "primary"
    assert calls["ntfy_reminders"] == "sample-topic"
    assert body["calendar_sync"]["caldav"]["created"] == 1
    assert body["calendar_sync"]["google"]["created"] == 1
    assert body["calendar_sync"]["ntfy"]["sent"] is True
    assert body["calendar"]["caldav"]["last_status"].startswith("1 created")
    assert body["calendar"]["google"]["last_status"].startswith("1 created")
    assert body["calendar"]["ntfy"]["last_status"] == "Sent 1 reminder(s)."
    assert "calendar-secret-value" not in sync.text
    assert "refresh-secret-value" not in sync.text

    # Google connect flow using a fake OAuth helper.
    class FakeAuth:
        def __init__(self, client_id, client_secret):
            self.client_id = client_id
            self.client_secret = client_secret
            self.state = "sample-state"
            self.code_verifier = "sample-verifier"
            self.redirect_uri = "http://127.0.0.1:54321/"
            self.closed = False
            self.polls = 0

        def start(self):
            return {
                "auth_url": "https://accounts.google.com/o/oauth2/v2/auth?state=sample-state",
                "redirect_uri": self.redirect_uri,
                "expires_in": 180,
            }

        def poll(self):
            self.polls += 1
            if self.polls < 2:
                return None
            return {
                "access_token": "new-access-token",
                "refresh_token": "new-refresh-token",
                "expires_at": 1900000000,
            }

        def close(self):
            self.closed = True

    monkeypatch.setattr(gcal_auth, "GoogleCalendarAuth", FakeAuth)
    monkeypatch.setattr(
        gcal_auth,
        "fetch_userinfo",
        lambda token: {"email": "connected@example.com"} if token else {},
    )
    start = client.post(
        "/api/settings/calendar/google/connect/start",
        json={"client_id": "sample-client-id", "client_secret": "client-secret-value"},
        headers=REQUEST_HEADERS,
    )
    assert start.status_code == 200, start.text
    assert "state=sample-state" in start.json()["auth_url"]
    pending = client.get("/api/settings/calendar/google/connect/status")
    assert pending.status_code == 200
    assert pending.json()["state"] == "pending"
    done = client.get("/api/settings/calendar/google/connect/status")
    assert done.json()["state"] == "connected"
    assert done.json()["email"] == "connected@example.com"
    saved_google = vault.get_google_calendar_settings()
    assert saved_google["google_refresh_token"] == "new-refresh-token"
    assert saved_google["google_email"] == "connected@example.com"
    assert "new-access-token" not in done.text
    assert "new-refresh-token" not in done.text

    # Manual paste flow for remote browsers.
    class ManualAuth:
        def __init__(self):
            self.client_id = "sample-client-id"
            self.client_secret = "client-secret-value"
            self.state = "manual-state"
            self.code_verifier = "manual-verifier"
            self.redirect_uri = "http://127.0.0.1:54322/"
            self.closed = False

        def close(self):
            self.closed = True

    ctx._google_oauth = ManualAuth()
    ctx._google_oauth_meta = {
        "client_id": "sample-client-id",
        "client_secret": "client-secret-value",
    }
    monkeypatch.setattr(
        gcal_auth, "validate_callback", lambda query, state: query.get("code", "")
    )
    monkeypatch.setattr(
        gcal_auth,
        "exchange_code",
        lambda cid, secret, code, verifier, redirect: {
            "access_token": "manual-access-token",
            "refresh_token": "manual-refresh-token",
            "expires_at": 1900000001,
        }
        if code == "sample-code"
        else {},
    )
    completed = client.post(
        "/api/settings/calendar/google/connect/complete",
        json={"redirect_url": "http://127.0.0.1:54322/?state=manual-state&code=sample-code"},
        headers=REQUEST_HEADERS,
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["google_connect"]["state"] == "connected"
    assert vault.get_google_calendar_settings()["google_refresh_token"] == "manual-refresh-token"
    assert ctx._google_oauth is None


def test_backup_actions_run_verify_purge_and_restore(
    build_client, vault, tmp_path, monkeypatch
):
    client_id = _add_client(vault)
    output = tmp_path / "output"
    client_folder = output / "AABCP1234F-Sample Client"
    client_folder.mkdir(parents=True)
    sample_file = client_folder / "26AS.txt"
    sample_file.write_text("sample document", encoding="utf-8")
    vault.update_setting("download_root_dir", str(output))
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    vault.update_setting("backup", {
        "destination": str(backup_dir),
        "enabled": False,
        "frequency": "manual",
        "include_documents": True,
        "max_size_bytes": 1024 ** 3,
    })
    client, ctx = build_client()

    run = client.post(
        "/api/settings/backup/run",
        json={"forced_full": True},
        headers=REQUEST_HEADERS,
    )
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["backup_result"]["ok"] is True
    assert body["backup_result"]["backup_type"] == "full"
    assert body["backup_result"]["snapshot_id"]
    assert body["backup"]["repository_exists"] is True
    assert body["backup"]["snapshot_count"] == 1
    assert body["backup"]["used_bytes"] > 0
    assert str(tmp_path) not in run.text
    assert str(backup_dir) not in run.text
    assert "testpass" not in run.text

    repo = client.get("/api/settings/backup/repository")
    assert repo.status_code == 200
    repo_body = repo.json()
    assert repo_body["exists"] is True
    assert repo_body["snapshot_count"] == 1
    assert repo_body["snapshots"][0]["backup_type"] == "full"
    assert str(tmp_path) not in repo.text

    verified = client.post("/api/settings/backup/verify", headers=REQUEST_HEADERS)
    assert verified.status_code == 200, verified.text
    assert verified.json()["ok"] is True

    preview = client.get("/api/settings/backup/purge-preview")
    assert preview.status_code == 200
    assert "summary" in preview.json()
    assert "delete_snapshot_ids" in preview.json()

    plan = client.post(
        "/api/settings/backup/restore-plan",
        json={"scope": "documents"},
        headers=REQUEST_HEADERS,
    )
    assert plan.status_code == 200, plan.text
    plan_body = plan.json()
    assert plan_body["file_count"] >= 1
    assert plan_body["document_count"] >= 1
    assert str(tmp_path) not in plan.text

    # Deleting the document and restoring it from the backup.
    sample_file.unlink()
    assert not sample_file.exists()
    restored = client.post(
        "/api/settings/backup/restore",
        json={"scope": "documents"},
        headers=REQUEST_HEADERS,
    )
    assert restored.status_code == 200, restored.text
    restored_body = restored.json()
    assert restored_body["ok"] is True
    assert restored_body["restart_required"] is True
    assert sample_file.exists()
    assert sample_file.read_text(encoding="utf-8") == "sample document"
    assert str(tmp_path) not in restored.text

    purge = client.post("/api/settings/backup/purge", headers=REQUEST_HEADERS)
    assert purge.status_code == 200, purge.text


def test_web_restart_endpoint_uses_callback(build_client):
    client, ctx = build_client()
    missing = client.post("/api/settings/web/restart", headers=REQUEST_HEADERS)
    assert missing.status_code == 503
    called = []
    ctx.restart_callback = lambda: called.append(True)
    # Avoid the background timer in the assertion: patch threading.Timer.
    import server.routers.settings as settings_module

    class ImmediateTimer:
        def __init__(self, _delay, callback):
            self.callback = callback

        def start(self):
            self.callback()

    original = settings_module.threading.Timer
    settings_module.threading.Timer = ImmediateTimer
    try:
        res = client.post("/api/settings/web/restart", headers=REQUEST_HEADERS)
    finally:
        settings_module.threading.Timer = original
    assert res.status_code == 200, res.text
    assert res.json()["ok"] is True
    assert called == [True]
    missing_csrf = client.post("/api/settings/web/restart")
    assert missing_csrf.status_code == 400
