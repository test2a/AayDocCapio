# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the F-74 Phase 1 clients API (synthetic data only)."""

from __future__ import annotations

import json

from server.auth import ensure_access_token

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}

PUBLIC_CLIENT_FIELDS = {
    "id",
    "name",
    "pan",
    "id_type",
    "email",
    "cc",
    "group",
    "gst_username",
    "tds_username",
    "traces_username",
    "enable_income_tax",
    "enable_gst",
    "enable_tds",
    "credential_invalid",
    "has_it_credential",
    "has_birth_date",
    "has_gst_credential",
    "has_tds_credential",
    "has_traces_credential",
}

XLSX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


def _add_sample_client(vault):
    return vault.add_update_assessee(
        name="Sample Client",
        pan="AABCP1234F",
        dob="01-01-1990",
        password="testpass",
        email="client@example.com",
        group="Sample Group",
        gst_username="gstuser01",
        gst_password="gstsecretpass",
        tds_username="tdsuser01",
        tds_password="tdssecretpass",
        traces_username="tracesuser01",
        traces_password="tracessecretpass",
        enable_income_tax=True,
        enable_gst=True,
        enable_tds=True,
    )


def _assert_no_secret_strings(text: str) -> None:
    for secret in (
        "testpass",
        "01-01-1990",
        "gstsecretpass",
        "tdssecretpass",
        "tracessecretpass",
    ):
        assert secret not in text
    lowered = text.lower()
    assert "password" not in lowered
    assert "dob" not in lowered
    assert "_enc" not in lowered


def test_list_clients_returns_only_public_fields_and_flags(build_client, vault):
    client_id = _add_sample_client(vault)
    vault.set_client_credential_invalid("AABCP1234F", True)
    client, _ = build_client()

    res = client.get("/api/clients")
    assert res.status_code == 200
    body = res.json()
    assert isinstance(body, dict)
    assert isinstance(body["clients"], list)
    assert len(body["clients"]) == 1

    item = body["clients"][0]
    assert set(item.keys()) == PUBLIC_CLIENT_FIELDS
    assert item["id"] == client_id
    assert item["name"] == "Sample Client"
    assert item["pan"] == "AABCP1234F"
    assert item["email"] == "client@example.com"
    assert item["group"] == "Sample Group"
    assert item["credential_invalid"] is True
    assert item["enable_income_tax"] is True
    assert item["enable_gst"] is True
    assert item["enable_tds"] is True
    assert item["has_it_credential"] is True
    assert item["has_birth_date"] is True
    assert item["has_gst_credential"] is True
    assert item["has_tds_credential"] is True
    assert item["traces_username"] == "tracesuser01"
    assert item["has_traces_credential"] is True
    assert all(isinstance(item[k], bool) for k in (
        "enable_income_tax", "enable_gst", "enable_tds",
        "credential_invalid", "has_it_credential", "has_birth_date",
        "has_gst_credential", "has_tds_credential", "has_traces_credential",
    ))
    _assert_no_secret_strings(res.text)


def test_clients_meta_returns_groups_doc_types_and_years(build_client):
    client, _ = build_client()
    res = client.get("/api/clients/meta")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data.get("groups"), list)
    assert isinstance(data.get("doc_types"), list)
    assert data["doc_types"]
    for entry in data["doc_types"]:
        assert set(entry.keys()) == {"id", "label"}
        assert isinstance(entry["id"], str) and entry["id"]
        assert isinstance(entry["label"], str) and entry["label"]
    assert isinstance(data.get("years"), list)


