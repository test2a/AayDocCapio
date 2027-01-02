# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the web Settings API (F-74), synthetic data only."""

from __future__ import annotations

import json
from pathlib import Path

from server import ai_assistant
from server.auth import ensure_access_token

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}


def _add_sample_client(vault, *, group="Sample Group"):
    return vault.add_update_assessee(
        name="Sample Client",
        pan="AABCP1234F",
        dob="01-01-1990",
        password="testpass",
        email="client@example.com",
        group=group,
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )


def test_settings_requires_session_in_token_mode(build_client, vault):
    token = ensure_access_token(vault)
    client, _ = build_client(auth_mode="token")
    assert client.get("/api/settings").status_code == 401
    assert client.put(
        "/api/settings/general", json={"headless": False}, headers=REQUEST_HEADERS,
    ).status_code == 401

    client.post("/api/auth/login", json={"token": token}, headers=REQUEST_HEADERS)
    assert client.get("/api/settings").status_code == 200


def test_settings_mutations_require_request_header(build_client):
    client, _ = build_client()
    missing = client.put("/api/settings/general", json={"headless": False})
    assert missing.status_code == 400
    assert missing.json()["detail"] == "Missing or invalid request header."
    assert client.post("/api/settings/groups", json={"name": "New Group"}).status_code == 400


def test_settings_payload_redacts_secrets_and_paths(build_client, vault, tmp_path):
    secret_pwd = "smtp-secret-value"
    cal_pwd = "calendar-secret-value"
    ntfy_secret = "tk_sample_secret_value"
    client_secret = "google-client-secret-value"
    refresh_secret = "google-refresh-secret-value"
    access_secret = "google-access-secret-value"

    vault.save_email_settings({
        "smtp_host": "smtp.example.com",
        "smtp_user": "firm@example.com",
        "smtp_password": secret_pwd,
    })
    vault.save_calendar_settings({
        "calendar_provider": "custom",
        "calendar_server_url": "https://caldav.example.com",
        "calendar_username": "firm@example.com",
        "calendar_password": cal_pwd,
        "calendar_url": "https://caldav.example.com/cal/",
        "calendar_name": "Litigation",
    })
    vault.save_ntfy_settings({
        "ntfy_enabled": True,
        "ntfy_topic": "sample-topic",
        "ntfy_secret_mode": "token",
        "ntfy_secret": ntfy_secret,
    })
    vault.save_google_calendar_settings({
        "google_client_id": "sample-client-id",
        "google_client_secret": client_secret,
        "google_refresh_token": refresh_secret,
        "google_access_token": access_secret,
        "google_calendar_id": "primary",
        "google_email": "firm@example.com",
    })
    backup_dir = tmp_path / "sample-backups"
    backup_dir.mkdir()
    vault.update_setting("backup", {
        "destination": str(backup_dir),
        "enabled": False,
        "frequency": "manual",
        "last_message": f"Saved to {backup_dir}",
    })
    _add_sample_client(vault)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ = build_client()

    res = client.get("/api/settings")
    assert res.status_code == 200
    body = res.json()
    text = res.text

    for secret in (
        secret_pwd, cal_pwd, ntfy_secret, client_secret, refresh_secret,
        access_secret, "testpass", "01-01-1990", str(tmp_path),
    ):
        assert secret not in text
    assert body["general"]["output_folder_configured"] is True
    assert "output_folder" not in body["general"]
    assert body["email"]["has_password"] is True
    assert "smtp_password" not in text
    assert body["calendar"]["caldav"]["has_password"] is True
    assert body["calendar"]["ntfy"]["has_secret"] is True
    assert body["calendar"]["google"]["has_client_secret"] is True
    assert body["calendar"]["google"]["has_refresh_token"] is True
    assert body["backup"]["destination_configured"] is True
    assert body["backup"]["destination_label"] == "sample-backups"
    assert "destination" not in body["backup"]
    assert "last_message" not in body["backup"]
    assert body["groups"] == [{"name": "Sample Group", "client_count": 1}]
    assert body["web"]["current"]["url"] == "http://127.0.0.1:8765"
    assert body["web"]["restart_required"] is True
    assert body["web"]["token_configured"] is False


