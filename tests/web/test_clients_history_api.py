# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for client history and bulk workspace endpoints (F-74)."""

from __future__ import annotations

from core.log_history import log_store_for
from server.auth import ensure_access_token

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}


def _add_client(vault, name="Sample Client", pan="AABCP1234F", group=""):
    return vault.add_update_assessee(
        name=name,
        pan=pan,
        dob="01-01-1990",
        password="testpass",
        email="client@example.com",
        group=group,
        enable_income_tax=True,
    )


def test_clients_history_lists_yearly_status_without_paths(build_client, vault):
    _add_client(vault, group="Sample Group")
    entry = vault.get_all_assessees()[0]
    target_id = str(entry.get("id"))
    from core.years import ay_json_path, load_ay_list
    from config import _app_dir, _bundled_dir
    years = [
        e["label"]
        for e in load_ay_list(ay_json_path(_app_dir(), _bundled_dir()))
        if e.get("enabled", True) and e.get("label")
    ]
    ay = years[0]
    vault.record_download("AABCP1234F", ay, "26as", "✅ Downloaded", r"C:\secret\path\26as.pdf")
    vault.record_download("AABCP1234F", ay, "ais_tis", "❌ Failed", r"C:\secret\path\ais.pdf")
    log_store_for(vault).record("AABCP1234F", ay, "Downloaded")

    client_http, _ = build_client()
    res = client_http.get("/api/clients/history", params={"year": ay})
    assert res.status_code == 200
    body = res.json()
    assert body["year"] == ay
    assert body["years"] == years
    item = body["clients"][target_id]
    assert item["status_label"] == "Failed"
    assert item["category"] == "failed"
    assert item["ts"]
    assert item["breakdown"]
    labels = {row["doc_type"]: row["status_label"] for row in item["breakdown"]}
    assert labels["26as"] == "Downloaded"
    assert labels["ais_tis"] == "Failed"
    assert "secret" not in res.text
    assert "path" not in res.text

    bad = client_http.get("/api/clients/history", params={"year": "1899-1900"})
    assert bad.status_code == 400

    detail = client_http.get(f"/api/clients/{target_id}/history")
    assert detail.status_code == 200
    body = detail.json()
    assert body["client"]["id"] == target_id
    assert body["client"]["name"] == "Sample Client"
    assert body["total_runs"] == 1
    assert body["downloads"][0]["year"] == ay
    assert body["downloads"][0]["entries"][0]["label"] == "26AS/Form 168"
    assert "secret" not in detail.text


def test_bulk_group_and_bulk_delete(build_client, vault):
    first = vault.add_update_assessee(
        name="Sample One", pan="AABCP1234F", dob="01-01-1990",
        password="testpass", email="one@example.com", enable_income_tax=True,
    )
    second = vault.add_update_assessee(
        name="Sample Two", pan="AABCP9876F", dob="01-01-1990",
        password="testpass", email="two@example.com", enable_income_tax=True,
    )
    client, _ = build_client()
    res = client.post(
        "/api/clients/bulk-group",
        json={"client_ids": [first, second], "group": "Sample Group"},
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["updated"] == 2
    assert body["group"] == "Sample Group"
    assert "2 clients" in body["message"]
    assert all(c["group"] == "Sample Group" for c in vault.get_all_assessees())
    assert "Sample Group" in vault.get_all_groups()

    missing = client.post(
        "/api/clients/bulk-group",
        json={"client_ids": ["not-a-client"], "group": "Sample Group"},
        headers=REQUEST_HEADERS,
    )
    assert missing.status_code == 400

    deleted = client.post(
        "/api/clients/bulk-delete",
        json={"client_ids": [first, second]},
        headers=REQUEST_HEADERS,
    )
    assert deleted.status_code == 200
    body = deleted.json()
    assert body["ok"] is True
    assert body["deleted"] == 2
    assert vault.get_all_assessees() == []


def test_clients_history_requires_session(build_client, vault):
    _add_client(vault)
    token = ensure_access_token(vault)
    client, _ = build_client(auth_mode="token")
    assert client.get("/api/clients/history").status_code == 401
    client.post("/api/auth/login", json={"token": token}, headers=REQUEST_HEADERS)
    assert client.get("/api/clients/history").status_code == 200