def test_create_client_returns_201_and_public_client(build_client):
    client, _ = build_client()
    res = client.post(
        "/api/clients",
        json={
            "name": "Sample Client",
            "pan": "AABCP1234F",
            "dob": "01-01-1990",
            "password": "testpass",
            "email": "client@example.com",
            "enable_income_tax": True,
            "enable_gst": False,
            "enable_tds": False,
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 201
    body = res.json()
    assert set(body.keys()) == {"client"}
    created = body["client"]
    assert set(created.keys()) == PUBLIC_CLIENT_FIELDS
    assert created["name"] == "Sample Client"
    assert created["pan"] == "AABCP1234F"
    assert created["has_it_credential"] is True
    assert created["has_birth_date"] is True
    _assert_no_secret_strings(res.text)


def test_create_client_validation_errors_map_to_400(build_client):
    client, _ = build_client()

    bad_pan = client.post(
        "/api/clients",
        json={
            "name": "Sample Client",
            "pan": "INVALID",
            "dob": "01-01-1990",
            "password": "testpass",
            "enable_income_tax": True,
        },
        headers=REQUEST_HEADERS,
    )
    assert bad_pan.status_code == 400
    bad_pan_body = bad_pan.json()
    assert isinstance(bad_pan_body.get("detail"), str)
    assert "Invalid PAN" in bad_pan_body["detail"]

    missing_password = client.post(
        "/api/clients",
        json={
            "name": "Sample Client",
            "pan": "AABCP1234F",
            "dob": "01-01-1990",
            "enable_income_tax": True,
        },
        headers=REQUEST_HEADERS,
    )
    assert missing_password.status_code == 400
    missing_body = missing_password.json()
    assert isinstance(missing_body.get("detail"), str)
    assert "Password is required" in missing_body["detail"]


def test_create_client_requires_csrf_header(build_client):
    client, _ = build_client()
    res = client.post(
        "/api/clients",
        json={
            "name": "Sample Client",
            "pan": "AABCP1234F",
            "dob": "01-01-1990",
            "password": "testpass",
            "enable_income_tax": True,
        },
    )
    assert res.status_code == 400
    assert res.json()["detail"] == "Missing or invalid request header."


def test_update_client_updates_non_secret_fields_and_keeps_secrets(build_client, vault):
    client_id = _add_sample_client(vault)
    client, _ = build_client()

    base_payload = {
        "name": "Sample Client Renamed",
        "pan": "AABCP1234F",
        "email": "client@example.com",
        "group": "Sample Group Two",
        "gst_username": "gstuser01",
        "tds_username": "tdsuser01",
        "traces_username": "tracesuser01",
        "enable_income_tax": True,
        "enable_gst": True,
        "enable_tds": True,
    }

    # Omit all secret fields entirely.
    res = client.put(
        f"/api/clients/{client_id}",
        json=base_payload,
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    updated = res.json()["client"]
    assert updated["name"] == "Sample Client Renamed"
    assert updated["group"] == "Sample Group Two"
    assert updated["has_it_credential"] is True
    assert updated["has_birth_date"] is True
    assert updated["has_gst_credential"] is True
    assert updated["has_tds_credential"] is True
    assert updated["has_traces_credential"] is True
    _assert_no_secret_strings(res.text)

    record = next(
        c for c in vault.get_all_assessees() if str(c.get("id")) == client_id
    )
    assert record["dob"] == "01-01-1990"
    assert record["password"] == "testpass"
    assert record["gst_password"] == "gstsecretpass"
    assert record["tds_password"] == "tdssecretpass"
    assert record["traces_password"] == "tracessecretpass"

    # Blank secret fields also keep the existing stored secrets.
    blank_payload = {
        **base_payload,
        "name": "Sample Client Renamed Again",
        "dob": "",
        "password": "",
        "gst_password": "",
        "tds_password": "",
        "traces_password": "",
    }
    res2 = client.put(
        f"/api/clients/{client_id}",
        json=blank_payload,
        headers=REQUEST_HEADERS,
    )
    assert res2.status_code == 200
    assert res2.json()["client"]["name"] == "Sample Client Renamed Again"
    record2 = next(
        c for c in vault.get_all_assessees() if str(c.get("id")) == client_id
    )
    assert record2["dob"] == "01-01-1990"
    assert record2["password"] == "testpass"
    assert record2["gst_password"] == "gstsecretpass"
    assert record2["tds_password"] == "tdssecretpass"
    assert record2["traces_password"] == "tracessecretpass"


def test_update_can_clear_traces_login_and_omitted_traces_keeps_it(
    build_client, vault
):
    client_id = _add_sample_client(vault)
    client, _ = build_client()
    payload = {
        "name": "Sample Client",
        "pan": "AABCP1234F",
        "email": "client@example.com",
        "gst_username": "gstuser01",
        "tds_username": "tdsuser01",
        "enable_income_tax": True,
        "enable_gst": True,
        "enable_tds": True,
    }
    # Older callers that do not send TRACES fields keep the saved login.
    res = client.put(f"/api/clients/{client_id}", json=payload,
                     headers=REQUEST_HEADERS)
    assert res.status_code == 200, res.text
    record = next(
        c for c in vault.get_all_assessees() if str(c.get("id")) == client_id)
    assert (record["traces_username"], record["traces_password"]) == (
        "tracesuser01", "tracessecretpass")

    # An explicit blank TRACES username clears both fields.
    cleared = client.put(
        f"/api/clients/{client_id}",
        json={**payload, "traces_username": ""},
        headers=REQUEST_HEADERS,
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["client"]["traces_username"] == ""
    assert cleared.json()["client"]["has_traces_credential"] is False
    record = next(
        c for c in vault.get_all_assessees() if str(c.get("id")) == client_id)
    assert (record["traces_username"], record["traces_password"]) == ("", "")


def test_update_unknown_client_returns_404(build_client):
    client, _ = build_client()
    res = client.put(
        "/api/clients/does-not-exist",
        json={
            "name": "Sample Client",
            "pan": "AABCP1234F",
            "dob": "01-01-1990",
            "password": "testpass",
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 404


def test_delete_client_removes_from_vault_and_quarantines_folder(
    build_client, vault, tmp_path
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    folder = tmp_path / "AABCP1234F-Sample Client"
    folder.mkdir()
    (folder / "sample.txt").write_text("sample", encoding="utf-8")

    client, _ = build_client()
    res = client.delete(f"/api/clients/{client_id}", headers=REQUEST_HEADERS)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is True
    assert body["deleted"] == 1
    assert isinstance(body.get("message"), str) and body["message"]

    remaining = vault.get_all_assessees()
    assert all(str(c.get("id")) != client_id for c in remaining)
    assert not folder.exists()
    quarantine_root = tmp_path / "_Deleted Clients"
    assert quarantine_root.is_dir()
    assert any(quarantine_root.iterdir())


def test_delete_unknown_client_returns_404(build_client):
    client, _ = build_client()
    res = client.delete(
        "/api/clients/does-not-exist", headers=REQUEST_HEADERS
    )
    assert res.status_code == 404


def test_import_clients_csv_returns_counts_and_no_secrets(build_client, vault):
    client, _ = build_client()
    csv_content = (
        "Name,PAN,DOB,Password\n"
        "Sample Client 2,AABCP1234F,01-01-1990,testpass\n"
    )
    res = client.post(
        "/api/clients/import",
        files={
            "file": (
                "clients.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            )
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    data = res.json()
    assert data["added"] == 1
    assert data["updated"] == 0
    assert data["errors"] == []
    _assert_no_secret_strings(res.text)

    stored = vault.get_all_assessees()
    assert len(stored) == 1
    assert stored[0]["name"] == "Sample Client 2"
    assert stored[0]["pan"] == "AABCP1234F"
    assert stored[0]["password"] == "testpass"


def test_import_clients_rejects_unsupported_extension(build_client):
    client, _ = build_client()
    res = client.post(
        "/api/clients/import",
        files={
            "file": (
                "clients.txt",
                b"Name,PAN,DOB,Password\nSample Client,AABCP1234F,01-01-1990,testpass\n",
                "text/plain",
            )
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 400
    detail = res.json()["detail"]
    assert isinstance(detail, str)
    assert ".xlsx" in detail and ".csv" in detail


def test_export_and_template_return_xlsx_attachments(build_client, vault):
    _add_sample_client(vault)
    client, _ = build_client()

    export = client.get("/api/clients/export")
    assert export.status_code == 200
    assert export.headers["content-type"].startswith(XLSX_MEDIA_TYPE)
    disposition = export.headers.get("content-disposition", "")
    assert "attachment" in disposition.lower()
    assert "AayDocCapio-clients.xlsx" in disposition
    assert export.content.startswith(b"PK")

    template = client.get("/api/clients/template")
    assert template.status_code == 200
    assert template.headers["content-type"].startswith(XLSX_MEDIA_TYPE)
    template_disposition = template.headers.get("content-disposition", "")
    assert "attachment" in template_disposition.lower()
    assert "AayDocCapio-client-template.xlsx" in template_disposition
    assert template.content.startswith(b"PK")


def test_clients_endpoints_require_auth_in_token_mode(build_client, vault):
    token = ensure_access_token(vault)
    _add_sample_client(vault)
    client, _ = build_client(auth_mode="token")

    # Health stays public.
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["auth_mode"] == "token"

    for method, path in (
        ("get", "/api/clients"),
        ("get", "/api/clients/meta"),
        ("get", "/api/clients/export"),
        ("get", "/api/clients/template"),
    ):
        res = getattr(client, method)(path)
        assert res.status_code == 401, path

    unauth_post = client.post(
        "/api/clients",
        json={
            "name": "Sample Client",
            "pan": "AABCP1234F",
            "dob": "01-01-1990",
            "password": "testpass",
        },
        headers=REQUEST_HEADERS,
    )
    assert unauth_post.status_code == 401

    login = client.post(
        "/api/auth/login", json={"token": token}, headers=REQUEST_HEADERS
    )
    assert login.status_code == 200

    listed = client.get("/api/clients")
    assert listed.status_code == 200
    assert len(listed.json()["clients"]) == 1

    created = client.post(
        "/api/clients",
        json={
            "name": "Sample Client 2",
            "pan": "AABCP9876F",
            "dob": "01-01-1990",
            "password": "testpass",
        },
        headers=REQUEST_HEADERS,
    )
    assert created.status_code == 201

    # Make sure the response never echoes the token or secrets.
    combined = json.dumps(listed.json()) + created.text
    assert token not in combined
    _assert_no_secret_strings(combined)