def test_general_settings_toggles_and_output_folder(build_client, vault, tmp_path):
    client, _ = build_client()
    folder = tmp_path / "output"
    folder.mkdir()
    file_path = tmp_path / "not-a-folder.txt"
    file_path.write_text("sample", encoding="utf-8")

    res = client.put(
        "/api/settings/general",
        json={
            "headless": False,
            "auto_minimise": True,
            "show_splash": False,
            "output_folder": str(folder),
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    general = res.json()["general"]
    assert general == {
        "headless": False,
        "auto_minimise": True,
        "show_splash": False,
        "output_folder_configured": True,
    }
    assert str(folder) not in res.text
    assert vault.get_setting("headless") is False
    assert vault.get_setting("auto_minimise") is True
    assert vault.get_setting("show_splash") is False
    assert vault.get_setting("download_root_dir") == str(folder)

    bad = client.put(
        "/api/settings/general",
        json={"output_folder": "relative/folder"},
        headers=REQUEST_HEADERS,
    )
    assert bad.status_code == 400
    not_dir = client.put(
        "/api/settings/general",
        json={"output_folder": str(file_path)},
        headers=REQUEST_HEADERS,
    )
    assert not_dir.status_code == 400

    reset = client.put(
        "/api/settings/general",
        json={"reset_output_folder": True},
        headers=REQUEST_HEADERS,
    )
    assert reset.status_code == 200
    assert reset.json()["general"]["output_folder_configured"] is False
    assert vault.get_setting("download_root_dir") == ""


def test_assessment_years_update_and_validation(build_client, vault):
    client, _ = build_client()
    initial = client.get("/api/settings").json()["assessment_years"]
    assert initial and all("label" in entry for entry in initial)
    target = initial[0]
    updated_entries = [
        {**entry, "enabled": False if entry["label"] == target["label"] else entry["enabled"]}
        for entry in initial
    ]
    updated_entries.append({
        "label": "AY 2030-31 (FY 2029-30)",
        "enabled": True,
        "year": {"AY": "2030-31", "FY": "2029-30"},
    })

    res = client.put(
        "/api/settings/assessment-years",
        json={"entries": updated_entries},
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    years = res.json()["assessment_years"]
    assert any(e["label"] == "AY 2030-31 (FY 2029-30)" and e["enabled"] for e in years)
    assert next(e for e in years if e["label"] == target["label"])["enabled"] is False
    assert (Path(vault.vault_file).parent / "assessment_years.json").is_file()
    assert str(Path(vault.vault_file).parent) not in res.text

    duplicate = client.put(
        "/api/settings/assessment-years",
        json={"entries": [
            {"label": "AY 2030-31 (FY 2029-30)", "enabled": True, "year": {"AY": "2030-31"}},
            {"label": "AY 2030-31 (FY 2029-30)", "enabled": False, "year": {"AY": "2030-31"}},
        ]},
        headers=REQUEST_HEADERS,
    )
    assert duplicate.status_code == 400
    assert "already in the list" in duplicate.json()["detail"]

    missing = client.put(
        "/api/settings/assessment-years",
        json={"entries": [{"label": "No year", "enabled": True, "year": {"FY": "2029-30"}}]},
        headers=REQUEST_HEADERS,
    )
    assert missing.status_code == 400
    assert "AY or TY" in missing.json()["detail"]


def test_groups_add_rename_delete_and_client_assignment(build_client, vault):
    _add_sample_client(vault, group="Old Group")
    client, _ = build_client()

    added = client.post(
        "/api/settings/groups", json={"name": "New Group"}, headers=REQUEST_HEADERS,
    )
    assert added.status_code == 201
    names = [g["name"] for g in added.json()["groups"]]
    assert "Old Group" in names and "New Group" in names
    assert next(g for g in added.json()["groups"] if g["name"] == "Old Group")["client_count"] == 1

    duplicate = client.post(
        "/api/settings/groups", json={"name": "New Group"}, headers=REQUEST_HEADERS,
    )
    assert duplicate.status_code == 400
    assert "already exists" in duplicate.json()["detail"]

    renamed = client.post(
        "/api/settings/groups/rename",
        json={"old_name": "Old Group", "new_name": "Renamed Group"},
        headers=REQUEST_HEADERS,
    )
    assert renamed.status_code == 200
    names = [g["name"] for g in renamed.json()["groups"]]
    assert "Renamed Group" in names and "Old Group" not in names
    assert vault.get_all_assessees()[0]["group"] == "Renamed Group"

    missing = client.post(
        "/api/settings/groups/rename",
        json={"old_name": "Missing", "new_name": "Another"},
        headers=REQUEST_HEADERS,
    )
    assert missing.status_code == 404

    deleted = client.post(
        "/api/settings/groups/delete",
        json={"name": "Renamed Group"},
        headers=REQUEST_HEADERS,
    )
    assert deleted.status_code == 200
    assert all(g["name"] != "Renamed Group" for g in deleted.json()["groups"])
    remaining = vault.get_all_assessees()
    assert len(remaining) == 1
    assert remaining[0]["group"] == ""

    gone = client.post(
        "/api/settings/groups/delete",
        json={"name": "Renamed Group"},
        headers=REQUEST_HEADERS,
    )
    assert gone.status_code == 404


def test_web_interface_settings_and_token_is_not_returned(build_client, vault):
    client, _ = build_client()
    res = client.put(
        "/api/settings/web",
        json={
            "enabled": True,
            "port": 9001,
            "bind_mode": "localhost",
            "access_mode": "token",
            "plugins": ["sample_notice", "sample_notice", "  "],
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    web = res.json()["web"]
    assert web["port"] == 9001
    assert web["bind_mode"] == "localhost"
    assert web["access_mode"] == "token"
    assert web["plugins"] == ["sample_notice"]
    assert web["sample_plugin_enabled"] is True
    assert web["token_configured"] is True
    token = ensure_access_token(vault)
    assert token
    assert token not in res.text
    assert vault.get_setting("web_port") == 9001
    assert vault.get_setting("web_bind_mode") == "localhost"
    assert vault.get_setting("web_access_mode") == "token"
    assert vault.get_setting("web_plugins") == ["sample_notice"]

    bad_port = client.put(
        "/api/settings/web", json={"port": 80}, headers=REQUEST_HEADERS,
    )
    assert bad_port.status_code == 400
    bad_bind = client.put(
        "/api/settings/web", json={"bind_mode": "public"}, headers=REQUEST_HEADERS,
    )
    assert bad_bind.status_code == 400

    cleared = client.put(
        "/api/settings/web",
        json={"plugins": [], "enabled": False},
        headers=REQUEST_HEADERS,
    )
    assert cleared.status_code == 200
    assert cleared.json()["web"]["plugins"] == []
    assert cleared.json()["web"]["enabled"] is False


def test_email_settings_templates_and_secret_preservation(build_client, vault):
    client, _ = build_client()
    secret = "smtp-secret-value"

    missing = client.put(
        "/api/settings/email",
        json={"smtp_host": "", "smtp_user": ""},
        headers=REQUEST_HEADERS,
    )
    assert missing.status_code == 400
    assert "SMTP server and username" in missing.json()["detail"]

    templates = [
        {
            "name": "Firm Template",
            "subject": "Documents for {ay}",
            "body": "<p>Dear {client_name}</p>",
            "docs": {"26as_pdf": True, "itr_v": True},
        },
        {
            "name": "Short Template",
            "subject": "Short",
            "body": "<p>Hello</p>",
            "docs": {},
        },
    ]
    res = client.put(
        "/api/settings/email",
        json={
            "smtp_host": "smtp.example.com",
            "smtp_port": 465,
            "smtp_user": "firm@example.com",
            "smtp_from": "tax@example.com",
            "smtp_encryption": "SSL/TLS",
            "smtp_password": secret,
            "firm_name": "Sample Firm",
            "bcc_addresses": "partner@example.com",
            "templates": templates,
            "active_template": "Firm Template",
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    email = res.json()["email"]
    assert email["smtp_host"] == "smtp.example.com"
    assert email["smtp_port"] == 465
    assert email["smtp_user"] == "firm@example.com"
    assert email["smtp_from"] == "tax@example.com"
    assert email["smtp_encryption"] == "SSL/TLS"
    assert email["firm_name"] == "Sample Firm"
    assert email["bcc_addresses"] == "partner@example.com"
    assert email["has_password"] is True
    assert email["active_template"] == "Firm Template"
    assert [t["name"] for t in email["templates"]] == ["Firm Template", "Short Template"]
    assert email["templates"][0]["docs"]["26as_pdf"] is True
    assert email["templates"][0]["docs"]["itr_v"] is True
    assert email["templates"][0]["docs"]["ais_pdf"] is False
    assert {item["id"] for item in email["document_options"]} >= {"26as_pdf", "itr_v"}
    assert secret not in res.text
    assert "smtp_password" not in res.text
    stored = vault.get_email_settings()
    assert stored["smtp_password"] == secret
    assert stored["email_subject_tpl"] == "Documents for {ay}"

    # Blank password keeps the saved secret and templates stay intact.
    kept = client.put(
        "/api/settings/email",
        json={"smtp_host": "smtp2.example.com", "smtp_password": ""},
        headers=REQUEST_HEADERS,
    )
    assert kept.status_code == 200
    assert kept.json()["email"]["has_password"] is True
    assert kept.json()["email"]["smtp_host"] == "smtp2.example.com"
    assert vault.get_email_settings()["smtp_password"] == secret
    assert [t["name"] for t in kept.json()["email"]["templates"]] == [
        "Firm Template", "Short Template",
    ]

    cleared = client.put(
        "/api/settings/email",
        json={"clear_password": True},
        headers=REQUEST_HEADERS,
    )
    assert cleared.status_code == 200
    assert cleared.json()["email"]["has_password"] is False
    assert vault.get_email_settings()["smtp_password"] == ""

    bad_enc = client.put(
        "/api/settings/email", json={"smtp_encryption": "Fake"}, headers=REQUEST_HEADERS,
    )
    assert bad_enc.status_code == 400
    bad_active = client.put(
        "/api/settings/email",
        json={"active_template": "Missing Template"},
        headers=REQUEST_HEADERS,
    )
    assert bad_active.status_code == 400
    bad_template = client.put(
        "/api/settings/email",
        json={"templates": [
            {"name": "One", "subject": "A", "body": "B", "docs": {}},
            {"name": "One", "subject": "C", "body": "D", "docs": {}},
        ]},
        headers=REQUEST_HEADERS,
    )
    assert bad_template.status_code == 400


def test_ai_helper_settings_encrypt_key_and_validate(build_client, vault, monkeypatch):
    client, _ = build_client()
    initial = client.get("/api/settings").json()["ai"]
    assert initial["enabled"] is False
    assert initial["ready"] is False
    assert initial["has_api_key"] is False
    assert initial["base_url"] == "https://api.openai.com/v1"
    assert {item["id"] for item in initial["providers"]} == {
        "openai_compatible", "anthropic",
    }

    secret = "sample-ai-key-value"
    res = client.put(
        "/api/settings/ai",
        json={
            "enabled": True,
            "provider": "openai_compatible",
            "base_url": "https://ai.example.test/v1/",
            "model": "sample-model",
            "instructions": "Keep paragraphs short.",
            "api_key": secret,
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200, res.text
    assert secret not in res.text
    assert "api_key" not in res.text.replace("has_api_key", "")
    ai = res.json()["ai"]
    assert ai["enabled"] is True
    assert ai["ready"] is True
    assert ai["has_api_key"] is True
    assert ai["base_url"] == "https://ai.example.test/v1"
    assert ai["model"] == "sample-model"
    assert ai["instructions"] == "Keep paragraphs short."
    raw = vault.get_setting("ai_helper")
    assert raw["api_key_enc"] and secret not in raw["api_key_enc"]
    assert vault.decrypt_password(raw["api_key_enc"]) == secret

    kept = client.put(
        "/api/settings/ai",
        json={"model": "second-model", "api_key": ""},
        headers=REQUEST_HEADERS,
    )
    assert kept.status_code == 200
    assert kept.json()["ai"]["has_api_key"] is True
    assert vault.decrypt_password(vault.get_setting("ai_helper")["api_key_enc"]) == secret

    cleared = client.put(
        "/api/settings/ai",
        json={"clear_api_key": True, "enabled": False},
        headers=REQUEST_HEADERS,
    )
    assert cleared.status_code == 200
    assert cleared.json()["ai"]["has_api_key"] is False
    assert cleared.json()["ai"]["enabled"] is False
    assert vault.get_setting("ai_helper")["api_key_enc"] == ""

    bad_provider = client.put(
        "/api/settings/ai",
        json={"provider": "unknown"},
        headers=REQUEST_HEADERS,
    )
    assert bad_provider.status_code == 400
    bad_url = client.put(
        "/api/settings/ai",
        json={"base_url": "file:///tmp/model"},
        headers=REQUEST_HEADERS,
    )
    assert bad_url.status_code == 400
    missing_model = client.put(
        "/api/settings/ai",
        json={"enabled": True, "model": ""},
        headers=REQUEST_HEADERS,
    )
    assert missing_model.status_code == 400
    assert "model name" in missing_model.json()["detail"]
    long_notes = client.put(
        "/api/settings/ai",
        json={"instructions": "x" * 4001},
        headers=REQUEST_HEADERS,
    )
    assert long_notes.status_code == 400

    # Test connection uses the saved configuration and never returns the key.
    client.put(
        "/api/settings/ai",
        json={
            "enabled": True,
            "provider": "openai_compatible",
            "base_url": "https://ai.example.test/v1",
            "model": "sample-model",
            "api_key": secret,
        },
        headers=REQUEST_HEADERS,
    )
    captured = {}

    def fake_completion(config, messages, **kwargs):
        captured["config"] = config
        captured["messages"] = messages
        return "OK"

    monkeypatch.setattr(ai_assistant, "chat_completion", fake_completion)
    tested = client.post("/api/settings/ai/test", headers=REQUEST_HEADERS)
    assert tested.status_code == 200, tested.text
    assert tested.json() == {
        "ok": True,
        "message": "AI helper connected successfully.",
        "model": "sample-model",
    }
    assert captured["config"]["api_key"] == secret
    assert secret not in tested.text
    missing_csrf = client.post("/api/settings/ai/test")
    assert missing_csrf.status_code == 400


def test_ai_provider_request_shape_and_errors(monkeypatch):
    class FakeResponse:
        def __init__(self, status, data):
            self.status_code = status
            self._data = data

        def json(self):
            return self._data

    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        if url.endswith("/messages"):
            return FakeResponse(200, {"content": [{"type": "text", "text": "OK"}]})
        return FakeResponse(200, {
            "choices": [{"message": {"content": "Hello"}}],
        })

    monkeypatch.setattr(ai_assistant.requests, "post", fake_post)
    openai_cfg = {
        "enabled": True,
        "provider": "openai_compatible",
        "base_url": "https://ai.example.test/v1",
        "model": "sample-model",
        "api_key": "sample-ai-key",
        "instructions": "",
        "has_api_key": True,
    }
    assert ai_assistant.chat_completion(
        openai_cfg, [{"role": "user", "content": "Hi"}]
    ) == "Hello"
    assert calls[0]["url"] == "https://ai.example.test/v1/chat/completions"
    assert calls[0]["headers"]["Authorization"] == "Bearer sample-ai-key"
    assert calls[0]["json"]["model"] == "sample-model"

    anthropic_cfg = {**openai_cfg, "provider": "anthropic", "base_url": "https://ai.example.test/v1"}
    assert ai_assistant.chat_completion(
        anthropic_cfg,
        [
            {"role": "system", "content": "Be brief."},
            {"role": "user", "content": "Hi"},
        ],
    ) == "OK"
    assert calls[1]["url"] == "https://ai.example.test/v1/messages"
    assert calls[1]["headers"]["x-api-key"] == "sample-ai-key"
    assert calls[1]["json"]["system"] == "Be brief."

    def fail_post(url, headers=None, json=None, timeout=None):
        return FakeResponse(401, {"error": "secret details"})

    monkeypatch.setattr(ai_assistant.requests, "post", fail_post)
    try:
        ai_assistant.chat_completion(openai_cfg, [{"role": "user", "content": "Hi"}])
    except ai_assistant.AIHelperError as exc:
        assert "rejected the credentials" in str(exc)
        assert "secret details" not in str(exc)
    else:
        raise AssertionError("expected AIHelperError")


def test_eproc_autofetch_settings_validation_and_clear_warnings(build_client, vault):
    _add_sample_client(vault)
    vault.set_client_credential_invalid("AABCP1234F", True)
    client, _ = build_client()

    initial = client.get("/api/settings").json()["eproc_autofetch"]
    assert initial["enabled"] is False
    assert initial["active_days"] == [0, 1, 2, 3, 4, 5, 6]

    res = client.put(
        "/api/settings/eproc-autofetch",
        json={
            "enabled": True,
            "run_time": "22:15",
            "active_days": [5, 1, 3, 3],
            "scope": "group",
            "scope_groups": ["Sample Group"],
            "distribution": "distribute",
            "distribute_days": 2,
            "split_boundary": "group",
            "alternate_cases": False,
            "clients_per_day": 15,
            "client_cooldown_sec": 30,
            "doc_cooldown_sec": 5,
            "jitter_sec": 10,
            "run_budget_min": 45,
            "backoff_min": 60,
            "on_backoff_action": "next_day",
            "timeout_retries": 1,
            "stop_keeps_remainder": False,
            "fetch_income_tax": True,
            "fetch_gst": False,
            "fetch_itat": True,
            "fetch_gstat": False,
            "fetch_cestat": True,
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    cfg = res.json()["eproc_autofetch"]
    assert cfg["enabled"] is True
    assert cfg["run_time"] == "22:15"
    assert cfg["active_days"] == [1, 3, 5]
    assert cfg["scope"] == "group"
    assert cfg["scope_groups"] == ["Sample Group"]
    assert cfg["distribution"] == "distribute"
    assert cfg["distribute_days"] == 2
    assert cfg["split_boundary"] == "group"
    assert cfg["alternate_cases"] is False
    assert cfg["clients_per_day"] == 15
    assert cfg["on_backoff_action"] == "next_day"
    assert cfg["timeout_retries"] == 1
    assert cfg["stop_keeps_remainder"] is False
    assert cfg["fetch_gst"] is False
    assert cfg["next_run_at"]
    stored = vault.get_eproc_autofetch_config()
    assert stored["run_time"] == "22:15"

    bad_time = client.put(
        "/api/settings/eproc-autofetch",
        json={"run_time": "25:99"},
        headers=REQUEST_HEADERS,
    )
    assert bad_time.status_code == 400
    bad_days = client.put(
        "/api/settings/eproc-autofetch",
        json={"active_days": []},
        headers=REQUEST_HEADERS,
    )
    assert bad_days.status_code == 400
    bad_day_value = client.put(
        "/api/settings/eproc-autofetch",
        json={"active_days": [9]},
        headers=REQUEST_HEADERS,
    )
    assert bad_day_value.status_code == 400
    bad_scope = client.put(
        "/api/settings/eproc-autofetch",
        json={"scope": "pan", "scope_pans": []},
        headers=REQUEST_HEADERS,
    )
    assert bad_scope.status_code == 400
    bad_action = client.put(
        "/api/settings/eproc-autofetch",
        json={"on_backoff_action": "explode"},
        headers=REQUEST_HEADERS,
    )
    assert bad_action.status_code == 400

    cleared = client.post(
        "/api/settings/eproc-autofetch/clear-warnings",
        headers=REQUEST_HEADERS,
    )
    assert cleared.status_code == 200
    assert all(not c.get("credential_invalid") for c in vault.get_all_assessees())
    assert "testpass" not in cleared.text
    assert "01-01-1990" not in cleared.text


def test_calendar_settings_secrets_and_resets(build_client, vault):
    client, _ = build_client()
    cal_pwd = "calendar-secret-value"
    ntfy_secret = "tk_sample_secret_value"
    client_secret = "google-client-secret-value"
    refresh_secret = "google-refresh-secret-value"

    res = client.put(
        "/api/settings/calendar",
        json={
            "caldav": {
                "calendar_provider": "custom",
                "calendar_server_url": "https://caldav.example.com",
                "calendar_username": "firm@example.com",
                "calendar_password": cal_pwd,
                "calendar_url": "https://caldav.example.com/one/",
                "calendar_name": "Litigation",
                "calendar_hide_details": True,
                "calendar_include_pan": False,
                "calendar_auto_sync": True,
            },
            "ntfy": {
                "ntfy_enabled": True,
                "ntfy_url": "https://ntfy.example.com",
                "ntfy_topic": "sample-topic",
                "ntfy_secret_mode": "token",
                "ntfy_secret": ntfy_secret,
                "ntfy_priority": "high",
                "ntfy_notify_days": [1, 7, 7, 0],
                "ntfy_notify_morning": False,
            },
            "google": {
                "google_sync_enabled": True,
                "google_client_id": "sample-client-id",
                "google_client_secret": client_secret,
                "google_refresh_token": refresh_secret,
                "google_email": "firm@example.com",
                "google_calendar_id": "primary",
                "google_calendar_name": "AayDocCapio Litigation",
                "google_hide_details": True,
                "google_include_pan": False,
                "google_auto_sync": True,
            },
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    for secret in (cal_pwd, ntfy_secret, client_secret, refresh_secret):
        assert secret not in res.text
    cal = res.json()["calendar"]
    assert cal["caldav"]["enabled"] is True
    assert cal["caldav"]["has_password"] is True
    assert cal["caldav"]["url"] == "https://caldav.example.com/one/"
    assert cal["ntfy"]["enabled"] is True
    assert cal["ntfy"]["has_secret"] is True
    assert cal["ntfy"]["notify_days"] == [7, 1, 0]
    assert cal["ntfy"]["priority"] == "high"
    assert cal["google"]["enabled"] is True
    assert cal["google"]["has_client_secret"] is True
    assert cal["google"]["has_refresh_token"] is True
    assert cal["providers"]
    assert cal["ntfy_priorities"] == ["min", "low", "default", "high", "max"]

    stored_cal = vault.get_calendar_settings()
    assert stored_cal["calendar_password"] == cal_pwd
    assert stored_cal["calendar_event_map"] == {}
    assert vault.get_ntfy_settings()["ntfy_secret"] == ntfy_secret
    assert vault.get_google_calendar_settings()["google_client_secret"] == client_secret

    # Changing the target calendar clears ownership map and status; blank
    # password keeps the saved password.
    saved = vault.get_calendar_settings()
    saved["calendar_event_map"] = {"sample": {"href": "/x"}}
    saved["calendar_last_status"] = "1 created"
    vault.save_calendar_settings(saved)
    changed = client.put(
        "/api/settings/calendar",
        json={
            "caldav": {
                "calendar_url": "https://caldav.example.com/two/",
                "calendar_name": "Second",
                "calendar_password": "",
            },
        },
        headers=REQUEST_HEADERS,
    )
    assert changed.status_code == 200
    assert changed.json()["calendar"]["caldav"]["has_password"] is True
    stored_cal = vault.get_calendar_settings()
    assert stored_cal["calendar_password"] == cal_pwd
    assert stored_cal["calendar_event_map"] == {}
    assert stored_cal["calendar_last_status"] == ""
    assert stored_cal["calendar_sync_enabled"] is True

    cleared_cal = client.put(
        "/api/settings/calendar",
        json={"caldav": {"clear_password": True, "calendar_url": ""}},
        headers=REQUEST_HEADERS,
    )
    assert cleared_cal.status_code == 200
    assert cleared_cal.json()["calendar"]["caldav"]["has_password"] is False
    assert cleared_cal.json()["calendar"]["caldav"]["enabled"] is False
    assert vault.get_calendar_settings()["calendar_password"] == ""

    kept_ntfy = client.put(
        "/api/settings/calendar",
        json={"ntfy": {"ntfy_topic": "another-topic", "ntfy_secret": ""}},
        headers=REQUEST_HEADERS,
    )
    assert kept_ntfy.status_code == 200
    assert kept_ntfy.json()["calendar"]["ntfy"]["has_secret"] is True
    assert vault.get_ntfy_settings()["ntfy_secret"] == ntfy_secret
    cleared_ntfy = client.put(
        "/api/settings/calendar",
        json={"ntfy": {"clear_secret": True}},
        headers=REQUEST_HEADERS,
    )
    assert cleared_ntfy.status_code == 200
    assert cleared_ntfy.json()["calendar"]["ntfy"]["has_secret"] is False
    assert vault.get_ntfy_settings()["ntfy_secret"] == ""

    bad_priority = client.put(
        "/api/settings/calendar",
        json={"ntfy": {"ntfy_priority": "urgent"}},
        headers=REQUEST_HEADERS,
    )
    assert bad_priority.status_code == 400

    kept_google = client.put(
        "/api/settings/calendar",
        json={"google": {"google_email": "new@example.com", "google_client_secret": ""}},
        headers=REQUEST_HEADERS,
    )
    assert kept_google.status_code == 200
    assert kept_google.json()["calendar"]["google"]["has_client_secret"] is True
    assert vault.get_google_calendar_settings()["google_client_secret"] == client_secret
    cleared_google = client.put(
        "/api/settings/calendar",
        json={"google": {"clear_secrets": True}},
        headers=REQUEST_HEADERS,
    )
    assert cleared_google.status_code == 200
    google = cleared_google.json()["calendar"]["google"]
    assert google["has_client_secret"] is False
    assert google["has_refresh_token"] is False
    assert google["has_access_token"] is False


def test_backup_settings_update_validation_and_redaction(build_client, vault, tmp_path):
    client, _ = build_client()
    destination = tmp_path / "backup-target"
    destination.mkdir()
    file_path = tmp_path / "not-a-dir.txt"
    file_path.write_text("sample", encoding="utf-8")

    initial = client.get("/api/settings").json()["backup"]
    assert initial["enabled"] is False
    assert initial["frequency"] == "manual"
    assert initial["destination_configured"] is False
    assert initial["frequencies"] == [
        "manual", "daily", "weekly", "every_n_days", "every_n_hours",
    ]
    assert len(initial["weekday_labels"]) == 7

    res = client.put(
        "/api/settings/backup",
        json={
            "destination": str(destination),
            "enabled": True,
            "frequency": "daily",
            "run_time": "22:30",
            "weekdays": [0, 2, 4],
            "every_n_days": 2,
            "every_n_hours": 12,
            "full_every_n": 5,
            "full_every_days": 14,
            "max_size_mb": 500,
            "keep_chains": 4,
            "max_age_days": 30,
            "include_documents": False,
            "include_logs": True,
            "include_deleted_clients": False,
            "encryption_enabled": True,
            "notify": False,
            "catch_up_missed": False,
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    backup = res.json()["backup"]
    assert backup["destination_configured"] is True
    assert backup["destination_label"] == "backup-target"
    assert backup["enabled"] is True
    assert backup["frequency"] == "daily"
    assert backup["run_time"] == "22:30"
    assert backup["weekdays"] == [0, 2, 4]
    assert backup["every_n_days"] == 2
    assert backup["every_n_hours"] == 12
    assert backup["full_every_n"] == 5
    assert backup["full_every_days"] == 14
    assert backup["max_size_mb"] == 500
    assert backup["keep_chains"] == 4
    assert backup["max_age_days"] == 30
    assert backup["include_documents"] is False
    assert backup["include_logs"] is True
    assert backup["include_deleted_clients"] is False
    assert backup["encryption_enabled"] is True
    assert backup["notify"] is False
    assert backup["catch_up_missed"] is False
    assert backup["next_run_at"]
    assert backup["warnings"]
    assert str(destination) not in res.text
    assert "destination" not in backup

    bad_file = client.put(
        "/api/settings/backup",
        json={"destination": str(file_path)},
        headers=REQUEST_HEADERS,
    )
    assert bad_file.status_code == 400
    bad_time = client.put(
        "/api/settings/backup", json={"run_time": "25:99"}, headers=REQUEST_HEADERS,
    )
    assert bad_time.status_code == 400
    bad_frequency = client.put(
        "/api/settings/backup", json={"frequency": "hourly"}, headers=REQUEST_HEADERS,
    )
    assert bad_frequency.status_code == 400
    bad_size = client.put(
        "/api/settings/backup", json={"max_size_mb": 50}, headers=REQUEST_HEADERS,
    )
    assert bad_size.status_code == 400
    bad_weekday = client.put(
        "/api/settings/backup", json={"weekdays": [9]}, headers=REQUEST_HEADERS,
    )
    assert bad_weekday.status_code == 400
    bad_extra = client.put(
        "/api/settings/backup",
        json={"extra_includes": ["../outside"]},
        headers=REQUEST_HEADERS,
    )
    assert bad_extra.status_code == 400

    cleared = client.put(
        "/api/settings/backup",
        json={"clear_destination": True, "enabled": False},
        headers=REQUEST_HEADERS,
    )
    assert cleared.status_code == 200
    assert cleared.json()["backup"]["destination_configured"] is False
    assert cleared.json()["backup"]["enabled"] is False

    enable_without_folder = client.put(
        "/api/settings/backup",
        json={"enabled": True, "frequency": "daily"},
        headers=REQUEST_HEADERS,
    )
    assert enable_without_folder.status_code == 400
    assert "backup folder" in enable_without_folder.json()["detail"]

    final_backup = client.get("/api/settings").json()["backup"]
    assert "last_message" not in final_backup
    assert str(tmp_path) not in json.dumps(final_backup)
